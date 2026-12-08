"""Application configuration."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Config(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openai_api_key: str
    openai_model: str = "gpt-4"
    search_api_key: str = ""
    search_provider: Literal["serpapi", "bing", "google", "none"] = "serpapi"

    whisper_model: str = "base"
    warm_up_model: bool = True  # load Whisper at startup instead of on the first request
    max_video_duration_seconds: int = 7200
    storage_path: str = "./data"

    rate_limit_per_hour: int = 10
    rate_limit_cleanup_per_hour: int = 5

    cleanup_on_success: bool = True
    cleanup_on_error: bool = False
    max_file_age_hours: int = 24
    cleanup_interval_seconds: int = 3600


@lru_cache
def get_config() -> Config:
    return Config()
