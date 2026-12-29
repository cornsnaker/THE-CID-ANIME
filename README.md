# 🎌 THE CID ANIME — News & Notifications Bot v2

Unofficial complementary Telegram news and scheduled-broadcast notifications bot. Python, Aiogram, PostgreSQL, Docker Compose.

## Features
- RSS/Atom news: Crunchyroll News, Anime News Network and MyAnimeList; configurable additional feeds.
- Hindi/English dub, trailer, delay and unconfirmed-news keyword classifications (not verified language availability).
- Posters from feed-provided media, plus AniList cover lookup for exact quoted titles and episode alerts. If unavailable, text posting still works.
- AniList upcoming broadcast notifications, in IST, using a narrow rolling time window and episode-level deduplication. **Not** proof of a stream, subtitle or dub going live.
- Japanese anime-related news from Comic Natalie; optional Japanese-to-English LibreTranslate machine translation. Original link and title retained; Japanese posts require review.
- Optional X official recent-search integration for selected public accounts. Preview + link, every report requires manual review regardless of keywords. Never imports leaked images or videos.
- PostgreSQL persistent queue, safe initial sync, moderator buttons, /pending, /status, /sources. Optional auto-publishing excludes unverified and review-required items.

## Update an existing VPS installation (preserves existing database and .env)

```bash
cd ~/THE-CID-ANIME
git pull --ff-only origin main
docker compose up -d --build
docker compose logs --tail=100 -f bot
```

The startup migration adds four columns to your current articles table without deleting rows. Never run `docker compose down -v` unless you deliberately want to erase data. Defaults: AniList schedule notifications and poster lookup enabled, Japanese feed enabled, X disabled without token, Japanese originals require review if translation isn't configured. Existing .env settings take precedence. /sources displays runtime source status.

### Japanese translation (no paid API key for local installation)

In the existing .env, add/update:

```ini
JAPANESE_FEEDS=Comic Natalie|https://natalie.mu/comic/feed/news
TRANSLATION_URL=http://translator:5000/translate
```

```bash
docker compose --profile translation up -d --build
docker compose logs -f translator
```

LibreTranslate downloads Japanese/English models on startup; allow disk space, CPU/RAM and a few minutes, depending on server/network. It is not exposed to the public internet. The model volume persists. If desired configure a trusted external LibreTranslate /translate URL and TRANSLATION_API_KEY instead. If a configured translator fails, new Japanese stories retry on later collection cycles rather than being marked translated. Existing Japanese queue entries are not automatically retro-translated. Review translations, especially names and dates.

### X leak/news monitoring (official API)

Get a developer bearer token with recent search access at https://developer.x.com/. X access and usage may be paid. In .env:

```ini
X_BEARER_TOKEN=YOUR_BEARER_TOKEN
X_ACCOUNTS=SugoiLITE,AIR_News01,animetv_jp
X_POLL_SECONDS=900
```

```bash
docker compose up -d --force-recreate bot
```

These are configurable example accounts, not verified authorities. The bot searches their public original posts from the last 24 hours (bounded pagination; at most 150 matches per cycle); replies and reposts are excluded. First-sync skipping obeys INITIAL_SKIP_EXISTING. Every post is treated as unconfirmed and routed to manual approval. Rate-limited sources back off; 401/402/403/404 also back off. Respect X developer terms and account deletion/redistribution requirements; use public-source links and review content rather than republishing leaks. Set a budget in the developer portal; no guaranteed free access.

### Episode alerts and posters

```ini
ENABLE_ANILIST=true
ENABLE_POSTERS=true
ANILIST_POLL_SECONDS=600
EPISODE_LEAD_MINUTES=15
EPISODE_LOOKBACK_MINUTES=60
```

The bot queries upcoming and recently scheduled items, not a historical anime catalogue. Alerts are deduplicated by anime ID and episode number, so a schedule move may require manual correction; exact release timing may differ. AniList only aims to guarantee future schedule data. Disable AniList with ENABLE_ANILIST=false if not permitted for your use. Disable ENABLE_POSTERS if you lack rights to display source-supplied pictures; posters may be copyrighted and the source credit is not a license. For news without feed images, only unambiguous exact-title matches are used. Telegram photo retrieval may fail; the bot falls back to text.

## Fresh Ubuntu deployment

```bash
git clone https://github.com/cornsnaker/THE-CID-ANIME.git
cd THE-CID-ANIME
cp .env.example .env
nano .env
docker compose up -d --build
docker compose logs -f bot
```

Set BOT_TOKEN (create a separate bot with @BotFather), CHANNEL_ID, ADMIN_IDS (numeric user IDs, comma-separated), and a long URL-safe POSTGRES_PASSWORD (letters/numbers recommended). Add bot to channel as admin with permission to post. Do not reuse a bot with an active webhook. Keep .env private.

### Telegram commands
- /start — introduction.
- /status — queue counts.
- /sources — source status and integration configuration.
- /pending — latest 10 unreviewed items; original source, Publish and Reject buttons.

Admin commands work in private bot chat only. AUTO_PUBLISH=false is recommended. If AUTO_PUBLISH=true, ordinary articles and scheduled alerts can publish automatically but Japanese and X items require approval. Setting INITIAL_SKIP_EXISTING=false on a fresh source imports its current items; use with caution. Existing skipped status does not change retroactively.

### Sources & tests

NEWS_FEEDS and JAPANESE_FEEDS accept semicolon-separated Name|https://url entries. Empty JAPANESE_FEEDS disables that feed. Source API terms:
- https://docs.anilist.co/guide/terms-of-use
- https://docs.anilist.co/reference/object/airingschedule
- https://docs.x.com/x-api/posts/search-recent-posts
- https://docs.libretranslate.com/guides/api_usage/

Only use these integrations as permitted; the service is an unofficial alerts companion, not a mirrored database. Do not harvest bulk data or use it as a competing AniList tracker. No raw datasets are stored. Queue records store article/event metadata and links for moderation and deduplication. Review source licensing and platform terms before republishing content. Use one bot instance. Telegram sending and database commits are non-atomic; a crash at the wrong time can cause a duplicate. No API can guarantee exact source availability.

```bash
pip install -r requirements.txt
python -m pytest -q
python -m compileall -q app
```

Tests use mocked external APIs; live access depends on your VPS, token, model readiness and provider policies.

MIT License — see LICENSE.
