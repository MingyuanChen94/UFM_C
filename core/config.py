"""Configuration management using Pydantic settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
    )

    # Environment
    env: Literal["dev", "prod"] = "dev"

    # Trading control - CRITICAL SAFETY SETTING
    trading_enabled: bool = Field(
        default=False,
        description="Must be explicitly set to true to allow order placement",
    )

    # IBKR Connection
    ibkr_host: str = "127.0.0.1"
    ibkr_port: int = 7497
    ibkr_client_id: int = 1

    # Account settings
    account_base_ccy: str = "GBP"

    # Database
    db_url: str = "sqlite:///./data/trading.db"

    # Redis
    redis_url: str = "redis://localhost:6379"

    # Trading universe (comma-separated symbols)
    universe: str = "SPY,AAPL,MSFT,GOOGL,AMZN,META,NVDA,TSLA,JPM,V"

    # Risk limits
    max_position_pct: float = Field(
        default=0.20,
        ge=0.0,
        le=1.0,
        description="Maximum position size as fraction of equity",
    )
    max_daily_drawdown_pct: float = Field(
        default=0.05,
        ge=0.0,
        le=1.0,
        description="Maximum daily drawdown before halting",
    )
    max_open_orders: int = Field(
        default=10,
        ge=1,
        description="Maximum concurrent open orders",
    )

    # Audit log
    audit_log_path: Path = Path("./data/audit.jsonl")

    @field_validator("universe", mode="before")
    @classmethod
    def validate_universe(cls, v: str) -> str:
        """Ensure universe is a non-empty comma-separated string."""
        if not v or not v.strip():
            raise ValueError("Universe cannot be empty")
        return v

    @property
    def universe_list(self) -> list[str]:
        """Return universe as a list of symbols."""
        return [s.strip().upper() for s in self.universe.split(",") if s.strip()]

    def is_paper_trading(self) -> bool:
        """Check if we're in paper trading mode (port 7497 = paper, 7496 = live)."""
        return self.ibkr_port == 7497


@lru_cache
def get_settings() -> Settings:
    """Get cached settings instance."""
    return Settings()
