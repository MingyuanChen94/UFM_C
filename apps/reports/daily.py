"""Daily report generation."""

import asyncio
import sys
from datetime import datetime
from decimal import Decimal

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from core.agents.performance.attribution import get_performance_tracker
from core.broker.ibkr.account import get_account_summary, get_portfolio
from core.broker.ibkr.client import IBKRClient
from core.broker.ibkr.orders import get_recent_executions
from core.config import get_settings
from core.utils.logging import setup_logging

console = Console()


async def generate_daily_report() -> None:
    """Generate and display the daily report."""
    settings = get_settings()
    setup_logging()

    console.print("\n[bold blue]AI Hedge Fund - Daily Report[/bold blue]")
    console.print(f"[dim]Generated: {datetime.utcnow().isoformat()}[/dim]\n")

    client = IBKRClient(settings)

    try:
        status = await client.connect()

        if not status.connected:
            console.print(f"[red]Failed to connect to broker: {status.error}[/red]")
            return

        # Fetch data
        account = await get_account_summary(client)
        positions = await get_portfolio(client)
        executions = await get_recent_executions(client)

        if account is None:
            console.print("[red]Failed to fetch account data[/red]")
            return

        # Performance tracker
        tracker = get_performance_tracker()
        snapshot = tracker.get_snapshot(account, positions)

        # === Account Summary ===
        summary_table = Table(show_header=False, box=None)
        summary_table.add_column("Metric", style="dim")
        summary_table.add_column("Value", justify="right")

        summary_table.add_row("Account ID", account.account_id)
        summary_table.add_row("Net Liquidation", f"${account.net_liquidation:,.2f}")
        summary_table.add_row("Total Cash", f"${account.total_cash:,.2f}")
        summary_table.add_row("Buying Power", f"${account.buying_power:,.2f}")

        pnl_color = "green" if snapshot.daily_pnl >= 0 else "red"
        summary_table.add_row(
            "Daily P&L",
            f"[{pnl_color}]${snapshot.daily_pnl:,.2f} ({snapshot.daily_pnl_pct:+.2%})[/{pnl_color}]",
        )
        summary_table.add_row("Total Commission", f"${snapshot.total_commission:,.2f}")

        console.print(Panel(summary_table, title="Account Summary"))

        # === Positions ===
        if positions:
            pos_table = Table(title="Current Positions")
            pos_table.add_column("Symbol")
            pos_table.add_column("Type")
            pos_table.add_column("Qty", justify="right")
            pos_table.add_column("Avg Cost", justify="right")
            pos_table.add_column("Market Value", justify="right")
            pos_table.add_column("Unrealized P&L", justify="right")
            pos_table.add_column("% of Portfolio", justify="right")

            total_value = account.net_liquidation

            for pos in positions:
                pnl_color = "green" if pos.unrealized_pnl >= 0 else "red"
                weight = (
                    pos.market_value / total_value * 100 if total_value > 0 else Decimal("0")
                )

                pos_table.add_row(
                    pos.symbol,
                    pos.sec_type,
                    f"{pos.quantity:,.0f}",
                    f"${pos.avg_cost:,.2f}",
                    f"${pos.market_value:,.2f}",
                    f"[{pnl_color}]${pos.unrealized_pnl:,.2f}[/{pnl_color}]",
                    f"{weight:.1f}%",
                )

            console.print(pos_table)
        else:
            console.print("[dim]No positions[/dim]\n")

        # === Today's Executions ===
        if executions:
            exec_table = Table(title="Today's Executions")
            exec_table.add_column("Time")
            exec_table.add_column("Symbol")
            exec_table.add_column("Side")
            exec_table.add_column("Qty", justify="right")
            exec_table.add_column("Price", justify="right")
            exec_table.add_column("Commission", justify="right")

            for ex in executions:
                side_color = "green" if ex.side == "BOT" else "red"
                exec_table.add_row(
                    ex.timestamp.strftime("%H:%M:%S"),
                    ex.symbol,
                    f"[{side_color}]{ex.side}[/{side_color}]",
                    f"{ex.quantity:,.0f}",
                    f"${ex.price:,.2f}",
                    f"${ex.commission:,.2f}",
                )

            console.print(exec_table)
        else:
            console.print("[dim]No executions today[/dim]\n")

        # === Risk Metrics ===
        max_drawdown = tracker.calculate_max_drawdown(account.net_liquidation)

        risk_table = Table(show_header=False, box=None)
        risk_table.add_column("Metric", style="dim")
        risk_table.add_column("Value", justify="right")

        risk_table.add_row("Max Drawdown (from HWM)", f"{max_drawdown:.2%}")
        risk_table.add_row(
            "Daily Drawdown Limit", f"{settings.max_daily_drawdown_pct:.2%}"
        )
        risk_table.add_row("Max Position Size", f"{settings.max_position_pct:.2%}")
        risk_table.add_row(
            "Trading Enabled",
            "[yellow]Yes[/yellow]" if settings.trading_enabled else "[green]No[/green]",
        )

        console.print(Panel(risk_table, title="Risk Metrics"))

        # === Agent Attribution ===
        attributions = tracker.get_agent_attribution()
        if attributions:
            attr_table = Table(title="Agent Attribution")
            attr_table.add_column("Agent")
            attr_table.add_column("P&L", justify="right")
            attr_table.add_column("Trades", justify="right")

            for attr in attributions:
                pnl_color = "green" if attr.pnl >= 0 else "red"
                attr_table.add_row(
                    attr.agent_id,
                    f"[{pnl_color}]${attr.pnl:,.2f}[/{pnl_color}]",
                    str(attr.trades),
                )

            console.print(attr_table)

    finally:
        await client.disconnect()


def main() -> None:
    """Entry point for daily report."""
    asyncio.run(generate_daily_report())


if __name__ == "__main__":
    main()
