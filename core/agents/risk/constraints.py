"""Risk constraints and kill switches."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import TYPE_CHECKING

from core.config import get_settings
from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.account import AccountSummary, Position

logger = get_logger(__name__)


class RiskLevel(str, Enum):
    """Risk alert levels."""

    NORMAL = "NORMAL"
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"
    KILL_SWITCH = "KILL_SWITCH"


@dataclass
class RiskCheckResult:
    """Result of a risk check."""

    check_name: str
    passed: bool
    level: RiskLevel
    message: str
    current_value: Decimal | None = None
    limit_value: Decimal | None = None


@dataclass
class RiskAssessment:
    """Overall risk assessment."""

    timestamp: datetime
    checks: list[RiskCheckResult]
    overall_level: RiskLevel
    can_trade: bool
    kill_switch_triggered: bool

    @property
    def all_passed(self) -> bool:
        """Check if all checks passed."""
        return all(c.passed for c in self.checks)


class RiskOffice:
    """Independent risk monitoring and constraint enforcement."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._kill_switch_active = False
        self._daily_starting_value: Decimal | None = None
        self._daily_low_value: Decimal | None = None

    def set_daily_start(self, value: Decimal) -> None:
        """Set the starting value for daily drawdown calculation."""
        self._daily_starting_value = value
        self._daily_low_value = value
        logger.info("daily_starting_value_set", value=str(value))

    def trigger_kill_switch(self, reason: str) -> None:
        """Trigger the kill switch."""
        self._kill_switch_active = True
        logger.critical("kill_switch_triggered", reason=reason)

    def reset_kill_switch(self) -> None:
        """Reset the kill switch (manual action)."""
        self._kill_switch_active = False
        logger.warning("kill_switch_reset")

    def assess_risk(
        self,
        account: AccountSummary | None,
        positions: list[Position],
        broker_connected: bool,
        market_data_fresh: bool,
    ) -> RiskAssessment:
        """Perform comprehensive risk assessment."""
        timestamp = datetime.utcnow()
        checks: list[RiskCheckResult] = []

        # Check 1: Broker connection
        checks.append(
            RiskCheckResult(
                check_name="broker_connection",
                passed=broker_connected,
                level=RiskLevel.KILL_SWITCH if not broker_connected else RiskLevel.NORMAL,
                message="Broker connected" if broker_connected else "Broker disconnected",
            )
        )

        # Check 2: Market data freshness
        checks.append(
            RiskCheckResult(
                check_name="market_data_fresh",
                passed=market_data_fresh,
                level=RiskLevel.WARNING if not market_data_fresh else RiskLevel.NORMAL,
                message="Market data fresh" if market_data_fresh else "Market data stale",
            )
        )

        # Check 3: Daily drawdown
        if account is not None:
            drawdown_check = self._check_daily_drawdown(account.net_liquidation)
            checks.append(drawdown_check)

            # Check 4: Position concentration
            for pos in positions:
                concentration_check = self._check_position_concentration(
                    pos, account.net_liquidation
                )
                if not concentration_check.passed:
                    checks.append(concentration_check)

        # Determine overall level
        levels = [c.level for c in checks]
        if RiskLevel.KILL_SWITCH in levels:
            overall_level = RiskLevel.KILL_SWITCH
        elif RiskLevel.CRITICAL in levels:
            overall_level = RiskLevel.CRITICAL
        elif RiskLevel.WARNING in levels:
            overall_level = RiskLevel.WARNING
        else:
            overall_level = RiskLevel.NORMAL

        # Check kill switch
        kill_switch_triggered = (
            self._kill_switch_active or overall_level == RiskLevel.KILL_SWITCH
        )

        if kill_switch_triggered and not self._kill_switch_active:
            self.trigger_kill_switch(
                f"Risk level: {overall_level.value}"
            )

        can_trade = (
            overall_level in [RiskLevel.NORMAL, RiskLevel.WARNING]
            and not kill_switch_triggered
        )

        assessment = RiskAssessment(
            timestamp=timestamp,
            checks=checks,
            overall_level=overall_level,
            can_trade=can_trade,
            kill_switch_triggered=kill_switch_triggered,
        )

        if not can_trade:
            logger.warning(
                "trading_halted",
                overall_level=overall_level.value,
                kill_switch=kill_switch_triggered,
                failed_checks=[c.check_name for c in checks if not c.passed],
            )

        return assessment

    def _check_daily_drawdown(self, current_value: Decimal) -> RiskCheckResult:
        """Check daily drawdown against limit."""
        if self._daily_starting_value is None:
            self.set_daily_start(current_value)
            return RiskCheckResult(
                check_name="daily_drawdown",
                passed=True,
                level=RiskLevel.NORMAL,
                message="Daily start value initialized",
            )

        # Handle zero starting value (unfunded account)
        if self._daily_starting_value == 0:
            return RiskCheckResult(
                check_name="daily_drawdown",
                passed=True,
                level=RiskLevel.WARNING,
                message="Cannot calculate drawdown - account has zero equity",
            )

        # Update low watermark
        if self._daily_low_value is None or current_value < self._daily_low_value:
            self._daily_low_value = current_value

        # Calculate drawdown from day start
        drawdown = (self._daily_starting_value - current_value) / self._daily_starting_value
        limit = Decimal(str(self.settings.max_daily_drawdown_pct))

        if drawdown >= limit:
            return RiskCheckResult(
                check_name="daily_drawdown",
                passed=False,
                level=RiskLevel.KILL_SWITCH,
                message=f"Daily drawdown {drawdown:.2%} exceeds limit {limit:.2%}",
                current_value=drawdown,
                limit_value=limit,
            )
        elif drawdown >= limit * Decimal("0.8"):
            return RiskCheckResult(
                check_name="daily_drawdown",
                passed=True,
                level=RiskLevel.WARNING,
                message=f"Daily drawdown {drawdown:.2%} approaching limit {limit:.2%}",
                current_value=drawdown,
                limit_value=limit,
            )
        else:
            return RiskCheckResult(
                check_name="daily_drawdown",
                passed=True,
                level=RiskLevel.NORMAL,
                message=f"Daily drawdown {drawdown:.2%} within limit",
                current_value=drawdown,
                limit_value=limit,
            )

    def _check_position_concentration(
        self, position: Position, equity: Decimal
    ) -> RiskCheckResult:
        """Check position concentration against limit."""
        if equity == 0:
            return RiskCheckResult(
                check_name=f"position_concentration_{position.symbol}",
                passed=True,
                level=RiskLevel.NORMAL,
                message="Cannot calculate concentration (zero equity)",
            )

        concentration = abs(position.market_value) / equity
        limit = Decimal(str(self.settings.max_position_pct))

        if concentration > limit:
            return RiskCheckResult(
                check_name=f"position_concentration_{position.symbol}",
                passed=False,
                level=RiskLevel.CRITICAL,
                message=f"{position.symbol} concentration {concentration:.2%} exceeds limit {limit:.2%}",
                current_value=concentration,
                limit_value=limit,
            )
        elif concentration > limit * Decimal("0.9"):
            return RiskCheckResult(
                check_name=f"position_concentration_{position.symbol}",
                passed=True,
                level=RiskLevel.WARNING,
                message=f"{position.symbol} concentration {concentration:.2%} near limit",
                current_value=concentration,
                limit_value=limit,
            )
        else:
            return RiskCheckResult(
                check_name=f"position_concentration_{position.symbol}",
                passed=True,
                level=RiskLevel.NORMAL,
                message=f"{position.symbol} concentration {concentration:.2%} within limit",
                current_value=concentration,
                limit_value=limit,
            )


# Global risk office instance
_risk_office: RiskOffice | None = None


def get_risk_office() -> RiskOffice:
    """Get or create the global risk office instance."""
    global _risk_office
    if _risk_office is None:
        _risk_office = RiskOffice()
    return _risk_office
