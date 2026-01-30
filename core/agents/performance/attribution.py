"""Performance attribution and P&L tracking."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.account import AccountSummary, Position

logger = get_logger(__name__)


@dataclass
class DailyPerformance:
    """Daily performance metrics."""

    date: datetime
    starting_equity: Decimal
    ending_equity: Decimal
    pnl: Decimal
    pnl_pct: Decimal
    benchmark_pnl_pct: Decimal  # SPY return for comparison
    alpha: Decimal  # Return vs benchmark
    max_drawdown: Decimal
    trades_executed: int
    total_commission: Decimal


@dataclass
class AgentAttribution:
    """Performance attribution for a single agent."""

    agent_id: str
    pnl: Decimal
    pnl_pct: Decimal
    trades: int
    win_rate: Decimal
    avg_win: Decimal
    avg_loss: Decimal
    sharpe_estimate: Decimal | None = None


@dataclass
class PerformanceSnapshot:
    """Current performance snapshot."""

    timestamp: datetime
    equity: Decimal
    cash: Decimal
    positions_value: Decimal
    unrealized_pnl: Decimal
    realized_pnl: Decimal
    daily_pnl: Decimal
    daily_pnl_pct: Decimal
    total_commission: Decimal


class PerformanceTracker:
    """Tracks performance and attribution."""

    def __init__(self) -> None:
        self._daily_start_equity: Decimal | None = None
        self._daily_starting_timestamp: datetime | None = None
        self._total_realized_pnl = Decimal("0")
        self._total_commission = Decimal("0")
        self._high_water_mark = Decimal("0")
        self._agent_pnl: dict[str, Decimal] = {}
        self._agent_trades: dict[str, int] = {}

    def set_daily_start(self, equity: Decimal) -> None:
        """Set the starting equity for the day."""
        self._daily_start_equity = equity
        self._daily_starting_timestamp = datetime.utcnow()
        if equity > self._high_water_mark:
            self._high_water_mark = equity
        logger.info("daily_start_set", equity=str(equity))

    def record_fill(
        self,
        agent_id: str,
        pnl: Decimal,
        commission: Decimal,
    ) -> None:
        """Record a fill for attribution."""
        self._total_realized_pnl += pnl
        self._total_commission += commission

        if agent_id not in self._agent_pnl:
            self._agent_pnl[agent_id] = Decimal("0")
            self._agent_trades[agent_id] = 0

        self._agent_pnl[agent_id] += pnl - commission
        self._agent_trades[agent_id] += 1

        logger.debug(
            "fill_recorded",
            agent_id=agent_id,
            pnl=str(pnl),
            commission=str(commission),
        )

    def get_snapshot(
        self,
        account: AccountSummary,
        positions: list[Position],
    ) -> PerformanceSnapshot:
        """Get current performance snapshot."""
        timestamp = datetime.utcnow()

        equity = account.net_liquidation
        cash = account.total_cash
        positions_value = sum(p.market_value for p in positions)
        unrealized_pnl = sum(p.unrealized_pnl for p in positions)
        realized_pnl = sum(p.realized_pnl for p in positions)

        # Calculate daily P&L
        daily_pnl = Decimal("0")
        daily_pnl_pct = Decimal("0")

        if self._daily_start_equity is not None and self._daily_start_equity > 0:
            daily_pnl = equity - self._daily_start_equity
            daily_pnl_pct = daily_pnl / self._daily_start_equity

        return PerformanceSnapshot(
            timestamp=timestamp,
            equity=equity,
            cash=cash,
            positions_value=positions_value,
            unrealized_pnl=unrealized_pnl,
            realized_pnl=realized_pnl,
            daily_pnl=daily_pnl,
            daily_pnl_pct=daily_pnl_pct,
            total_commission=self._total_commission,
        )

    def get_agent_attribution(self) -> list[AgentAttribution]:
        """Get attribution for all agents."""
        attributions = []

        for agent_id, pnl in self._agent_pnl.items():
            trades = self._agent_trades.get(agent_id, 0)

            attributions.append(
                AgentAttribution(
                    agent_id=agent_id,
                    pnl=pnl,
                    pnl_pct=Decimal("0"),  # Would need starting equity per agent
                    trades=trades,
                    win_rate=Decimal("0"),  # Would need win/loss tracking
                    avg_win=Decimal("0"),
                    avg_loss=Decimal("0"),
                )
            )

        return attributions

    def calculate_max_drawdown(self, current_equity: Decimal) -> Decimal:
        """Calculate current drawdown from high water mark."""
        if self._high_water_mark == 0:
            return Decimal("0")

        if current_equity > self._high_water_mark:
            self._high_water_mark = current_equity
            return Decimal("0")

        return (self._high_water_mark - current_equity) / self._high_water_mark

    def reset_daily(self) -> None:
        """Reset daily tracking (call at start of each trading day)."""
        self._daily_start_equity = None
        self._daily_starting_timestamp = None
        logger.info("daily_tracking_reset")


@dataclass
class BenchmarkComparison:
    """Comparison against benchmark (SPY)."""

    period: str  # "daily", "weekly", "mtd", "ytd"
    portfolio_return: Decimal
    benchmark_return: Decimal
    alpha: Decimal
    tracking_error: Decimal | None = None
    information_ratio: Decimal | None = None


# Global performance tracker instance
_tracker: PerformanceTracker | None = None


def get_performance_tracker() -> PerformanceTracker:
    """Get or create the global performance tracker."""
    global _tracker
    if _tracker is None:
        _tracker = PerformanceTracker()
    return _tracker
