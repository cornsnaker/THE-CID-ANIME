import asyncio
import logging
import time
from dataclasses import asdict, replace

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import get_settings
from .feeds import category_for, fetch_feed
from .integrations import PosterLookup, anime_news, fetch_episodes, fetch_x, translate_item, valid_accounts
from .models import Article, Base, FeedCheckpoint
from .publisher import publish, send_article

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('cid-anime')
# Don't log URLs that might contain credentials.
logging.getLogger('httpx').setLevel(logging.WARNING)
settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)
bot = Bot(settings.bot_token)
dp = Dispatcher()
posters = PosterLookup()
health = {}
cooldowns = {}
MIGRATIONS = (
    'ALTER TABLE articles ADD COLUMN IF NOT EXISTS image_url TEXT',
    'ALTER TABLE articles ADD COLUMN IF NOT EXISTS image_credit TEXT',
    'ALTER TABLE articles ADD COLUMN IF NOT EXISTS original_title TEXT',
    'ALTER TABLE articles ADD COLUMN IF NOT EXISTS requires_review BOOLEAN NOT NULL DEFAULT FALSE',
)


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in settings.admins


def is_private_admin(message: Message):
    return message.chat.type == 'private' and is_admin(message.from_user.id if message.from_user else None)


def client():
    return httpx.AsyncClient(timeout=25, headers={'User-Agent': 'TheCIDAnimeBot/2.0 (news notifications)'})


async def add_poster(article):
    if not settings.enable_posters or not settings.enable_anilist or article.image_url or article.category in ('community', 'unconfirmed', 'episode'):
        return
    async with client() as http:
        image = await posters.for_title(http, article.original_title or article.title)
        if image:
            article.image_url = image
            article.image_credit = 'AniList cover (title match)'


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer('🎌 <b>THE CID ANIME</b>\n📰 Anime news • 🎙 Dub updates • 📺 Episode schedules\n\nUpdates are published to our channel.\nAdmins: /pending · /status · /sources', parse_mode='HTML')


@dp.message(Command('status'))
async def status(message: Message):
    if not is_private_admin(message):
        return
    async with Session() as session:
        counts = (await session.execute(select(Article.status, func.count(Article.id)).group_by(Article.status))).all()
    await message.answer('📊 Article queue\n' + ('\n'.join(f'{s}: {n}' for s, n in counts) or 'Empty'))


@dp.message(Command('sources'))
async def sources(message: Message):
    if not is_private_admin(message):
        return
    lines = ['📡 Source health',
             f"🖼 Posters: {'enabled' if settings.enable_posters else 'disabled'}",
             f"📺 AniList: {'enabled' if settings.enable_anilist else 'disabled'}",
             f"🌐 Translation: {'configured' if settings.translation_url else 'not configured; Japanese originals need review'}",
             f"🐦 X: {'configured' if settings.x_bearer_token else 'disabled (no bearer token)'}"]
    lines += [f'{name}: {state}' for name, state in health.items()]
    await message.answer('\n'.join(lines)[:3900])


@dp.message(Command('pending'))
async def pending(message: Message):
    if not is_private_admin(message):
        return
    async with Session() as session:
        articles = (await session.scalars(select(Article).where(Article.status == 'pending').order_by(Article.id.desc()).limit(10))).all()
    if not articles:
        await message.answer('✅ No pending articles.')
    for article in articles:
        await add_poster(article)
        kb = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text='🔗 Original source', url=article.url)],
            [InlineKeyboardButton(text='✅ Publish', callback_data=f'approve:{article.id}'),
             InlineKeyboardButton(text='❌ Reject', callback_data=f'reject:{article.id}')]
        ])
        await send_article(bot, message.chat.id, article, kb, settings.enable_posters, preview=True)


@dp.callback_query(F.data.startswith('approve:') | F.data.startswith('reject:'))
async def moderate(query: CallbackQuery):
    if not is_admin(query.from_user.id) or not query.message or query.message.chat.type != 'private':
        await query.answer('Admin only', show_alert=True)
        return
    verb, raw_id = query.data.split(':', 1)
    try:
        article_id = int(raw_id)
    except ValueError:
        await query.answer('Invalid article')
        return
    async with Session() as session:
        article = await session.get(Article, article_id, with_for_update=True)
        if not article or article.status != 'pending':
            await query.answer('Already handled')
            return
        if verb == 'reject':
            article.status = 'rejected'
        else:
            try:
                await add_poster(article)
                article.telegram_message_id = await publish(bot, settings.channel_id, article, settings.enable_posters)
            except Exception as exc:
                log.error('Failed publishing article %s: %s', article_id, type(exc).__name__)
                await query.answer('Publish failed; check logs', show_alert=True)
                return
            article.status = 'posted'
        await session.commit()
    await query.answer('Published!' if verb == 'approve' else 'Rejected')
    if isinstance(query.message, Message):
        await query.message.edit_reply_markup(reply_markup=None)


async def store_items(key, items, skip_first=True):
    async with Session() as session:
        first = await session.get(FeedCheckpoint, key) is None
        if first:
            await session.execute(insert(FeedCheckpoint).values(url=key, initialized=True).on_conflict_do_nothing())
        added = 0
        for item in reversed(items):
            values = asdict(item)
            values['status'] = 'skipped' if skip_first and first and settings.initial_skip_existing else 'pending'
            # The database uniqueness constraint is the final deduplication guard.
            stmt = insert(Article).values(**values).on_conflict_do_nothing(index_elements=['fingerprint'])
            result = await session.execute(stmt)
            added += result.rowcount
        await session.commit()
    return added


def source_error(name, exc):
    if isinstance(exc, httpx.HTTPStatusError):
        code = exc.response.status_code
        health[name] = f'HTTP {code}'
        if code == 429:
            raw = exc.response.headers.get('Retry-After', '')
            delay = max(900, int(raw)) if raw.isdigit() else 3600
            cooldowns[name] = time.monotonic() + delay
        elif code in (401, 403, 404, 402):
            cooldowns[name] = time.monotonic() + 3600
    else:
        health[name] = type(exc).__name__
    log.warning('%s unavailable: %s', name, health[name])


def ready(name):
    return time.monotonic() >= cooldowns.get(name, 0)


async def collect_feeds(http):
    sources = [(name, url, False) for name, url in settings.feeds]
    sources += [(name, url, True) for name, url in settings.parse_feeds(settings.japanese_feeds)]
    for name, url, japanese in sources:
        if not ready(name):
            continue
        try:
            items = await fetch_feed(http, name, url, settings.max_entries_per_feed)
            if japanese:
                items = [i for i in items if anime_news(i)]
                # Translate only new entries; if a configured translator is not ready,
                # leave new items eligible for retry instead of losing the originals.
                async with Session() as session:
                    known = set((await session.scalars(select(Article.fingerprint).where(Article.fingerprint.in_([i.fingerprint for i in items])))).all())
                items = [await translate_item(http, i, settings.translation_url, settings.translation_api_key)
                         for i in items if i.fingerprint not in known]
            count = await store_items(url, items)
            health[name] = f'OK; {count} new'
            log.info('%s: %d new', name, count)
        except Exception as exc:
            source_error(name, exc)


async def collect_anilist(http):
    if not ready('AniList'):
        return
    try:
        items = await fetch_episodes(http, settings.episode_lead_minutes, settings.episode_lookback_minutes)
        # The window is deliberately narrow; no historical import on initial startup.
        # Most recent ordering first before store_items reverses.
        count = await store_items('anilist:episode-window', list(reversed(items)), skip_first=False)
        health['AniList'] = f'OK; {count} new'
        log.info('AniList: %d new scheduled episodes', count)
    except Exception as exc:
        source_error('AniList', exc)


async def collect_x(http):
    if not ready('X'):
        return
    try:
        accounts = valid_accounts(settings.x_accounts)
        if not accounts:
            health['X'] = 'No valid handles configured'
            return
        items = await fetch_x(http, settings.x_bearer_token, accounts)
        count = await store_items('x:recent:' + ','.join(sorted(a.lower() for a in accounts)), items)
        health['X'] = f'OK; {count} new (manual review)'
        log.info('X: %d new reports', count)
    except Exception as exc:
        source_error('X', exc)


async def auto_post():
    if not settings.auto_publish:
        return
    for _ in range(10):
        async with Session() as session:
            article = await session.scalar(
                select(Article).where(Article.status == 'pending', Article.requires_review.is_(False),
                                      Article.category.notin_(['community', 'unconfirmed']))
                .order_by(Article.id).limit(1).with_for_update(skip_locked=True))
            if not article:
                break
            if category_for(article.title, article.summary, article.source) in ('unconfirmed', 'community'):
                article.requires_review = True
                await session.commit()
                continue
            try:
                await add_poster(article)
                article.telegram_message_id = await publish(bot, settings.channel_id, article, settings.enable_posters)
                article.status = 'posted'
                await session.commit()
            except Exception as exc:
                log.error('Auto post failed for %s: %s', article.id, type(exc).__name__)
                break
        await asyncio.sleep(max(1, settings.post_delay_seconds))


async def repeat(fn, interval, use_http=True):
    async with client() as http:
        while True:
            try:
                if use_http:
                    await fn(http)
                else:
                    await fn()
            except Exception as exc:
                log.error('Job %s failed: %s', fn.__name__, type(exc).__name__)
            await asyncio.sleep(interval)


async def main():
    for attempt in range(30):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
                for statement in MIGRATIONS:
                    await conn.execute(text(statement))
            break
        except Exception:
            if attempt == 29:
                raise
            await asyncio.sleep(2)
    tasks = [asyncio.create_task(repeat(collect_feeds, max(120, settings.poll_seconds))),
             asyncio.create_task(repeat(auto_post, 30, use_http=False))]
    if settings.enable_anilist:
        tasks.append(asyncio.create_task(repeat(collect_anilist, max(300, settings.anilist_poll_seconds))))
    if settings.x_bearer_token:
        tasks.append(asyncio.create_task(repeat(collect_x, max(300, settings.x_poll_seconds))))
    try:
        await dp.start_polling(bot)
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await bot.session.close()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
