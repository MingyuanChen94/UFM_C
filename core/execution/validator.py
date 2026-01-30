"""Order validation - pre-flight checks before submission."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from core.broker.ibkr.orders import OrderRequest
from core.config import get_settings
from core.data.universe import get_universe
from core.db.models import OrderSide
from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.account import AccountSummary, Position

logger = get_logger(__name__)


@dataclass
class ValidationResult:
    """Result of order validation."""

    valid: bool
    checks_passed: list[str]
    checks_failed: list[str]
    warnings: list[str]

    @property
    def all_checks(self) -> list[str]:
        """Get all check names."""
        return self.checks_passed + self.checks_failed


@dataclass
class ValidationContext:
    """Context for order validation."""

    account_summary: AccountSummary | None
    positions: list[Position]
    pending_orders: list[OrderRequest]


class OrderValidator:
    """Validates orders against risk constraints."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.universe = get_universe()

    def validate(
        self,
        order: OrderRequest,
        context: ValidationContext,
    ) -> ValidationResult:
        """Validate an order against all constraints."""
        checks_passed: list[str] = []
        checks_failed: list[str] = []
        warnings: list[str] = []

        # Check 1: Symbol in universe
        if self.universe.contains(order.symbol):
            checks_passed.append("symbol_in_universe")
        else:
            checks_failed.append("symbol_in_universe")
            logger.warning("validation_failed_symbol_not_in_universe", symbol=order.symbol)

        # Check 2: Quantity is positive
        if order.quantity > 0:
            checks_passed.append("quantity_positive")
        else:
            checks_failed.append("quantity_positive")

        # Check 3: Limit price valid for limit orders
        if order.order_type.value == "LIMIT":
            if order.limit_price is not None and order.limit_price > 0:
                checks_passed.append("limit_price_valid")
            else:
                checks_failed.append("limit_price_valid")
        else:
            checks_passed.append("limit_price_valid")  # N/A for market orders

        # Check 4: Position size limit
        if context.account_summary is not None:
            position_check = self._check_position_size(order, context)
            if position_check:
                checks_passed.append("position_size_limit")
            else:
                checks_failed.append("position_size_limit")
        else:
            warnings.append("account_summary_unavailable_skipping_position_check")
            checks_passed.append("position_size_limit")  # Pass with warning

        # Check 5: Max open orders
        open_order_count = len(context.pending_orders)
        if open_order_count < self.settings.max_open_orders:
            checks_passed.append("max_open_orders")
        else:
            checks_failed.append("max_open_orders")
            logger.warning(
                "validation_failed_max_open_orders",
                current=open_order_count,
                max=self.settings.max_open_orders,
            )

        # Check 6: Trading enabled
        if self.settings.trading_enabled:
            checks_passed.append("trading_enabled")
        else:
            checks_failed.append("trading_enabled")

        valid = len(checks_failed) == 0

        if not valid:
            logger.warning(
                "order_validation_failed",
                decision_id=order.decision_id,
                failed_checks=checks_failed,
            )
        else:
            logger.info(
                "order_validation_passed",
                decision_id=order.decision_id,
                checks=len(checks_passed),
            )

        return ValidationResult(
            valid=valid,
            checks_passed=checks_passed,
            checks_failed=checks_failed,
            warnings=warnings,
        )

    def _check_position_size(
        self,
        order: OrderRequest,
        context: ValidationContext,
    ) -> bool:
        """Check if order respects position size limits."""
        if context.account_summary is None:
            return True  # Can't check without account data

        equity = context.account_summary.net_liquidation
        max_position_value = equity * Decimal(str(self.settings.max_position_pct))

        # Find current position in this symbol
        current_position = Decimal("0")
        for pos in context.positions:
            if pos.symbol == order.symbol:
                current_position = pos.market_value
                break

        # Estimate new position value (rough - uses market value assumption)
        # In production, should use current price
        estimated_order_value = order.quantity * Decimal("100")  # Placeholder

        if order.side == OrderSide.BUY:
            new_position = current_position + estimated_order_value
        else:
            new_position = abs(current_position - estimated_order_value)

        return new_position <= max_position_value

    def validate_batch(
        self,
        orders: list[OrderRequest],
        context: ValidationContext,
    ) -> dict[str, ValidationResult]:
        """Validate a batch of orders."""
        results: dict[str, ValidationResult] = {}

        for order in orders:
            results[order.decision_id] = self.validate(order, context)

        valid_count = sum(1 for r in results.values() if r.valid)
        logger.info(
            "batch_validation_complete",
            total=len(orders),
            valid=valid_count,
            invalid=len(orders) - valid_count,
        )

        return results
