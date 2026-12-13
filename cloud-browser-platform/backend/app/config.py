from functools import lru_cache
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Discord OAuth2 & Bot
    DISCORD_BOT_TOKEN: str = ""
    DISCORD_CLIENT_ID: str = ""
    DISCORD_CLIENT_SECRET: str = ""
    DISCORD_REDIRECT_URI: str = "http://localhost:8000/auth/discord/callback"
    DISCORD_ADMIN_IDS: str = ""

    # Security
    JWT_SECRET: str = "dev-insecure-jwt-secret-change-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_HOURS: int = 24 * 7
    INTERNAL_API_KEY: str = "dev-internal-bot-key-change-in-production"
    ACCESS_TOKEN_TTL_MINUTES: int = 720
    MAX_CONCURRENT_VIEWER_SESSIONS: int = 2

    # URLs
    FRONTEND_URL: str = "http://localhost:5173"
    PUBLIC_BACKEND_URL: str = "http://localhost:8000"

    # Storage & Database
    DATA_ROOT: str = "/data"
    DATABASE_URL: str = "sqlite+aiosqlite:////data/cloud_browser.db"

    # Capacity & Resource Policies
    MAX_ACTIVE_BROWSERS: int = 10
    DEFAULT_RAM_MB: int = 1536
    DEFAULT_CPU_CORES: float = 1.0
    DEFAULT_MAX_TABS: int = 20
    DEFAULT_STORAGE_MB: int = 2048
    MAX_CRASH_RESTARTS: int = 5
    LOG_RETENTION_DAYS: int = 14
    MAX_EXTENSION_ZIP_MB: int = 50
    SUPERVISOR_INTERVAL_SECONDS: int = 10

    @property
    def admin_id_list(self) -> List[str]:
        return [x.strip() for x in self.DISCORD_ADMIN_IDS.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
