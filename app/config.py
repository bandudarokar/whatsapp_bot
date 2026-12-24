"""Application configuration loaded from environment variables and .env."""

from functools import lru_cache
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Centralized configuration for the multi-tenant Clinic WhatsApp Bot."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Clinic WhatsApp AI Agent"
    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = "sqlite:///./dental_bot.db"
    migration_database_url: str = ""
    auto_seed_demo: bool = True

    # Google Gemini
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Meta WhatsApp Cloud API
    whatsapp_api_version: str = "v21.0"
    whatsapp_verify_token: str = "smilecare_verify_token_123"
    whatsapp_app_secret: str = ""
    whatsapp_access_token: str = ""
    verify_webhook_signature: bool = True

    # Conversation & scheduling defaults
    max_history_messages: int = 24
    default_slot_duration_minutes: int = 30

    # Clinic Staff Dashboard session signing
    staff_session_secret: str = ""
    staff_session_ttl_hours: int = 24


@lru_cache
def get_settings() -> Settings:
    """Return cached Settings instance."""
    return Settings()
