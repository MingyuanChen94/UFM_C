"""Redis Streams event bus implementation."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Coroutine

import redis.asyncio as redis

from core.config import get_settings
from core.events.topics import ConsumerGroup, Topic
from core.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class Event:
    """An event message."""

    topic: Topic
    data: dict[str, Any]
    timestamp: datetime
    event_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Convert to dictionary for Redis."""
        return {
            "topic": self.topic.value,
            "data": json.dumps(self.data),
            "timestamp": self.timestamp.isoformat(),
        }

    @classmethod
    def from_redis(cls, topic: Topic, fields: dict[bytes, bytes], event_id: str) -> Event:
        """Create event from Redis stream entry."""
        data = json.loads(fields[b"data"].decode())
        timestamp = datetime.fromisoformat(fields[b"timestamp"].decode())
        return cls(
            topic=topic,
            data=data,
            timestamp=timestamp,
            event_id=event_id,
        )


EventHandler = Callable[[Event], Coroutine[Any, Any, None]]


class EventBus:
    """Redis Streams-based event bus."""

    def __init__(self, redis_url: str | None = None) -> None:
        settings = get_settings()
        self._redis_url = redis_url or settings.redis_url
        self._redis: redis.Redis | None = None
        self._handlers: dict[Topic, list[EventHandler]] = {}
        self._running = False
        self._consumer_tasks: list[asyncio.Task] = []

    @property
    def redis(self) -> redis.Redis:
        """Get Redis client, creating if needed."""
        if self._redis is None:
            self._redis = redis.from_url(self._redis_url, decode_responses=False)
        return self._redis

    async def connect(self) -> bool:
        """Connect to Redis and verify connection."""
        try:
            await self.redis.ping()
            logger.info("event_bus_connected", url=self._redis_url)
            return True
        except Exception as e:
            logger.error("event_bus_connection_failed", error=str(e))
            return False

    async def disconnect(self) -> None:
        """Disconnect from Redis."""
        self._running = False

        # Cancel consumer tasks
        for task in self._consumer_tasks:
            task.cancel()

        if self._consumer_tasks:
            await asyncio.gather(*self._consumer_tasks, return_exceptions=True)
            self._consumer_tasks.clear()

        if self._redis is not None:
            await self._redis.close()
            self._redis = None
            logger.info("event_bus_disconnected")

    async def publish(self, topic: Topic, data: dict[str, Any]) -> str | None:
        """Publish an event to a topic."""
        event = Event(
            topic=topic,
            data=data,
            timestamp=datetime.utcnow(),
        )

        try:
            event_id = await self.redis.xadd(
                topic.value,
                event.to_dict(),
                maxlen=10000,  # Keep last 10k events per stream
            )
            logger.debug("event_published", topic=topic.value, event_id=event_id)
            return event_id.decode() if isinstance(event_id, bytes) else event_id
        except Exception as e:
            logger.error("event_publish_failed", topic=topic.value, error=str(e))
            return None

    def subscribe(self, topic: Topic, handler: EventHandler) -> None:
        """Subscribe to a topic with a handler."""
        if topic not in self._handlers:
            self._handlers[topic] = []
        self._handlers[topic].append(handler)
        logger.debug("handler_subscribed", topic=topic.value)

    async def _ensure_consumer_group(
        self, topic: Topic, group: ConsumerGroup
    ) -> None:
        """Ensure consumer group exists for a topic."""
        try:
            await self.redis.xgroup_create(
                topic.value,
                group.value,
                id="0",
                mkstream=True,
            )
        except redis.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

    async def _consume_stream(
        self,
        topic: Topic,
        group: ConsumerGroup,
        consumer_name: str,
    ) -> None:
        """Consume events from a stream."""
        await self._ensure_consumer_group(topic, group)

        while self._running:
            try:
                # Read new events
                results = await self.redis.xreadgroup(
                    group.value,
                    consumer_name,
                    {topic.value: ">"},
                    count=10,
                    block=1000,  # Block for 1 second
                )

                if not results:
                    continue

                for stream_name, messages in results:
                    for event_id, fields in messages:
                        event_id_str = (
                            event_id.decode()
                            if isinstance(event_id, bytes)
                            else event_id
                        )
                        event = Event.from_redis(topic, fields, event_id_str)

                        # Call handlers
                        handlers = self._handlers.get(topic, [])
                        for handler in handlers:
                            try:
                                await handler(event)
                            except Exception as e:
                                logger.error(
                                    "handler_error",
                                    topic=topic.value,
                                    event_id=event_id_str,
                                    error=str(e),
                                )

                        # Acknowledge the event
                        await self.redis.xack(topic.value, group.value, event_id)

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error("stream_consume_error", topic=topic.value, error=str(e))
                await asyncio.sleep(1)  # Back off on error

    async def start_consuming(
        self,
        group: ConsumerGroup = ConsumerGroup.EXECUTION,
        consumer_name: str = "worker-1",
    ) -> None:
        """Start consuming events from subscribed topics."""
        self._running = True

        for topic in self._handlers.keys():
            task = asyncio.create_task(
                self._consume_stream(topic, group, consumer_name)
            )
            self._consumer_tasks.append(task)

        logger.info(
            "event_consumption_started",
            topics=[t.value for t in self._handlers.keys()],
            group=group.value,
        )


# Global event bus instance
_event_bus: EventBus | None = None


def get_event_bus() -> EventBus:
    """Get or create the global event bus instance."""
    global _event_bus
    if _event_bus is None:
        _event_bus = EventBus()
    return _event_bus
