"""Main trading loop runner."""

import asyncio
import signal
import sys
from datetime import datetime
from decimal import Decimal

from rich.console import Console

from core.agents.base import AgentContext
from core.agents.performance.attribution import get_performance_tracker
from core.agents.risk.constraints import get_risk_office
from core.agents.technical.momentum import SimpleMomentumStrategy
from core.audit.logger import get_audit_logger
from core.broker.ibkr.account import get_account_summary, get_portfolio
from core.broker.ibkr.client import IBKRClient
from core.broker.ibkr.health import check_health
from core.broker.ibkr.market_data import MarketDataManager
from core.config import get_settings
from core.data.universe import get_universe
from core.db.session import close_db, init_db
from core.events.bus import get_event_bus
from core.execution.compiler import TradeIdea, compile_order
from core.execution.submitter import OrderSubmitter
from core.execution.validator import ValidationContext
from core.utils.logging import get_logger, setup_logging

logger = get_logger(__name__)
console = Console()


class TradingRunner:
    """Main trading loop orchestrator."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self.client: IBKRClient | None = None
        self.market_data: MarketDataManager | None = None
        self.submitter: OrderSubmitter | None = None
        self.risk_office = get_risk_office()
        self.tracker = get_performance_tracker()
        self.audit = get_audit_logger()
        self.event_bus = get_event_bus()
        self.universe = get_universe()

        # Agents
        self.momentum_strategy = SimpleMomentumStrategy(
            universe=self.universe.symbols[:5],  # Start with first 5 symbols
        )

        self._running = False
        self._loop_interval = 60  # seconds between trading loop iterations

    async def start(self) -> None:
        """Start the trading system."""
        logger.info("starting_trading_system")
        console.print("[bold green]Starting AI Hedge Fund Trading System[/bold green]")

        # Initialize database
        await init_db()

        # Connect to broker
        self.client = IBKRClient(self.settings)
        status = await self.client.connect()

        if not status.connected:
            logger.error("broker_connection_failed", error=status.error)
            console.print(f"[red]Failed to connect to broker: {status.error}[/red]")
            return

        # Initialize components
        self.market_data = MarketDataManager(self.client)
        self.submitter = OrderSubmitter(self.client)

        # Connect to event bus
        await self.event_bus.connect()

        # Subscribe to market data for universe
        console.print(f"Subscribing to market data for {len(self.universe.symbols)} symbols...")
        await self.market_data.subscribe_universe(self.universe.symbols)

        # Get initial account state
        account = await get_account_summary(self.client)
        if account:
            self.tracker.set_daily_start(account.net_liquidation)
            self.risk_office.set_daily_start(account.net_liquidation)
            console.print(f"Starting equity: ${account.net_liquidation:,.2f}")

        # Start main loop
        self._running = True
        await self._run_loop()

    async def stop(self) -> None:
        """Stop the trading system gracefully."""
        logger.info("stopping_trading_system")
        console.print("\n[yellow]Shutting down...[/yellow]")

        self._running = False

        if self.market_data:
            await self.market_data.unsubscribe_all()

        await self.event_bus.disconnect()

        if self.client:
            await self.client.disconnect()

        await close_db()

        console.print("[green]Shutdown complete[/green]")

    async def _run_loop(self) -> None:
        """Main trading loop."""
        logger.info("trading_loop_started")

        while self._running:
            try:
                await self._trading_iteration()
            except Exception as e:
                logger.error("trading_iteration_error", error=str(e))
                await self.audit.log(
                    event_type="ERROR",
                    component="runner",
                    action="iteration_failed",
                    data={"error": str(e)},
                )

            # Wait for next iteration
            await asyncio.sleep(self._loop_interval)

    async def _trading_iteration(self) -> None:
        """Single iteration of the trading loop."""
        timestamp = datetime.utcnow()
        logger.debug("trading_iteration_start", timestamp=timestamp.isoformat())

        # Health check
        health = await check_health(self.client)
        if not health.healthy:
            logger.warning("health_check_failed", errors=health.errors)
            return

        # Risk assessment
        positions = await get_portfolio(self.client)
        account = await get_account_summary(self.client)

        if account is None:
            logger.warning("account_data_unavailable")
            return

        risk_assessment = self.risk_office.assess_risk(
            account=account,
            positions=positions,
            broker_connected=health.broker_connected,
            market_data_fresh=True,  # TODO: implement staleness check
        )

        if not risk_assessment.can_trade:
            logger.warning(
                "trading_halted_by_risk",
                level=risk_assessment.overall_level.value,
            )
            return

        # Build agent context
        context = AgentContext(
            timestamp=timestamp,
            portfolio_value=account.net_liquidation,
            cash_available=account.total_cash,
            positions={p.symbol: p.quantity for p in positions},
            market_data=self._build_market_data_snapshot(),
        )

        # Run strategy agents
        output = await self.momentum_strategy.run(context)

        # Log agent output
        await self.audit.log_agent_decision(
            agent_id=output.agent_id,
            decision_type="strategy_run",
            input_data={"timestamp": timestamp.isoformat()},
            output_data={
                "signals": len(output.signals),
                "ideas": len(output.ideas),
                "reasoning": output.reasoning,
            },
        )

        # Process ideas (if trading enabled)
        if output.ideas and self.settings.trading_enabled:
            await self._process_ideas(output.ideas, context, positions)

        logger.debug(
            "trading_iteration_complete",
            signals=len(output.signals),
            ideas=len(output.ideas),
        )

    def _build_market_data_snapshot(self) -> dict:
        """Build market data snapshot for agents."""
        snapshot = {}

        if self.market_data is None:
            return snapshot

        for symbol in self.universe.symbols:
            quote = self.market_data.get_quote(symbol)
            if quote:
                # For now, just use current price as single data point
                # In production, would have historical prices
                snapshot[symbol] = {
                    "prices": [quote.last] if quote.last else [],
                    "timestamps": [quote.timestamp],
                    "bid": quote.bid,
                    "ask": quote.ask,
                    "volume": quote.volume,
                }

        return snapshot

    async def _process_ideas(
        self,
        ideas: list,
        context: AgentContext,
        positions: list,
    ) -> None:
        """Process trade ideas through execution pipeline."""
        if self.submitter is None:
            return

        validation_context = ValidationContext(
            account_summary=None,  # Will be fetched
            positions=positions,
            pending_orders=[],
        )

        for idea in ideas:
            # Convert to TradeIdea
            trade_idea = TradeIdea(
                symbol=idea.symbol,
                side=idea.side,
                target_quantity=idea.target_quantity,
                agent_id=self.momentum_strategy.agent_id,
                strategy_id=self.momentum_strategy.strategy_name,
                reasoning=idea.thesis,
                confidence=idea.confidence,
            )

            # Compile to order
            order = compile_order(trade_idea)

            # Submit through pipeline
            result = await self.submitter.submit(order, validation_context)

            if result.success:
                logger.info(
                    "order_submitted",
                    symbol=idea.symbol,
                    side=idea.side.value,
                    quantity=str(idea.target_quantity),
                )
            else:
                logger.warning(
                    "order_not_submitted",
                    symbol=idea.symbol,
                    reason=result.order_result.error if result.order_result else "unknown",
                )


async def run_trader() -> None:
    """Run the trader with signal handling."""
    runner = TradingRunner()

    # Set up signal handlers
    loop = asyncio.get_event_loop()

    def handle_shutdown():
        logger.info("shutdown_signal_received")
        asyncio.create_task(runner.stop())

    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, handle_shutdown)

    try:
        await runner.start()
    except KeyboardInterrupt:
        pass
    finally:
        await runner.stop()


def main() -> None:
    """Entry point for trader runner."""
    setup_logging()
    asyncio.run(run_trader())


if __name__ == "__main__":
    main()
