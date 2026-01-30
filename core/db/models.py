"""SQLAlchemy models for the trading system."""

from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Optional

from sqlalchemy import (
    JSON,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Base class for all models."""

    pass


class OrderSide(str, Enum):
    """Order side enumeration."""

    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    """Order type enumeration."""

    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP = "STOP"
    STOP_LIMIT = "STOP_LIMIT"


class OrderStatus(str, Enum):
    """Order status enumeration."""

    PENDING = "PENDING"
    SUBMITTED = "SUBMITTED"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    ERROR = "ERROR"


class SecurityType(str, Enum):
    """Security type enumeration."""

    STOCK = "STK"
    OPTION = "OPT"


class AccountSnapshot(Base):
    """Periodic snapshots of account state."""

    __tablename__ = "account_snapshots"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    account_id: Mapped[str] = mapped_column(String(50))
    net_liquidation: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    total_cash: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    buying_power: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    base_currency: Mapped[str] = mapped_column(String(3))
    fx_rate_to_gbp: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=1.0)


class PositionRecord(Base):
    """Historical position records."""

    __tablename__ = "position_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    symbol: Mapped[str] = mapped_column(String(20), index=True)
    sec_type: Mapped[SecurityType] = mapped_column(SAEnum(SecurityType))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    avg_cost: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    market_value: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    unrealized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    realized_pnl: Mapped[Decimal] = mapped_column(Numeric(18, 4))


class Order(Base):
    """Order records."""

    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(primary_key=True)
    decision_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    order_intent_hash: Mapped[str] = mapped_column(String(64), index=True)
    broker_order_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, default=datetime.utcnow, onupdate=datetime.utcnow
    )

    symbol: Mapped[str] = mapped_column(String(20), index=True)
    sec_type: Mapped[SecurityType] = mapped_column(SAEnum(SecurityType))
    side: Mapped[OrderSide] = mapped_column(SAEnum(OrderSide))
    order_type: Mapped[OrderType] = mapped_column(SAEnum(OrderType))
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    limit_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)
    stop_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)

    status: Mapped[OrderStatus] = mapped_column(
        SAEnum(OrderStatus), default=OrderStatus.PENDING
    )
    filled_quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4), default=0)
    avg_fill_price: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 4), nullable=True)

    # Agent attribution
    agent_id: Mapped[str] = mapped_column(String(50), index=True)
    strategy_id: Mapped[str] = mapped_column(String(50), index=True)

    # Relationships
    fills: Mapped[list["Fill"]] = relationship(back_populates="order")

    __table_args__ = (
        Index("ix_orders_created_status", "created_at", "status"),
    )


class Fill(Base):
    """Execution fill records."""

    __tablename__ = "fills"

    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id"), index=True)
    broker_exec_id: Mapped[str] = mapped_column(String(50), unique=True)

    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)
    quantity: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    price: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    commission: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    commission_currency: Mapped[str] = mapped_column(String(3))

    # FX conversion for base currency tracking
    fx_rate_to_gbp: Mapped[Decimal] = mapped_column(Numeric(10, 6), default=1.0)
    value_gbp: Mapped[Decimal] = mapped_column(Numeric(18, 4))
    commission_gbp: Mapped[Decimal] = mapped_column(Numeric(18, 4))

    # Relationship
    order: Mapped["Order"] = relationship(back_populates="fills")


class Signal(Base):
    """Strategy signals."""

    __tablename__ = "signals"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)

    agent_id: Mapped[str] = mapped_column(String(50), index=True)
    strategy_id: Mapped[str] = mapped_column(String(50), index=True)

    symbol: Mapped[str] = mapped_column(String(20), index=True)
    signal_type: Mapped[str] = mapped_column(String(20))  # BUY, SELL, HOLD
    confidence: Mapped[Decimal] = mapped_column(Numeric(5, 4))  # 0.0000 to 1.0000
    target_weight: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 4), nullable=True)

    # Signal metadata
    reasoning: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    data_snapshot: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_signals_agent_symbol", "agent_id", "symbol", "timestamp"),
    )


class AgentOutput(Base):
    """Agent decision outputs for auditability."""

    __tablename__ = "agent_outputs"

    id: Mapped[int] = mapped_column(primary_key=True)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)

    agent_id: Mapped[str] = mapped_column(String(50), index=True)
    agent_type: Mapped[str] = mapped_column(String(50))

    # Input context
    input_data: Mapped[dict] = mapped_column(JSON)

    # Output
    output_data: Mapped[dict] = mapped_column(JSON)

    # Model info (if LLM-based)
    model_version_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("model_versions.id"), nullable=True
    )
    prompt_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Performance
    latency_ms: Mapped[Optional[int]] = mapped_column(nullable=True)


class ModelVersion(Base):
    """LLM and model version tracking."""

    __tablename__ = "model_versions"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    provider: Mapped[str] = mapped_column(String(50))  # openai, anthropic, google, local
    model_name: Mapped[str] = mapped_column(String(100))
    model_version: Mapped[str] = mapped_column(String(50))

    # Champion/challenger tracking
    is_champion: Mapped[bool] = mapped_column(default=False)
    promoted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    demoted_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    # Performance metrics
    metrics: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)

    __table_args__ = (
        Index("ix_model_versions_champion", "is_champion", "provider"),
    )
