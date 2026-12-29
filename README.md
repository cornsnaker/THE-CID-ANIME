# 🎌 THE CID ANIME — News & Notifications Bot

An open-source Python Telegram bot that collects anime news from RSS feeds and publishes approved updates to a channel. Includes news categories, Hindi/English dub keyword detection, PostgreSQL storage, deduplication and Docker deployment.

## Features
- RSS/Atom sources: Crunchyroll News, Anime News Network, MyAnimeList and Reddit (subject to accessibility).
- Hindi dub, English dub, trailer, delay and unconfirmed news classifications (keyword-based, not verified language availability).
- Telegram admin approval using `/pending` and Publish/Reject buttons, plus `/status`.
- Safe defaults: human approval and skip old articles on initial feed sync.
- PostgreSQL article queue; URL-based deduplication; Docker Compose.
- Tests via GitHub Actions.

## Ubuntu deployment

1. Create a bot with @BotFather, add it as administrator to your Telegram channel with permission to post.
2. Clone the repository:

```bash
git clone https://github.com/cornsnaker/THE-CID-ANIME.git
cd THE-CID-ANIME
cp .env.example .env
nano .env
```

3. Set `BOT_TOKEN`, `CHANNEL_ID`, `ADMIN_IDS` (your numeric Telegram user ID), and a strong `POSTGRES_PASSWORD`. Do not commit your `.env` file.
4. Start:

```bash
docker compose up -d --build
docker compose logs -f bot
```

5. Message your bot `/start` then `/pending` to review new articles and tap Publish or Reject. Use `/status` to inspect queue counts.

Set `AUTO_PUBLISH=true` in `.env` only if you deliberately want automatic posting. Community posts and explicitly unconfirmed reports still require admin approval. This does **not** verify information independently.

### Source feeds

Customize `NEWS_FEEDS` as a semicolon-separated list of `Name|https://feed.url`. RSS feeds may change or be unavailable on some VPS networks.

### Tests

```bash
pip install -r requirements.txt
python -m pytest -q
```

## Scope and limitations
- This v1 is an RSS news collector, **not yet** a full AniList schedule tracker, real-time dub availability checker, AI translation system, or social media leak scraper.
- Hindi and English dub categories are keyword matches and require independent confirmation.
- Posts link to original sources. Follow each feed's copyright terms and rate limits.
- Telegram send and database commit are not atomic. An interruption after send can lead to a duplicate on retry. Run only one bot instance.
- Schema creation uses SQLAlchemy create_all. Add migrations before making production schema changes.

## Roadmap
AniList GraphQL, verified episode schedules, official dub releases, user subscriptions, admin dashboard, and source reputation.

Licensed under MIT; see LICENSE.
