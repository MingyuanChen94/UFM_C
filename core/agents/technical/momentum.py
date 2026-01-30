"""Simple momentum strategy for baseline trading."""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from core.agents.base import (
    Agent,
    AgentContext,
    AgentOutput,
    Idea,
    Signal,
    SignalType,
    StrategyPod,
)
from core.db.models import OrderSide
from core.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class PriceData:
    """Price data for momentum calculation."""

    symbol: str
    prices: list[Decimal]  # Most recent last
    timestamps: list[datetime]

    @property
    def current_price(self) -> Decimal | None:
        """Get current (latest) price."""
        return self.prices[-1] if self.prices else None

    def momentum(self, periods: int) -> Decimal | None:
        """Calculate momentum over N periods."""
        if len(self.prices) < periods + 1:
            return None
        return (self.prices[-1] - self.prices[-periods - 1]) / self.prices[-periods - 1]

    def sma(self, periods: int) -> Decimal | None:
        """Calculate simple moving average."""
        if len(self.prices) < periods:
            return None
        return sum(self.prices[-periods:]) / Decimal(periods)


class SimpleMomentumStrategy(StrategyPod):
    """A simple momentum-based strategy.

    Logic:
    - If price is above 20-day SMA and 5-day momentum > 0: BUY signal
    - If price is below 20-day SMA and 5-day momentum < 0: SELL signal
    - Otherwise: HOLD
    """

    def __init__(
        self,
        agent_id: str = "momentum_pod",
        universe: list[str] | None = None,
        sma_period: int = 20,
        momentum_period: int = 5,
        confidence_threshold: Decimal = Decimal("0.6"),
    ) -> None:
        super().__init__(agent_id, "simple_momentum", universe)
        self.sma_period = sma_period
        self.momentum_period = momentum_period
        self.confidence_threshold = confidence_threshold

    def get_config(self) -> dict[str, Any]:
        config = super().get_config()
        config.update({
            "sma_period": self.sma_period,
            "momentum_period": self.momentum_period,
            "confidence_threshold": str(self.confidence_threshold),
        })
        return config

    async def run(self, context: AgentContext) -> AgentOutput:
        """Execute momentum strategy."""
        start_time = time.time()
        signals: list[Signal] = []
        ideas: list[Idea] = []
        reasoning_parts: list[str] = []

        for symbol in self.universe:
            price_data = self._extract_price_data(symbol, context.market_data)

            if price_data is None:
                reasoning_parts.append(f"{symbol}: insufficient data")
                continue

            signal = self._generate_signal(symbol, price_data, context)

            if signal is not None:
                signals.append(signal)

                # Generate idea if signal is actionable
                if signal.signal_type != SignalType.HOLD:
                    idea = self._generate_idea(signal, price_data, context)
                    if idea is not None:
                        ideas.append(idea)

                reasoning_parts.append(
                    f"{symbol}: {signal.signal_type.value} "
                    f"(confidence={signal.confidence:.2f})"
                )

        latency_ms = int((time.time() - start_time) * 1000)

        return AgentOutput(
            agent_id=self.agent_id,
            timestamp=context.timestamp,
            signals=signals,
            ideas=ideas,
            reasoning="; ".join(reasoning_parts),
            latency_ms=latency_ms,
        )

    def _extract_price_data(
        self, symbol: str, market_data: dict[str, Any]
    ) -> PriceData | None:
        """Extract price data for a symbol from market data."""
        symbol_data = market_data.get(symbol)

        if symbol_data is None:
            return None

        # Expect market_data[symbol] to have 'prices' and 'timestamps'
        prices = symbol_data.get("prices", [])
        timestamps = symbol_data.get("timestamps", [])

        if len(prices) < self.sma_period:
            return None

        return PriceData(
            symbol=symbol,
            prices=[Decimal(str(p)) for p in prices],
            timestamps=timestamps,
        )

    def _generate_signal(
        self,
        symbol: str,
        price_data: PriceData,
        context: AgentContext,
    ) -> Signal | None:
        """Generate signal for a symbol."""
        current_price = price_data.current_price
        sma = price_data.sma(self.sma_period)
        momentum = price_data.momentum(self.momentum_period)

        if current_price is None or sma is None or momentum is None:
            return None

        # Determine signal
        above_sma = current_price > sma
        positive_momentum = momentum > 0

        if above_sma and positive_momentum:
            signal_type = SignalType.BUY
            # Confidence based on how far above SMA and momentum strength
            distance_from_sma = (current_price - sma) / sma
            confidence = min(
                Decimal("0.9"),
                Decimal("0.5") + distance_from_sma * 2 + abs(momentum) * 2,
            )
        elif not above_sma and not positive_momentum:
            signal_type = SignalType.SELL
            distance_from_sma = (sma - current_price) / sma
            confidence = min(
                Decimal("0.9"),
                Decimal("0.5") + distance_from_sma * 2 + abs(momentum) * 2,
            )
        else:
            signal_type = SignalType.HOLD
            confidence = Decimal("0.5")

        return Signal(
            symbol=symbol,
            signal_type=signal_type,
            confidence=confidence,
            reasoning=f"Price {'above' if above_sma else 'below'} SMA({self.sma_period}), "
            f"momentum({self.momentum_period})={momentum:.2%}",
            data={
                "current_price": str(current_price),
                "sma": str(sma),
                "momentum": str(momentum),
                "above_sma": above_sma,
            },
        )

    def _generate_idea(
        self,
        signal: Signal,
        price_data: PriceData,
        context: AgentContext,
    ) -> Idea | None:
        """Generate a trade idea from a signal."""
        if signal.confidence < self.confidence_threshold:
            return None

        if signal.side is None:
            return None

        # Calculate target quantity based on equal-weighted allocation
        # and confidence level
        target_allocation = Decimal("0.05")  # 5% base allocation
        adjusted_allocation = target_allocation * signal.confidence

        target_value = context.portfolio_value * adjusted_allocation
        current_price = price_data.current_price

        if current_price is None or current_price == 0:
            return None

        target_quantity = (target_value / current_price).quantize(Decimal("1"))

        if target_quantity <= 0:
            return None

        return Idea(
            symbol=signal.symbol,
            side=signal.side,
            target_quantity=target_quantity,
            confidence=signal.confidence,
            thesis=f"Momentum signal: {signal.reasoning}",
            supporting_data=signal.data,
            invalidation_triggers=[
                f"Price crosses {'below' if signal.side == OrderSide.BUY else 'above'} "
                f"SMA({self.sma_period})",
                f"Momentum reverses direction",
            ],
        )
