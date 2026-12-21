from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    test_database_url: str | None = None
    openai_api_key: str
    google_client_id: str
    google_client_secret: str
    # OAuth state를 담는 서명 쿠키용 비밀값
    session_secret: str
    # 브라우저가 보는 web 도메인. OAuth redirect_uri를 여기 기준으로 만든다.
    public_origin: str
    cron_secret: str | None = None
    admin_email: str | None = None
    auth_resend_key: str | None = None
    auth_email_from: str | None = None
    # 비어 있거나 0 이하면 무제한(현행 동작)
    summary_daily_limit: int | None = None


@lru_cache
def get_settings() -> Settings:
    return Settings()
