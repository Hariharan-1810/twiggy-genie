"""Application settings, read from environment variables (or a local .env file)."""

from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Every setting the app needs. Each one must also be listed in .env.example."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Required. SecretStr keeps the password out of logs and error messages.
    database_url: SecretStr

    # How fast orders move. 1 is real time. 10 delivers a 40 minute order in 4, for a demo.
    order_speed: float = Field(default=1, gt=0, le=1000)

    # The AI model behind Genie. Without a key, everything works except the chat.
    gemini_api_key: SecretStr = SecretStr("")
    genie_model: str = "gemini-3.5-flash-lite"
    # Takes over when the main model has used up its day. Leave it empty for no backup.
    genie_backup_model: str = "gemini-3.1-flash-lite"
    # Requests to both models together in 24 hours. The free plan allows 500 for each of them,
    # and one order takes about 8.
    genie_calls_per_day: int = Field(default=900, ge=0)
    genie_calls_per_user_per_day: int = Field(default=100, ge=0)

    # Render fills this in on every deploy, so we can tell which version is live.
    render_git_commit: str = "local"

    # Also filled in by Render: our web address, which /mcp must accept.
    render_external_hostname: str = ""


@lru_cache
def get_settings() -> Settings:
    """Read the settings once and reuse them."""
    return Settings()
