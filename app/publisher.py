import html
import logging
from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, LinkPreviewOptions
from .models import Article

log = logging.getLogger(__name__)
CATEGORY = {
    'news': ('📰', 'ANIME NEWS'),
    'hindi_dub': ('🇮🇳', 'HINDI DUB UPDATE'),
    'english_dub': ('🎙', 'ENGLISH DUB UPDATE'),
    'trailer': ('🎬', 'NEW TRAILER'),
    'delay': ('⚠️', 'SCHEDULE UPDATE'),
    'unconfirmed': ('🔎', 'UNCONFIRMED REPORT'),
    'community': ('💬', 'COMMUNITY DISCUSSION'),
    'episode': ('📺', 'EPISODE SCHEDULE'),
}


def caption(article: Article, photo=False) -> str:
    emoji, label = CATEGORY.get(article.category, CATEGORY['news'])
    parts = [f'{emoji} <b>THE CID ANIME | {label}</b>', '', f'<b>{html.escape(article.title[:235])}</b>']
    if article.summary:
        parts += ['', html.escape(article.summary[:230 if photo else 300])]
    if article.original_title:
        parts += ['', '🌐 Machine-translated from Japanese; verify the original.']
        if not photo:
            parts += [html.escape(article.original_title[:200])]
    if article.category in ('unconfirmed', 'community'):
        parts += ['', '⚠️ Unverified report — not an official confirmation.']
    parts += ['', f'📡 Source: {html.escape(article.source[:100])}']
    if photo and article.image_credit:
        parts += [f'🖼 Artwork: {html.escape(article.image_credit[:75])}']
    parts += ['', '#TheCIDAnime #AnimeNews' + (' #EpisodeSchedule' if article.category == 'episode' else '')]
    return '\n'.join(parts)


def article_keyboard(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text='🔗 Read original source', url=url),
    ]])


async def send_article(bot: Bot, chat_id, article: Article, keyboard=None, posters=True, preview=False):
    keyboard = keyboard or article_keyboard(article.url)
    if posters and article.image_url:
        photo_caption = caption(article, photo=True)
        if len(photo_caption.encode('utf-16-le')) // 2 <= 1024:
            try:
                return await bot.send_photo(chat_id, article.image_url, caption=photo_caption,
                                            parse_mode='HTML', reply_markup=keyboard)
            except TelegramBadRequest:
                log.warning('Telegram rejected photo for article %s; falling back to text', article.id)
    return await bot.send_message(chat_id, caption(article), parse_mode='HTML', reply_markup=keyboard,
                                  link_preview_options=LinkPreviewOptions(is_disabled=preview or not posters))


async def publish(bot: Bot, channel_id: str, article: Article, posters=True) -> int:
    return (await send_article(bot, channel_id, article, posters=posters)).message_id
