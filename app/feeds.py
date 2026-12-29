"""Collect public RSS/Atom metadata; don't reproduce full articles."""
import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import feedparser
import httpx
from bs4 import BeautifulSoup


@dataclass(frozen=True)
class Item:
    fingerprint: str
    title: str
    url: str
    source: str
    summary: str
    category: str
    published_at: datetime | None
    image_url: str | None = None
    image_credit: str | None = None
    original_title: str | None = None
    requires_review: bool = False


def clean_url(value: str) -> str:
    parts = urlsplit(value.strip())
    if parts.scheme not in ('http', 'https') or not parts.netloc:
        return ''
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if not (k.lower().startswith('utm_') or k.lower() in {'fbclid', 'gclid'})])
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path.rstrip('/') or '/', query, ''))


def category_for(title: str, summary: str, source: str) -> str:
    text = f'{title} {summary}'.lower()
    if source.lower().startswith('r/'):
        return 'community'
    if any(x in text for x in ('leak', 'rumor', 'rumour', 'reportedly', 'unconfirmed', 'リーク', '噂')):
        return 'unconfirmed'
    if any(x in text for x in ('hindi dub', 'hindi-dub', 'hindi dubbed')):
        return 'hindi_dub'
    if any(x in text for x in ('english dub', 'english-dub', 'english dubbed', 'dub cast')):
        return 'english_dub'
    if any(x in text for x in ('postpone', 'delay', 'reschedul')):
        return 'delay'
    if any(x in text for x in ('trailer', 'teaser', 'promo video')):
        return 'trailer'
    return 'news'


def image_link(value: str) -> str | None:
    # Telegram fetches the public image; don't fetch arbitrary URLs from the VPS.
    try:
        url = clean_url(value)
        return url if url.startswith('https://') else None
    except ValueError:
        return None


def feed_image(entry) -> str | None:
    for media in [*entry.get('media_content', []), *entry.get('media_thumbnail', []), *entry.get('links', [])]:
        mime = media.get('type', '')
        if mime and not mime.startswith('image/'):
            continue
        if media.get('medium') not in (None, 'image'):
            continue
        if mime.startswith('image/') or media.get('medium') == 'image' or media in entry.get('media_thumbnail', []):
            url = image_link(media.get('url', media.get('href', '')))
            if url:
                return url
    return None


def parse_feed(xml: str | bytes, source: str, limit: int) -> list[Item]:
    feed = feedparser.parse(xml)
    result = []
    for entry in feed.entries[:limit]:
        title = BeautifulSoup(str(entry.get('title', '')), 'html.parser').get_text(' ', strip=True)[:300]
        url = clean_url(str(entry.get('link', '')))
        if not title or not url:
            continue
        summary = BeautifulSoup(str(entry.get('summary', '')), 'html.parser').get_text(' ', strip=True)[:450]
        published = None
        time_struct = entry.get('published_parsed') or entry.get('updated_parsed')
        if time_struct:
            try:
                published = datetime(*time_struct[:6], tzinfo=timezone.utc)
            except (TypeError, ValueError, OverflowError):
                pass
        image = feed_image(entry)
        result.append(Item(hashlib.sha256(url.encode()).hexdigest(), title, url, source, summary, category_for(title, summary, source), published, image, source if image else None))
    return result


async def fetch_feed(client: httpx.AsyncClient, name: str, url: str, limit: int) -> list[Item]:
    response = await client.get(url, follow_redirects=True)
    response.raise_for_status()
    if len(response.content) > 3_000_000:
        raise ValueError(f'Feed too large: {name}')
    parsed = feedparser.parse(response.content)
    if not parsed.version:
        raise ValueError(f'Expected RSS/Atom from {name}')
    return parse_feed(response.content, name, limit)
