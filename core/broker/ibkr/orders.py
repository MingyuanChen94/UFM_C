"""Order placement and tracking for IBKR."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from ib_insync import LimitOrder, MarketOrder, Order as IBOrder, Stock, Trade

from core.db.models import OrderSide, OrderStatus, OrderType
from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.client import IBKRClient

logger = get_logger(__name__)


@dataclass
class OrderRequest:
    """An order request to be submitted."""

    decision_id: str
    order_intent_hash: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: Decimal
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None


@dataclass
class OrderResult:
    """Result of an order submission."""

    success: bool
    order_id: str | None = None
    broker_order_id: str | None = None
    status: OrderStatus = OrderStatus.PENDING
    error: str | None = None
    trade: Trade | None = None


class OrderManager:
    """Manages order placement and tracking."""

    def __init__(self, client: IBKRClient) -> None:
        self._client = client
        self._pending_orders: dict[str, Trade] = {}  # decision_id -> Trade
        self._intent_hashes: set[str] = set()  # For idempotency

    def _create_contract(self, symbol: str) -> Stock:
        """Create a stock contract."""
        return Stock(symbol, "SMART", "USD")

    def _create_ib_order(self, request: OrderRequest) -> IBOrder:
        """Create an IB order from request."""
        action = "BUY" if request.side == OrderSide.BUY else "SELL"
        quantity = float(request.quantity)

        if request.order_type == OrderType.MARKET:
            return MarketOrder(action, quantity)
        elif request.order_type == OrderType.LIMIT:
            if request.limit_price is None:
                raise ValueError("Limit price required for limit order")
            return LimitOrder(action, quantity, float(request.limit_price))
        else:
            raise ValueError(f"Unsupported order type: {request.order_type}")

    async def submit_order(self, request: OrderRequest) -> OrderResult:
        """Submit an order to IBKR."""
        # Check trading is enabled
        if not self._client.settings.trading_enabled:
            logger.warning(
                "order_blocked_trading_disabled",
                decision_id=request.decision_id,
                symbol=request.symbol,
            )
            return OrderResult(
                success=False,
                error="Trading is disabled (TRADING_ENABLED=false)",
                status=OrderStatus.REJECTED,
            )

        # Check connection
        if not self._client.connected:
            logger.error("order_blocked_not_connected", decision_id=request.decision_id)
            return OrderResult(
                success=False,
                error="Broker not connected",
                status=OrderStatus.ERROR,
            )

        # Idempotency check
        if request.order_intent_hash in self._intent_hashes:
            logger.warning(
                "duplicate_order_blocked",
                decision_id=request.decision_id,
                intent_hash=request.order_intent_hash,
            )
            return OrderResult(
                success=False,
                error="Duplicate order (same intent hash already submitted)",
                status=OrderStatus.REJECTED,
            )

        try:
            # Create contract and order
            contract = self._create_contract(request.symbol)
            ib_order = self._create_ib_order(request)

            # Qualify contract
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self._client.ib.qualifyContracts(contract),
            )

            # Place order
            trade = self._client.ib.placeOrder(contract, ib_order)

            # Track for idempotency
            self._intent_hashes.add(request.order_intent_hash)
            self._pending_orders[request.decision_id] = trade

            logger.info(
                "order_submitted",
                decision_id=request.decision_id,
                symbol=request.symbol,
                side=request.side.value,
                quantity=str(request.quantity),
                order_id=trade.order.orderId,
            )

            return OrderResult(
                success=True,
                order_id=request.decision_id,
                broker_order_id=str(trade.order.orderId),
                status=OrderStatus.SUBMITTED,
                trade=trade,
            )

        except Exception as e:
            logger.error(
                "order_submission_failed",
                decision_id=request.decision_id,
                error=str(e),
            )
            return OrderResult(
                success=False,
                error=str(e),
                status=OrderStatus.ERROR,
            )

    async def cancel_order(self, decision_id: str) -> bool:
        """Cancel a pending order."""
        trade = self._pending_orders.get(decision_id)
        if trade is None:
            logger.warning("cancel_order_not_found", decision_id=decision_id)
            return False

        try:
            self._client.ib.cancelOrder(trade.order)
            logger.info("order_cancelled", decision_id=decision_id)
            return True
        except Exception as e:
            logger.error("order_cancel_failed", decision_id=decision_id, error=str(e))
            return False

    def get_trade(self, decision_id: str) -> Trade | None:
        """Get trade for a decision ID."""
        return self._pending_orders.get(decision_id)

    def get_open_orders(self) -> list[Trade]:
        """Get all open orders."""
        return self._client.ib.openTrades()

    def clear_intent_hash(self, intent_hash: str) -> None:
        """Clear an intent hash (e.g., after order is filled/cancelled)."""
        self._intent_hashes.discard(intent_hash)


@dataclass
class FillInfo:
    """Information about an execution fill."""

    exec_id: str
    timestamp: datetime
    symbol: str
    side: str
    quantity: Decimal
    price: Decimal
    commission: Decimal
    commission_currency: str


async def get_recent_executions(client: IBKRClient, days: int = 1) -> list[FillInfo]:
    """Get recent executions from IBKR."""
    if not client.connected:
        return []

    try:
        fills = client.ib.fills()

        return [
            FillInfo(
                exec_id=fill.execution.execId,
                timestamp=fill.time,
                symbol=fill.contract.symbol,
                side=fill.execution.side,
                quantity=Decimal(str(fill.execution.shares)),
                price=Decimal(str(fill.execution.price)),
                commission=Decimal(str(fill.commissionReport.commission))
                if fill.commissionReport
                else Decimal("0"),
                commission_currency=fill.commissionReport.currency
                if fill.commissionReport
                else "USD",
            )
            for fill in fills
        ]
    except Exception as e:
        logger.error("get_executions_failed", error=str(e))
        return []
