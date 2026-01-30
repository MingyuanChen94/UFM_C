"""Health check logic for IBKR connection."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import TYPE_CHECKING

from core.broker.ibkr.account import (
    AccountSummary,
    Position,
    get_account_summary,
    get_portfolio,
)
from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.client import IBKRClient

logger = get_logger(__name__)


@dataclass
class HealthStatus:
    """Overall health status of the trading system."""

    timestamp: datetime
    broker_connected: bool
    trading_enabled: bool
    is_paper_account: bool
    account_summary: AccountSummary | None
    positions: list[Position]
    errors: list[str]

    @property
    def healthy(self) -> bool:
        """Check if system is healthy enough to operate."""
        return self.broker_connected and len(self.errors) == 0


async def check_health(client: IBKRClient) -> HealthStatus:
    """Perform comprehensive health check."""
    errors: list[str] = []
    timestamp = datetime.utcnow()

    # Check broker connection
    broker_connected = client.connected
    if not broker_connected:
        errors.append("Broker not connected")

    # Check if trading is enabled
    trading_enabled = client.settings.trading_enabled
    is_paper = client.settings.is_paper_trading()

    # Safety check: warn if trading enabled on live account
    if trading_enabled and not is_paper:
        errors.append("WARNING: Trading enabled on LIVE account!")
        logger.warning("live_trading_enabled")

    # Fetch account data
    account_summary = None
    positions: list[Position] = []

    if broker_connected:
        account_summary = await get_account_summary(client)
        if account_summary is None:
            errors.append("Failed to fetch account summary")

        positions = await get_portfolio(client)

    return HealthStatus(
        timestamp=timestamp,
        broker_connected=broker_connected,
        trading_enabled=trading_enabled,
        is_paper_account=is_paper,
        account_summary=account_summary,
        positions=positions,
        errors=errors,
    )
