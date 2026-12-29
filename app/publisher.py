import html
from aiogram import Bot
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from .models import Article


CATEGORY = {
    'news': ('📰', 'ANIME NEWS'),
    'hindi_dub': ('🇮🇳', 'HINDI DUB UPDATE'),
    'english_dub': ('🎙', 'ENGLISH DUB UPDATE'),
    'trailer': ('🎬', 'NEW TRAILER'),
    'delay': ('⚠️', 'SCHEDULE UPDATE'),
    'unconfirmed': ('🔎', 'UNCONFIRMED REPORT'),
    'community': ('💬', 'COMMUNITY DISCUSSION'),
}


def caption(article: Article) -> str:
    emoji, label = CATEGORY.get(article.category, CATEGORY['news'])
    title = html.escape(article.title)
    summary = html.escape(article.summary[:300])
    source = html.escape(article.source)
    status = '⚠️ Community/unverified: verify with official sources.\\n\\n' if article.category in ('community', 'unconfirmed') else ''
    parts = [f'{emoji} <b>THE CID ANIME | {label}</b>', '', f'<b>{title}</b>', '']
    if summary:
        parts.extend([summary, ''])
    parts.extend([status + f'📡 Source: {source}', '🔗 Read the original report below', '\\n#TheCIDAnime #AnimeNews'])
    return '\\n'.join(parts)[:3900]


def article_keyboard(url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text='🔗 Read original source', url=url),
    ]])


async def publish(bot: Bot, channel_id: str, article: Article) -> int:
    message = await bot.send_message(channel_id, caption(article), parse_mode='HTML', reply_markup=article_keyboard(article.url), disable_web_page_preview=False)
    return message.message_id
