"""Base agent interface and schemas."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from core.db.models import OrderSide


class SignalType(str, Enum):
    """Signal types."""

    BUY = "BUY"
    SELL = "SELL"
    HOLD = "HOLD"


@dataclass
class Signal:
    """A trading signal from an agent."""

    symbol: str
    signal_type: SignalType
    confidence: Decimal  # 0.0 to 1.0
    target_weight: Decimal | None = None  # Target portfolio weight
    reasoning: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    timestamp: datetime = field(default_factory=datetime.utcnow)

    @property
    def side(self) -> OrderSide | None:
        """Convert signal type to order side."""
        if self.signal_type == SignalType.BUY:
            return OrderSide.BUY
        elif self.signal_type == SignalType.SELL:
            return OrderSide.SELL
        return None


@dataclass
class Idea:
    """A trade idea produced by an agent."""

    symbol: str
    side: OrderSide
    target_quantity: Decimal
    confidence: Decimal
    thesis: str
    supporting_data: dict[str, Any] = field(default_factory=dict)
    invalidation_triggers: list[str] = field(default_factory=list)
    timestamp: datetime = field(default_factory=datetime.utcnow)


@dataclass
class AgentContext:
    """Context provided to agents for decision making."""

    timestamp: datetime
    portfolio_value: Decimal
    cash_available: Decimal
    positions: dict[str, Decimal]  # symbol -> quantity
    market_data: dict[str, Any]
    signals_from_others: list[Signal] = field(default_factory=list)


@dataclass
class AgentOutput:
    """Output from an agent's run."""

    agent_id: str
    timestamp: datetime
    signals: list[Signal]
    ideas: list[Idea]
    reasoning: str
    latency_ms: int


class Agent(ABC):
    """Base class for all trading agents."""

    def __init__(self, agent_id: str, agent_type: str) -> None:
        self.agent_id = agent_id
        self.agent_type = agent_type

    @abstractmethod
    async def run(self, context: AgentContext) -> AgentOutput:
        """Execute the agent's logic and produce output."""
        pass

    @abstractmethod
    def get_config(self) -> dict[str, Any]:
        """Get agent configuration for logging/audit."""
        pass


class StrategyPod(Agent):
    """Base class for strategy pods."""

    def __init__(
        self,
        agent_id: str,
        strategy_name: str,
        universe: list[str] | None = None,
    ) -> None:
        super().__init__(agent_id, "strategy_pod")
        self.strategy_name = strategy_name
        self.universe = universe or []

    def get_config(self) -> dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "agent_type": self.agent_type,
            "strategy_name": self.strategy_name,
            "universe": self.universe,
        }
