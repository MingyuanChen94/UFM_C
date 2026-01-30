"""Account data retrieval from IBKR."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.client import IBKRClient

logger = get_logger(__name__)


@dataclass
class AccountSummary:
    """Summary of account values."""

    account_id: str
    net_liquidation: Decimal
    total_cash: Decimal
    buying_power: Decimal
    currency: str
    cushion: Decimal  # Excess liquidity as % of net liquidation


@dataclass
class Position:
    """A single position in the account."""

    symbol: str
    sec_type: str  # STK, OPT, etc.
    exchange: str
    currency: str
    quantity: Decimal
    avg_cost: Decimal
    market_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal


async def get_account_summary(client: IBKRClient) -> AccountSummary | None:
    """Fetch account summary from IBKR."""
    import asyncio

    if not client.connected:
        logger.error("cannot_fetch_account_not_connected")
        return None

    try:
        # Get managed accounts
        accounts = client.ib.managedAccounts()
        if not accounts:
            logger.warning("no_managed_accounts")
            return None

        account_id = accounts[0]

        # Request account values with timeout
        account_values = client.ib.accountValues(account_id)

        if not account_values:
            # Subscribe and wait briefly for data
            client.ib.reqAccountUpdates(True, account_id)
            await asyncio.sleep(2)  # Wait for data to arrive
            account_values = client.ib.accountValues(account_id)
            client.ib.reqAccountUpdates(False, account_id)

        if not account_values:
            logger.warning("no_account_data_available")
            return None

        # Parse account values into summary
        values: dict[str, str] = {}

        for av in account_values:
            key = f"{av.tag}_{av.currency}" if av.currency else av.tag
            values[key] = av.value

        return AccountSummary(
            account_id=account_id,
            net_liquidation=Decimal(values.get("NetLiquidation_USD", values.get("NetLiquidation", "0"))),
            total_cash=Decimal(values.get("TotalCashValue_USD", values.get("TotalCashValue", "0"))),
            buying_power=Decimal(values.get("BuyingPower_USD", values.get("BuyingPower", "0"))),
            currency="USD",
            cushion=Decimal(values.get("Cushion", "0")),
        )

    except Exception as e:
        logger.error("account_summary_error", error=str(e))
        return None


async def get_positions(client: IBKRClient) -> list[Position]:
    """Fetch all positions from IBKR."""
    if not client.connected:
        logger.error("cannot_fetch_positions_not_connected")
        return []

    try:
        positions = client.ib.positions()

        return [
            Position(
                symbol=pos.contract.symbol,
                sec_type=pos.contract.secType,
                exchange=pos.contract.exchange or "SMART",
                currency=pos.contract.currency,
                quantity=Decimal(str(pos.position)),
                avg_cost=Decimal(str(pos.avgCost)),
                market_value=Decimal(str(pos.position * pos.avgCost)),
                unrealized_pnl=Decimal("0"),  # Requires portfolio data
                realized_pnl=Decimal("0"),
            )
            for pos in positions
        ]

    except Exception as e:
        logger.error("positions_error", error=str(e))
        return []


async def get_portfolio(client: IBKRClient) -> list[Position]:
    """Fetch portfolio with P&L from IBKR."""
    if not client.connected:
        logger.error("cannot_fetch_portfolio_not_connected")
        return []

    try:
        portfolio_items = client.ib.portfolio()

        return [
            Position(
                symbol=item.contract.symbol,
                sec_type=item.contract.secType,
                exchange=item.contract.exchange or "SMART",
                currency=item.contract.currency,
                quantity=Decimal(str(item.position)),
                avg_cost=Decimal(str(item.averageCost)),
                market_value=Decimal(str(item.marketValue)),
                unrealized_pnl=Decimal(str(item.unrealizedPNL)),
                realized_pnl=Decimal(str(item.realizedPNL)),
            )
            for item in portfolio_items
        ]

    except Exception as e:
        logger.error("portfolio_error", error=str(e))
        return []
