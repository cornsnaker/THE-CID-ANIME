from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from app.feeds import Item, category_for, parse_feed
from app.integrations import episode_item, fetch_episodes, fetch_x, translate_item, valid_accounts, PosterLookup
from app.publisher import caption


def test_unconfirmed_priority():
    assert category_for('Rumor of Hindi dub trailer', '', 'News') == 'unconfirmed'


def test_rss_image():
    xml = '<rss xmlns:media="http://search.yahoo.com/mrss/" version="2.0"><channel><item><title>Anime news</title><link>https://example.com/news</link><media:thumbnail url="https://example.com/art.jpg"/></item></channel></rss>'
    item = parse_feed(xml, 'Source', 1)[0]
    assert item.image_url == 'https://example.com/art.jpg'
    assert item.image_credit == 'Source'


def episode_row():
    return {'id': 555, 'episode': 2, 'airingAt': 1800000000,
            'media': {'id': 929, 'isAdult': False, 'format': 'TV',
                      'title': {'english': 'Example Anime'}, 'coverImage': {'large': 'https://example.com/cover.jpg'}}}


def test_episode():
    row = episode_row()
    item = episode_item(row)
    assert item.category == 'episode'
    assert 'Episode 2' in item.title and 'IST' in item.summary
    row['airingAt'] += 3600
    assert item.fingerprint == episode_item(row).fingerprint
    row['media']['isAdult'] = True
    assert episode_item(row) is None


@pytest.mark.asyncio
async def test_episode_pagination():
    calls = []
    def api(request):
        import json
        page = json.loads(request.content)['variables']['page']
        calls.append(page)
        return httpx.Response(200, json={'data': {'Page': {'airingSchedules': [episode_row()] if page == 1 else [], 'pageInfo': {'hasNextPage': page == 1}}}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as c:
        results = await fetch_episodes(c, 15, 60, now=1800000000)
    assert len(results) == 1 and calls == [1, 2]


@pytest.mark.asyncio
async def test_translation():
    def api(request):
        return httpx.Response(200, json={'translatedText': ['Anime announced', 'A trailer']})
    item = Item('x', 'アニメ発表', 'https://example.com/a', 'Comic Natalie', '予告', 'news', None)
    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as c:
        out = await translate_item(c, item, 'http://translator:5000/translate')
    assert out.title == 'Anime announced' and out.original_title == item.title
    assert out.requires_review and out.category == 'trailer'
    assert out.fingerprint == item.fingerprint


@pytest.mark.asyncio
async def test_x_is_unconfirmed():
    def api(request):
        assert request.headers['Authorization'] == 'Bearer test'
        assert 'from:Example' in request.url.params['query']
        return httpx.Response(200, json={'data': [{'id': '123', 'author_id': '4', 'text': 'Rumor ' * 40, 'created_at': '2026-12-29T00:00:00Z'}], 'includes': {'users': [{'id': '4', 'username': 'Example'}]}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as c:
        out = await fetch_x(c, 'test', valid_accounts('@Example,invalid handle'), datetime(2026, 12, 29, tzinfo=timezone.utc))
    assert len(out) == 1
    assert out[0].requires_review and out[0].category == 'unconfirmed'
    assert out[0].url == 'https://x.com/Example/status/123'
    assert len(out[0].summary) <= 121


@pytest.mark.asyncio
async def test_poster_exact_match():
    def api(request):
        return httpx.Response(200, json={'data': {'Page': {'media': [
            {'title': {'english': 'Example Anime'}, 'coverImage': {'large': 'https://example.com/cover.jpg'}},
            {'title': {'english': 'Other Anime'}, 'coverImage': {'large': 'https://example.com/other.jpg'}},
        ]}}})
    async with httpx.AsyncClient(transport=httpx.MockTransport(api)) as c:
        lookup = PosterLookup()
        assert await lookup.for_title(c, '“Example Anime” gets sequel') == 'https://example.com/cover.jpg'
        assert await lookup.for_title(c, 'Unrelated title') is None


def test_caption_escapes_and_labels():
    a = SimpleNamespace(category='unconfirmed', title='A < B', summary='rumor', source='X / @Example',
                        original_title=None, image_credit=None)
    result = caption(a)
    assert 'A &lt; B' in result and 'Unverified report' in result


@pytest.mark.asyncio
async def test_photo_rejection_falls_back_to_text():
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import SendPhoto
    from app.publisher import send_article
    from unittest.mock import AsyncMock
    api = SimpleNamespace(send_photo=AsyncMock(side_effect=TelegramBadRequest(method=SendPhoto(chat_id=1, photo='https://example.com/p.jpg'), message='bad image')),
                          send_message=AsyncMock(return_value=SimpleNamespace(message_id=99)))
    article = SimpleNamespace(id=1, category='news', title='Example', summary='News', source='Source',
                              url='https://example.com/a', image_url='https://example.com/p.jpg',
                              original_title=None, image_credit='Source')
    result = await send_article(api, 1, article)
    assert result.message_id == 99
    api.send_photo.assert_awaited_once()
    api.send_message.assert_awaited_once()
