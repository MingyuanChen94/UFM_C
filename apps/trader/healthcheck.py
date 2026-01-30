"""Health check command for the trading system."""

import asyncio
import sys

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from core.broker.ibkr.client import IBKRClient
from core.broker.ibkr.health import check_health
from core.config import get_settings
from core.utils.logging import setup_logging

console = Console()


async def run_healthcheck() -> int:
    """Run health check and display results."""
    settings = get_settings()
    setup_logging()

    console.print("\n[bold blue]AI Hedge Fund - Health Check[/bold blue]\n")

    # Connection info
    console.print(
        f"Connecting to IBKR at [cyan]{settings.ibkr_host}:{settings.ibkr_port}[/cyan] "
        f"(client_id={settings.ibkr_client_id})"
    )

    client = IBKRClient(settings)

    try:
        # Connect to broker
        status = await client.connect()

        if not status.connected:
            console.print(
                Panel(
                    f"[red]Connection Failed[/red]\n\nError: {status.error}",
                    title="Broker Status",
                )
            )
            return 1

        # Run health check
        health = await check_health(client)

        # Display status panel
        status_color = "green" if health.healthy else "red"
        status_text = "HEALTHY" if health.healthy else "UNHEALTHY"

        status_table = Table(show_header=False, box=None)
        status_table.add_column("Key", style="dim")
        status_table.add_column("Value")

        status_table.add_row("Status", f"[{status_color}]{status_text}[/{status_color}]")
        status_table.add_row("Timestamp", str(health.timestamp))
        status_table.add_row("Broker Connected", "Yes" if health.broker_connected else "No")
        status_table.add_row(
            "Trading Enabled",
            "[yellow]Yes[/yellow]" if health.trading_enabled else "[green]No (safe)[/green]",
        )
        status_table.add_row(
            "Account Type",
            "[green]Paper[/green]" if health.is_paper_account else "[red]LIVE[/red]",
        )

        console.print(Panel(status_table, title="System Status"))

        # Display account summary
        if health.account_summary:
            acct = health.account_summary
            acct_table = Table(show_header=False, box=None)
            acct_table.add_column("Key", style="dim")
            acct_table.add_column("Value")

            acct_table.add_row("Account ID", acct.account_id)
            acct_table.add_row("Net Liquidation", f"${acct.net_liquidation:,.2f}")
            acct_table.add_row("Total Cash", f"${acct.total_cash:,.2f}")
            acct_table.add_row("Buying Power", f"${acct.buying_power:,.2f}")
            acct_table.add_row("Cushion", f"{acct.cushion:.2%}")

            console.print(Panel(acct_table, title="Account Summary"))

        # Display positions
        if health.positions:
            pos_table = Table(title="Positions")
            pos_table.add_column("Symbol")
            pos_table.add_column("Type")
            pos_table.add_column("Qty", justify="right")
            pos_table.add_column("Avg Cost", justify="right")
            pos_table.add_column("Market Value", justify="right")
            pos_table.add_column("Unrealized P&L", justify="right")

            for pos in health.positions:
                pnl_color = "green" if pos.unrealized_pnl >= 0 else "red"
                pos_table.add_row(
                    pos.symbol,
                    pos.sec_type,
                    f"{pos.quantity:,.0f}",
                    f"${pos.avg_cost:,.2f}",
                    f"${pos.market_value:,.2f}",
                    f"[{pnl_color}]${pos.unrealized_pnl:,.2f}[/{pnl_color}]",
                )

            console.print(pos_table)
        else:
            console.print("[dim]No positions[/dim]")

        # Display errors
        if health.errors:
            console.print("\n[red]Errors:[/red]")
            for error in health.errors:
                console.print(f"  - {error}")

        # Display safety reminder
        if not health.trading_enabled:
            console.print(
                "\n[green]Safety:[/green] Trading is disabled. "
                "Set TRADING_ENABLED=true to enable order placement."
            )

        return 0 if health.healthy else 1

    finally:
        await client.disconnect()


def main() -> None:
    """Entry point for healthcheck command."""
    exit_code = asyncio.run(run_healthcheck())
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
