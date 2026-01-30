# AI Hedge Fund

Multi-agent AI trading system for US equities and options using IBKR paper trading.

## Quick Start

### Prerequisites

- Python 3.11+
- [uv](https://github.com/astral-sh/uv) package manager
- IBKR TWS or IB Gateway (paper trading account)
- Redis (for event bus)

### Installation

```bash
# Clone and navigate to project
cd ai-hedge-fund

# Install dependencies
uv sync

# Copy environment template
cp .env.example .env

# Edit .env with your settings
```

### Running

```bash
# 1. Start IBKR TWS/Gateway (paper trading on port 7497)

# 2. Verify connection
python -m apps.trader healthcheck

# 3. Run trader (with TRADING_ENABLED=false for observation mode)
python -m apps.trader run

# 4. Generate daily report
python -m apps.reports.daily
```

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     Strategy Pods                            │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐    │
│  │Technical │  │Sentiment │  │ Options  │  │  Macro   │    │
│  │   Pod    │  │   Pod    │  │   Pod    │  │   Pod    │    │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘    │
└───────┼─────────────┼───────────────┼───────────────┼───────┘
        │             │               │               │
        └─────────────┴───────┬───────┴───────────────┘
                              ▼
                    ┌─────────────────┐
                    │  CIO/Allocator  │
                    │ (debate + plan) │
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐
                    │  Risk Office    │
                    │ (hard limits)   │
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐
                    │ Execution Desk  │
                    │ (IBKR orders)   │
                    └────────┬────────┘
                             ▼
                    ┌─────────────────┐
                    │   Attribution   │
                    │ (P&L tracking)  │
                    └─────────────────┘
```

## Safety Features

- **Trading disabled by default** - Must set `TRADING_ENABLED=true`
- **Paper trading default** - Port 7497 (paper), not 7496 (live)
- **Kill switches** - Auto-halt on broker disconnect, daily drawdown limit
- **Idempotency** - Duplicate orders blocked via intent hash
- **Audit trail** - All decisions logged in JSONL for replay

## Configuration

Key environment variables in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `TRADING_ENABLED` | `false` | Must be `true` to place orders |
| `IBKR_HOST` | `127.0.0.1` | IBKR Gateway host |
| `IBKR_PORT` | `7497` | 7497=paper, 7496=live |
| `MAX_POSITION_PCT` | `0.20` | Max single position (20%) |
| `MAX_DAILY_DRAWDOWN_PCT` | `0.05` | Daily loss limit (5%) |
| `ACCOUNT_BASE_CCY` | `GBP` | Base currency for P&L |

## Development

```bash
# Install dev dependencies
uv sync --all-extras

# Run tests
pytest tests/

# Lint
ruff check .

# Format
ruff format .
```

## Project Structure

```
ai-hedge-fund/
├── apps/
│   ├── trader/          # Trading runtime
│   ├── lab/             # Evolution/backtesting
│   └── reports/         # Report generation
├── core/
│   ├── agents/          # Strategy pods, risk, performance
│   ├── broker/ibkr/     # IBKR integration
│   ├── db/              # Database models
│   ├── events/          # Redis event bus
│   ├── execution/       # Order pipeline
│   └── audit/           # Audit logging
├── tests/
└── infra/               # Docker, migrations
```

## License

Private - All rights reserved.
