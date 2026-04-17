from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    jwt_secret_key: str = "development-secret-key"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60
    database_url: str | None = None

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="PIPELINE_",
        extra="ignore",
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
