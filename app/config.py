"""Runtime settings, read from environment variables (12-factor)."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="DESIGN_", extra="ignore")

    database_url: str | None = None           # None: in-memory store (tests, local demo)
    model_provider: str = "offline"           # "offline" or "bedrock"
    bedrock_model_id: str = "anthropic.claude-3-5-haiku-20241022-v1:0"
    aws_region: str = "us-east-1"
    max_agent_steps: int = 5                  # bound on the design assistant's loop
    high_volume_threshold: int = 100000       # monthly requests at which the cost risk applies


@lru_cache
def get_settings() -> Settings:
    return Settings()
