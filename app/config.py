"""Application settings, read from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting the app needs. Each one must also be listed in .env.example."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Render fills this in on every deploy, so we can tell which version is live.
    render_git_commit: str = "local"


@lru_cache
def get_settings() -> Settings:
    """Read the settings once and reuse them."""
    return Settings()
