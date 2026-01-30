"""Tests for configuration module."""

import os
from decimal import Decimal

import pytest


def test_settings_defaults():
    """Test that settings have safe defaults."""
    # Clear any existing env vars that might interfere
    env_backup = {}
    for key in ["TRADING_ENABLED", "IBKR_PORT", "MAX_POSITION_PCT"]:
        if key in os.environ:
            env_backup[key] = os.environ.pop(key)

    try:
        # Import fresh settings
        from core.config import Settings

        settings = Settings()

        # Trading should be disabled by default
        assert settings.trading_enabled is False

        # Paper trading port by default
        assert settings.ibkr_port == 7497

        # Risk limits should have sensible defaults
        assert settings.max_position_pct == 0.20
        assert settings.max_daily_drawdown_pct == 0.05
        assert settings.max_open_orders == 10

    finally:
        # Restore env vars
        for key, value in env_backup.items():
            os.environ[key] = value


def test_universe_list():
    """Test universe string to list conversion."""
    from core.config import Settings

    settings = Settings(universe="AAPL,MSFT,GOOGL")

    assert settings.universe_list == ["AAPL", "MSFT", "GOOGL"]


def test_universe_list_with_spaces():
    """Test universe handles whitespace."""
    from core.config import Settings

    settings = Settings(universe="AAPL, MSFT , GOOGL")

    assert settings.universe_list == ["AAPL", "MSFT", "GOOGL"]


def test_is_paper_trading():
    """Test paper trading detection."""
    from core.config import Settings

    paper_settings = Settings(ibkr_port=7497)
    assert paper_settings.is_paper_trading() is True

    live_settings = Settings(ibkr_port=7496)
    assert live_settings.is_paper_trading() is False
