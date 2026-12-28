from functools import lru_cache
from pathlib import Path
import os
from typing import Literal
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


PROJECT_ROOT = Path(__file__).resolve().parents[2]

class AIModelConfig(BaseModel):
    provider: Literal["groq", "gemini"]
    name: str = Field(min_length=1)
    tier: int = Field(default=2, ge=1, le=3)
    cost: float = Field(default=1, ge=0)
    latency: float = Field(default=1, ge=0)
    structured: bool = True
    tasks: list[str] | None = None
    max_prompt_chars: int = Field(default=180000, gt=0)

class Settings(BaseSettings):
    database_url: str = "sqlite:///./consistency.db"
    groq_api_key: str = ""
    gemini_api_key: str = ""
    groq_model: str = "qwen/qwen3.8-27b"
    gemini_model: str = "gemini-3.1-flash-lite"
    ai_models: list[AIModelConfig] | None = None
    database_pool_size: int = Field(default=3, ge=1, le=30)
    database_max_overflow: int = Field(default=2, ge=0, le=30)
    migration_database_url: str | None = None
    document_storage_backend: Literal["database", "supabase"] = "database"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_storage_bucket: str = "consistency-documents"
    model_config = SettingsConfigDict(env_file=(PROJECT_ROOT / ".env", Path(__file__).resolve().parents[1] / ".env"), extra="ignore")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def database_url(*, migration=False) -> str:
    settings = get_settings()
    url = (settings.migration_database_url if migration else None) or settings.database_url
    if os.environ.get("RENDER") == "true" and url.startswith("sqlite"):
        raise RuntimeError("Render requires a persistent PostgreSQL DATABASE_URL.")
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+psycopg://", 1)
    return url
