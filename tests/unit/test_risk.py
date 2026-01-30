"""Tests for risk constraints module."""

from decimal import Decimal

import pytest

from core.agents.risk.constraints import RiskLevel, RiskOffice


def test_risk_office_daily_drawdown():
    """Test daily drawdown calculation."""
    risk_office = RiskOffice()

    # Set starting value
    risk_office.set_daily_start(Decimal("10000"))

    # Check no drawdown at start
    result = risk_office._check_daily_drawdown(Decimal("10000"))
    assert result.passed is True
    assert result.level == RiskLevel.NORMAL

    # Check warning level (80% of limit)
    # With 5% limit, warning at 4%
    result = risk_office._check_daily_drawdown(Decimal("9600"))
    assert result.passed is True
    assert result.level == RiskLevel.WARNING

    # Check kill switch level (at or above limit)
    result = risk_office._check_daily_drawdown(Decimal("9400"))
    assert result.passed is False
    assert result.level == RiskLevel.KILL_SWITCH


def test_risk_office_kill_switch():
    """Test kill switch functionality."""
    risk_office = RiskOffice()

    assert risk_office._kill_switch_active is False

    risk_office.trigger_kill_switch("test reason")
    assert risk_office._kill_switch_active is True

    risk_office.reset_kill_switch()
    assert risk_office._kill_switch_active is False


def test_position_concentration():
    """Test position concentration check."""
    from core.broker.ibkr.account import Position

    risk_office = RiskOffice()

    # Position within limit (20% of 10000 = 2000)
    position = Position(
        symbol="AAPL",
        sec_type="STK",
        exchange="SMART",
        currency="USD",
        quantity=Decimal("10"),
        avg_cost=Decimal("150"),
        market_value=Decimal("1500"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
    )

    result = risk_office._check_position_concentration(position, Decimal("10000"))
    assert result.passed is True

    # Position exceeding limit
    large_position = Position(
        symbol="AAPL",
        sec_type="STK",
        exchange="SMART",
        currency="USD",
        quantity=Decimal("20"),
        avg_cost=Decimal("150"),
        market_value=Decimal("3000"),
        unrealized_pnl=Decimal("0"),
        realized_pnl=Decimal("0"),
    )

    result = risk_office._check_position_concentration(large_position, Decimal("10000"))
    assert result.passed is False
    assert result.level == RiskLevel.CRITICAL
