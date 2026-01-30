"""Event topic definitions for Redis Streams."""

from enum import Enum


class Topic(str, Enum):
    """Event topics for the trading system."""

    # Market data events
    TICK = "market:tick"
    BAR = "market:bar"
    QUOTE = "market:quote"

    # Trading events
    SIGNAL = "trading:signal"
    IDEA = "trading:idea"
    ORDER_REQUEST = "trading:order_request"
    ORDER_STATUS = "trading:order_status"
    FILL = "trading:fill"

    # Risk events
    RISK_CHECK = "risk:check"
    RISK_ALERT = "risk:alert"
    KILL_SWITCH = "risk:kill_switch"

    # System events
    HEALTH = "system:health"
    ERROR = "system:error"

    # Agent events
    AGENT_OUTPUT = "agent:output"
    COORDINATOR_DECISION = "agent:coordinator_decision"


# Consumer group names
class ConsumerGroup(str, Enum):
    """Consumer groups for processing events."""

    EXECUTION = "execution"
    RISK = "risk"
    ATTRIBUTION = "attribution"
    AUDIT = "audit"
