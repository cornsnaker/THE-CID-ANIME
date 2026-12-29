import asyncio
import logging

import httpx
from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from .config import get_settings
from .feeds import fetch_feed
from .models import Article, Base, FeedCheckpoint
from .publisher import caption, publish

logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log = logging.getLogger('cid-anime')
settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
Session = async_sessionmaker(engine, expire_on_commit=False)
bot = Bot(settings.bot_token)
dp = Dispatcher()


def is_admin(user_id: int | None) -> bool:
    return user_id is not None and user_id in settings.admins


@dp.message(CommandStart())
async def start(message: Message):
    await message.answer('🎌 <b>THE CID ANIME</b>\\nAnime news, dub announcements and release updates.\\n\\nUpdates are published to our channel.', parse_mode='HTML')


@dp.message(Command('status'))
async def status(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    async with Session() as session:
        counts = (await session.execute(select(Article.status, func.count(Article.id)).group_by(Article.status))).all()
    await message.answer('📊 Article queue\\n' + ('\\n'.join(f'{s}: {n}' for s, n in counts) or 'Empty'))


@dp.message(Command('pending'))
async def pending(message: Message):
    if not is_admin(message.from_user.id if message.from_user else None):
        return
    async with Session() as session:
        articles = (await session.scalars(select(Article).where(Article.status == 'pending').order_by(Article.id.desc()).limit(10))).all()
    if not articles:
        await message.answer('✅ No pending articles.')
    for article in articles:
        kb = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text='✅ Publish', callback_data=f'approve:{article.id}'),
            InlineKeyboardButton(text='❌ Reject', callback_data=f'reject:{article.id}')
        ]])
        await message.answer(caption(article), parse_mode='HTML', reply_markup=kb, disable_web_page_preview=True)


@dp.callback_query(F.data.startswith(('approve:', 'reject:')))
async def moderate(query: CallbackQuery):
    if not is_admin(query.from_user.id):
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
            await session.commit()
            await query.answer('Rejected')
            if query.message:
                await query.message.edit_reply_markup(reply_markup=None)
            return
        try:
            article.telegram_message_id = await publish(bot, settings.channel_id, article)
        except Exception:
            log.exception('Failed to publish article %s', article_id)
            await query.answer('Publish failed; check logs', show_alert=True)
            return
        article.status = 'posted'
        await session.commit()
    await query.answer('Published!')
    if query.message:
        await query.message.edit_reply_markup(reply_markup=None)


async def collect_once(client: httpx.AsyncClient):
    for name, url in settings.feeds:
        try:
            items = await fetch_feed(client, name, url, settings.max_entries_per_feed)
            async with Session() as session:
                checkpoint = await session.get(FeedCheckpoint, url)
                first_run = checkpoint is None
                if first_run:
                    session.add(FeedCheckpoint(url=url, initialized=True))
                added = 0
                for item in reversed(items):
                    if await session.scalar(select(Article.id).where(Article.fingerprint == item.fingerprint)):
                        continue
                    initial_status = 'skipped' if first_run and settings.initial_skip_existing else 'pending'
                    session.add(Article(fingerprint=item.fingerprint, title=item.title, url=item.url, source=item.source, summary=item.summary, category=item.category, published_at=item.published_at, status=initial_status))
                    added += 1
                await session.commit()
            log.info('%s: found=%d new=%d initial=%s', name, len(items), added, first_run)
        except Exception:
            log.exception('Failed fetching %s', name)


async def auto_post():
    if not settings.auto_publish:
        return
    async with Session() as session:
        articles = (await session.scalars(select(Article).where(Article.status == 'pending', Article.category.notin_(['community', 'unconfirmed'])).order_by(Article.id).limit(10).with_for_update(skip_locked=True))).all()
        for article in articles:
            try:
                article.telegram_message_id = await publish(bot, settings.channel_id, article)
                article.status = 'posted'
                await session.commit()
                await asyncio.sleep(settings.post_delay_seconds)
            except Exception:
                log.exception('Auto post failed for %s', article.id)
                await session.rollback()
                break


async def collector():
    async with httpx.AsyncClient(timeout=25, headers={'User-Agent': 'TheCIDAnimeBot/1.0 (RSS news reader)'}) as client:
        while True:
            await collect_once(client)
            await auto_post()
            await asyncio.sleep(max(60, settings.poll_seconds))


async def main():
    for attempt in range(30):
        try:
            async with engine.begin() as conn:
                await conn.run_sync(Base.metadata.create_all)
            break
        except Exception:
            if attempt == 29:
                raise
            await asyncio.sleep(2)
    task = asyncio.create_task(collector())
    try:
        await dp.start_polling(bot)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await bot.session.close()
        await engine.dispose()


if __name__ == '__main__':
    asyncio.run(main())
