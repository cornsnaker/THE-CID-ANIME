from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    bot_token: str
    channel_id: str
    admin_ids: str = ''
    database_url: str = 'postgresql+asyncpg://anime:anime@db:5432/anime'
    poll_seconds: int = 300
    post_delay_seconds: float = 2.0
    auto_publish: bool = False
    initial_skip_existing: bool = True
    max_entries_per_feed: int = 20
    news_feeds: str = (
        'Crunchyroll|https://cr-news-api-service.prd.crunchyrollsvc.com/v1/en-US/rss;'
        'Anime News Network|https://www.animenewsnetwork.com/news/rss.xml?ann-edition=us;'
        'MyAnimeList|https://myanimelist.net/rss/news.xml;'
        'r/anime|https://www.reddit.com/r/anime/new/.rss;'
        'r/AnimeDubs|https://www.reddit.com/r/Animedubs/new/.rss'
    )

    @property
    def admins(self) -> set[int]:
        return {int(value.strip()) for value in self.admin_ids.split(',') if value.strip().isdigit()}

    @property
    def feeds(self) -> list[tuple[str, str]]:
        feeds = []
        for entry in self.news_feeds.split(';'):
            if '|' not in entry:
                continue
            name, url = entry.split('|', 1)
            if name.strip() and url.strip().startswith('https://'):
                feeds.append((name.strip(), url.strip()))
        return feeds


@lru_cache
def get_settings() -> Settings:
    return Settings()
