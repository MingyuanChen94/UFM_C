"""Order compilation - converts trade ideas to order requests."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from uuid import uuid4

from core.broker.ibkr.orders import OrderRequest
from core.db.models import OrderSide, OrderType
from core.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class TradeIdea:
    """A trade idea from a strategy agent."""

    symbol: str
    side: OrderSide
    target_quantity: Decimal
    order_type: OrderType = OrderType.MARKET
    limit_price: Decimal | None = None
    stop_price: Decimal | None = None
    agent_id: str = ""
    strategy_id: str = ""
    reasoning: str = ""
    confidence: Decimal = Decimal("0.5")


def compute_intent_hash(idea: TradeIdea) -> str:
    """Compute a unique hash for an order intent.

    This is used for idempotency - same intent = same hash.
    """
    intent_data = {
        "symbol": idea.symbol,
        "side": idea.side.value,
        "quantity": str(idea.target_quantity),
        "order_type": idea.order_type.value,
        "limit_price": str(idea.limit_price) if idea.limit_price else None,
        "stop_price": str(idea.stop_price) if idea.stop_price else None,
        "agent_id": idea.agent_id,
        "strategy_id": idea.strategy_id,
    }
    json_str = json.dumps(intent_data, sort_keys=True)
    return hashlib.sha256(json_str.encode()).hexdigest()[:16]


def compile_order(idea: TradeIdea) -> OrderRequest:
    """Compile a trade idea into an order request."""
    decision_id = str(uuid4())
    intent_hash = compute_intent_hash(idea)

    order = OrderRequest(
        decision_id=decision_id,
        order_intent_hash=intent_hash,
        symbol=idea.symbol,
        side=idea.side,
        order_type=idea.order_type,
        quantity=idea.target_quantity,
        limit_price=idea.limit_price,
        stop_price=idea.stop_price,
    )

    logger.info(
        "order_compiled",
        decision_id=decision_id,
        intent_hash=intent_hash,
        symbol=idea.symbol,
        side=idea.side.value,
        quantity=str(idea.target_quantity),
    )

    return order


def compile_orders(ideas: list[TradeIdea]) -> list[OrderRequest]:
    """Compile multiple trade ideas into order requests."""
    return [compile_order(idea) for idea in ideas]
