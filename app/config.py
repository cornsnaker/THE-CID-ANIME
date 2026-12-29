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
    enable_posters: bool = True
    enable_anilist: bool = True
    anilist_poll_seconds: int = 600
    episode_lead_minutes: int = 15
    episode_lookback_minutes: int = 60
    japanese_feeds: str = 'Comic Natalie|https://natalie.mu/comic/feed/news'
    translation_url: str = ''
    translation_api_key: str = ''
    x_bearer_token: str = ''
    x_accounts: str = 'SugoiLITE,AIR_News01,animetv_jp'
    x_poll_seconds: int = 900
    news_feeds: str = (
        'Crunchyroll|https://cr-news-api-service.prd.crunchyrollsvc.com/v1/en-US/rss;'
        'Anime News Network|https://www.animenewsnetwork.com/news/rss.xml?ann-edition=us;'
        'MyAnimeList|https://myanimelist.net/rss/news.xml'
    )

    @property
    def admins(self) -> set[int]:
        return {int(value.strip()) for value in self.admin_ids.split(',') if value.strip().isdigit()}

    @property
    def feeds(self) -> list[tuple[str, str]]:
        return self.parse_feeds(self.news_feeds)

    @staticmethod
    def parse_feeds(value: str) -> list[tuple[str, str]]:
        feeds = []
        for entry in value.split(';'):
            if '|' not in entry:
                continue
            name, url = entry.split('|', 1)
            if name.strip() and url.strip().startswith('https://'):
                feeds.append((name.strip(), url.strip()))
        return feeds


@lru_cache
def get_settings() -> Settings:
    return Settings()
