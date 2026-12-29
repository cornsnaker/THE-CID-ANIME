"""Optional providers. No browser scraping, no unofficial X API."""
import hashlib
import logging
import re
import time
import unicodedata
from dataclasses import replace
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo

import httpx

from .feeds import Item, category_for, image_link

log = logging.getLogger(__name__)
ANILIST = 'https://graphql.anilist.co'
IST = ZoneInfo('Asia/Kolkata')
SCHEDULE_QUERY = """
query ($page: Int!, $start: Int!, $end: Int!) {
  Page(page: $page, perPage: 50) {
    pageInfo { hasNextPage }
    airingSchedules(airingAt_greater: $start, airingAt_lesser: $end, sort: TIME) {
      id episode airingAt
      media { id isAdult format siteUrl title { english romaji native } coverImage { large } }
    }
  }
}
"""
POSTER_QUERY = """
query ($title: String!) {
  Page(page: 1, perPage: 5) {
    media(search: $title, type: ANIME, isAdult: false) {
      title { english romaji native } coverImage { large }
    }
  }
}
"""


async def graphql(client, query, variables):
    response = await client.post(ANILIST, json={'query': query, 'variables': variables})
    response.raise_for_status()
    data = response.json()
    if data.get('errors') or not data.get('data'):
        raise ValueError('AniList returned a GraphQL error')
    return data['data']['Page']


def episode_item(row) -> Item | None:
    media = row.get('media') or {}
    if media.get('isAdult') or not media.get('id') or media.get('format') not in ('TV', 'TV_SHORT', 'ONA', 'OVA', 'SPECIAL'):
        return None
    titles = media.get('title') or {}
    title = titles.get('english') or titles.get('romaji') or titles.get('native')
    if not title:
        return None
    episode = int(row['episode'])
    at = datetime.fromtimestamp(int(row['airingAt']), tz=timezone.utc)
    date = at.astimezone(IST).strftime('%d %b %Y, %I:%M %p IST')
    event = f"anilist:episode:{media['id']}:{episode}"
    cover = image_link((media.get('coverImage') or {}).get('large') or '')
    return Item(hashlib.sha256(event.encode()).hexdigest(),
                f'{title} — Episode {episode}', f"https://anilist.co/anime/{media['id']}",
                'AniList (unofficial broadcast alert)',
                f'Scheduled broadcast: {date}. Streaming availability and dub releases are not verified.',
                'episode', at, cover, 'AniList cover' if cover else None)


async def fetch_episodes(client, lead_minutes, lookback_minutes, now=None):
    now = int(time.time()) if now is None else now
    start = now - min(max(lookback_minutes, 0), 1440) * 60
    end = now + min(max(lead_minutes, 0), 120) * 60
    result = []
    for page in range(1, 6):
        payload = await graphql(client, SCHEDULE_QUERY, {'page': page, 'start': start, 'end': end})
        for row in payload.get('airingSchedules', []):
            item = episode_item(row)
            if item:
                result.append(item)
        if not payload.get('pageInfo', {}).get('hasNextPage'):
            return result
    log.warning('AniList result exceeded 5 pages; narrow the episode window')
    return result


def normalize(value):
    return ''.join(c for c in unicodedata.normalize('NFKC', value).casefold() if c.isalnum())


def title_candidates(title):
    quoted = re.findall(r'「([^」]+)」|『([^』]+)』|“([^”]+)”|"([^"]+)"', title)
    candidates = [next(t for t in group if t) for group in quoted]
    candidates += [re.split(r'\s+[—–|:]\s+', title, maxsplit=1)[0]]
    return list(dict.fromkeys(s.strip() for s in candidates if 2 <= len(s.strip()) <= 120))


class PosterLookup:
    """On-demand exact title matches only. Short bounded cache, no media catalogue."""
    def __init__(self):
        self.cache = {}
        self.cooldown = 0.0

    async def for_title(self, client, title):
        for candidate in title_candidates(title)[:2]:
            key = normalize(candidate)
            if key in self.cache:
                if self.cache[key]:
                    return self.cache[key]
                continue
            if time.monotonic() < self.cooldown:
                return None
            try:
                page = await graphql(client, POSTER_QUERY, {'title': candidate})
                matches = [m for m in page.get('media', [])
                           if key in {normalize(x) for x in (m.get('title') or {}).values() if x}]
                cover = image_link((matches[0].get('coverImage') or {}).get('large') or '') if len(matches) == 1 else None
                if len(self.cache) >= 128:
                    self.cache.clear()
                self.cache[key] = cover
                if cover:
                    return cover
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code == 429:
                    self.cooldown = time.monotonic() + 900
                log.warning('AniList poster lookup HTTP %s', exc.response.status_code)
                return None
            except Exception:
                log.warning('AniList poster lookup unavailable')
                return None
        return None


def has_japanese(text):
    return bool(re.search(r'[\u3040-\u30ff\u3400-\u9fff]', text))


def anime_news(item):
    return bool(re.search(r'アニメ|劇場版|声優|放送|anime|animation', item.title + ' ' + item.summary, re.I))


async def translate_item(client, item, url, api_key=''):
    if not url or not has_japanese(item.title + item.summary):
        return replace(item, requires_review=True)
    values = [item.title]
    if item.summary:
        values.append(item.summary[:250])
    payload = {'q': values, 'source': 'ja', 'target': 'en', 'format': 'text'}
    if api_key:
        payload['api_key'] = api_key
    r = await client.post(url, json=payload, timeout=60)
    r.raise_for_status()
    translated = r.json()['translatedText']
    if not isinstance(translated, list) or len(translated) != len(values) or not all(isinstance(x, str) and x.strip() for x in translated):
        raise ValueError('Unexpected translation response')
    title = translated[0][:300]
    summary = translated[1][:300] if len(translated) == 2 else ''
    category = category_for(title, summary, item.source)
    if item.category == 'unconfirmed':
        category = 'unconfirmed'
    return replace(item, title=title, summary=summary, original_title=item.title,
                   category=category, requires_review=True)


def valid_accounts(raw):
    return list(dict.fromkeys(x for x in (v.strip().lstrip('@') for v in raw.split(','))
                              if re.fullmatch(r'[A-Za-z0-9_]{1,15}', x)))[:10]


async def fetch_x(client, token, accounts, now=None):
    """Collect links to public reports; keep every report in manual review."""
    results = []
    if not accounts:
        return results
    since = (now or datetime.now(timezone.utc)) - timedelta(hours=24)
    query = '(' + ' OR '.join('from:' + a for a in accounts) + ') -is:retweet -is:reply'
    params = {'query': query, 'max_results': 50, 'start_time': since.isoformat(timespec='seconds').replace('+00:00', 'Z'),
              'tweet.fields': 'created_at,author_id', 'expansions': 'author_id', 'user.fields': 'username'}
    for _ in range(3):
        r = await client.get('https://api.x.com/2/tweets/search/recent',
                             params=params, headers={'Authorization': f'Bearer {token}'})
        r.raise_for_status()
        payload = r.json()
        if payload.get('errors') and not payload.get('data'):
            raise ValueError('X returned an API error')
        users = {u['id']: u['username'] for u in payload.get('includes', {}).get('users', [])}
        for post in payload.get('data') or []:
            account = users.get(post.get('author_id'), '')
            if account.casefold() not in {a.casefold() for a in accounts}:
                continue
            pid = str(post.get('id', ''))
            if not pid.isdigit():
                continue
            url = f'https://x.com/{account}/status/{pid}'
            date = datetime.fromisoformat(post['created_at'].replace('Z', '+00:00')) if post.get('created_at') else None
            # Keep a short preview, never mirror the full post or any leaked media.
            body = ' '.join(post.get('text', '').split())
            preview = body[:120] + ('…' if len(body) > 120 else '')
            results.append(Item(hashlib.sha256(url.encode()).hexdigest(), f'Report from @{account}',
                                url, f'X / @{account}', preview, 'unconfirmed', date,
                                requires_review=True))
        next_token = payload.get('meta', {}).get('next_token')
        if not next_token:
            break
        params['next_token'] = next_token
    return results
