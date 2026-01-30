"""Order submission - sends validated orders to broker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from core.audit.logger import get_audit_logger
from core.broker.ibkr.orders import OrderManager, OrderRequest, OrderResult
from core.db.models import OrderStatus
from core.execution.validator import OrderValidator, ValidationContext, ValidationResult
from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.client import IBKRClient

logger = get_logger(__name__)


@dataclass
class SubmissionResult:
    """Result of order submission pipeline."""

    order_request: OrderRequest
    validation: ValidationResult
    order_result: OrderResult | None
    submitted: bool

    @property
    def success(self) -> bool:
        """Check if order was successfully submitted."""
        return (
            self.submitted
            and self.order_result is not None
            and self.order_result.success
        )


class OrderSubmitter:
    """Handles the full order submission pipeline."""

    def __init__(self, client: IBKRClient) -> None:
        self._client = client
        self._validator = OrderValidator()
        self._order_manager = OrderManager(client)
        self._audit_logger = get_audit_logger()

    async def submit(
        self,
        order: OrderRequest,
        context: ValidationContext,
        *,
        skip_validation: bool = False,
    ) -> SubmissionResult:
        """Submit an order through the validation and execution pipeline."""
        # Step 1: Validate
        if skip_validation:
            validation = ValidationResult(
                valid=True,
                checks_passed=["validation_skipped"],
                checks_failed=[],
                warnings=["validation_was_skipped"],
            )
        else:
            validation = self._validator.validate(order, context)

        # Step 2: Audit the request
        await self._audit_logger.log_order_request(
            decision_id=order.decision_id,
            agent_id="execution",  # Will be replaced with actual agent
            order_data={
                "symbol": order.symbol,
                "side": order.side.value,
                "order_type": order.order_type.value,
                "quantity": str(order.quantity),
                "limit_price": str(order.limit_price) if order.limit_price else None,
                "validation_passed": validation.valid,
                "checks_passed": validation.checks_passed,
                "checks_failed": validation.checks_failed,
            },
        )

        # Step 3: Audit risk check result
        await self._audit_logger.log_risk_check(
            decision_id=order.decision_id,
            check_name="pre_flight_validation",
            passed=validation.valid,
            details={
                "checks_passed": validation.checks_passed,
                "checks_failed": validation.checks_failed,
                "warnings": validation.warnings,
            },
        )

        # Step 4: Submit if valid
        if not validation.valid:
            logger.warning(
                "order_not_submitted_validation_failed",
                decision_id=order.decision_id,
                failed_checks=validation.checks_failed,
            )
            return SubmissionResult(
                order_request=order,
                validation=validation,
                order_result=OrderResult(
                    success=False,
                    status=OrderStatus.REJECTED,
                    error=f"Validation failed: {', '.join(validation.checks_failed)}",
                ),
                submitted=False,
            )

        # Step 5: Submit to broker
        order_result = await self._order_manager.submit_order(order)

        logger.info(
            "order_submission_complete",
            decision_id=order.decision_id,
            success=order_result.success,
            broker_order_id=order_result.broker_order_id,
            status=order_result.status.value,
        )

        return SubmissionResult(
            order_request=order,
            validation=validation,
            order_result=order_result,
            submitted=True,
        )

    async def submit_batch(
        self,
        orders: list[OrderRequest],
        context: ValidationContext,
    ) -> list[SubmissionResult]:
        """Submit a batch of orders."""
        results: list[SubmissionResult] = []

        for order in orders:
            result = await self.submit(order, context)
            results.append(result)

            # Update context with newly submitted orders
            if result.submitted:
                context.pending_orders.append(order)

        submitted_count = sum(1 for r in results if r.submitted)
        success_count = sum(1 for r in results if r.success)

        logger.info(
            "batch_submission_complete",
            total=len(orders),
            submitted=submitted_count,
            successful=success_count,
        )

        return results
