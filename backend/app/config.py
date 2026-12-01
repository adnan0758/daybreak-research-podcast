from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), extra="ignore")
    demo_mode: bool = True
    database_path: str = "./data/podcast.db"
    audio_dir: str = "./data/audio"
    frontend_url: str = "http://localhost:3000"
    allowed_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    secure_cookies: bool = False
    session_days: int = Field(default=14, ge=1, le=90)
    tavily_api_key: str = ""
    openai_api_key: str = ""
    openai_base_url: str = "https://api.openai.com/v1"
    openai_model: str = "gpt-4o-mini"
    gnani_api_key: str = ""
    gnani_tts_url: str = "https://api.vachana.ai/api/v1/tts/inference"
    gnani_model: str = "timbre-v2.5"
    gnani_language: str = "en-IN"
    gnani_sample_rate: int = 24000
    resend_api_key: str = ""
    email_from: str = ""
    worker_poll_seconds: float = Field(default=5, ge=0.1)
    job_lease_seconds: int = Field(default=900, ge=30)
    max_job_attempts: int = Field(default=3, ge=1, le=10)

    def prepare_directories(self) -> None:
        Path(self.database_path).expanduser().parent.mkdir(parents=True, exist_ok=True)
        Path(self.audio_dir).expanduser().mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
