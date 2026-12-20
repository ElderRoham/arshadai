"""Application configuration loaded from environment variables."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# Project root: directory containing this file
PROJECT_ROOT = Path(__file__).resolve().parent


class Settings(BaseSettings):
    """Central settings for the Iran HP storefront and business tools."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = Field(
        default="Iran HP",
        alias="APP_NAME",
    )
    excel_file: str = Field(
        default="data/business_data.xlsx",
        alias="EXCEL_FILE",
    )

    # 9Router OpenAI-compatible API (shared by all agents)
    llm_base_url: str = Field(
        default="http://localhost:20128/v1",
        alias="LLM_BASE_URL",
    )
    llm_api_key: str = Field(default="your_api_key", alias="LLM_API_KEY")
    llm_model: str = Field(default="claude-sonnet-4-5", alias="LLM_MODEL")
    telegram_bot_token: SecretStr = Field(
        default=SecretStr(""),
        alias="TELEGRAM_BOT_TOKEN",
        repr=False,
    )
    telegram_chat_id: str = Field(
        default="",
        alias="TELEGRAM_CHAT_ID",
        repr=False,
    )
    management_password: SecretStr = Field(
        default=SecretStr(""),
        alias="MANAGEMENT_PASSWORD",
        repr=False,
    )
    management_username: str = Field(
        default="administrator",
        alias="MANAGEMENT_USERNAME",
    )

    log_dir: str = "logs"
    backup_dir: str = "backups"

    @property
    def excel_path(self) -> Path:
        path = Path(self.excel_file)
        if not path.is_absolute():
            path = PROJECT_ROOT / path
        return path

    @property
    def log_path(self) -> Path:
        return PROJECT_ROOT / self.log_dir

    @property
    def backup_path(self) -> Path:
        return PROJECT_ROOT / self.backup_dir


_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Return a cached Settings instance."""
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def reload_settings() -> Settings:
    """Force re-read of environment / .env (e.g. after UI saves connection)."""
    global _settings
    _settings = Settings()
    return _settings
