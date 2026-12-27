from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]

class Settings(BaseSettings):
    database_url: str = "sqlite:///./consistency.db"
    groq_api_key: str = ""
    gemini_api_key: str = ""
    model_config = SettingsConfigDict(env_file=(PROJECT_ROOT / ".env", Path(__file__).resolve().parents[1] / ".env"), extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def database_url() -> str:
    url = get_settings().database_url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url
