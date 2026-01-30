"""Append-only JSONL audit logger."""

from __future__ import annotations

import asyncio
import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import aiofiles

from core.config import get_settings
from core.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class AuditEntry:
    """An audit log entry."""

    timestamp: datetime
    event_type: str
    component: str
    action: str
    data: dict[str, Any]
    entry_id: str = field(default_factory=lambda: str(uuid4()))
    decision_id: str | None = None
    agent_id: str | None = None
    order_id: str | None = None

    def to_json(self) -> str:
        """Convert to JSON string."""
        d = asdict(self)
        d["timestamp"] = self.timestamp.isoformat()
        return json.dumps(d)


class AuditLogger:
    """Append-only JSONL audit logger."""

    def __init__(self, log_path: Path | None = None) -> None:
        settings = get_settings()
        self._log_path = log_path or settings.audit_log_path
        self._write_lock = asyncio.Lock()
        self._initialized = False

    async def _ensure_initialized(self) -> None:
        """Ensure log file and directory exist."""
        if self._initialized:
            return

        self._log_path.parent.mkdir(parents=True, exist_ok=True)

        if not self._log_path.exists():
            self._log_path.touch()

        self._initialized = True
        logger.info("audit_logger_initialized", path=str(self._log_path))

    async def log(
        self,
        event_type: str,
        component: str,
        action: str,
        data: dict[str, Any],
        *,
        decision_id: str | None = None,
        agent_id: str | None = None,
        order_id: str | None = None,
    ) -> str:
        """Log an audit entry. Returns the entry ID."""
        await self._ensure_initialized()

        entry = AuditEntry(
            timestamp=datetime.utcnow(),
            event_type=event_type,
            component=component,
            action=action,
            data=data,
            decision_id=decision_id,
            agent_id=agent_id,
            order_id=order_id,
        )

        async with self._write_lock:
            async with aiofiles.open(self._log_path, mode="a") as f:
                await f.write(entry.to_json() + "\n")

        logger.debug(
            "audit_entry_logged",
            entry_id=entry.entry_id,
            event_type=event_type,
            component=component,
        )

        return entry.entry_id

    async def log_order_request(
        self,
        decision_id: str,
        agent_id: str,
        order_data: dict[str, Any],
    ) -> str:
        """Log an order request."""
        return await self.log(
            event_type="ORDER",
            component="execution",
            action="order_requested",
            data=order_data,
            decision_id=decision_id,
            agent_id=agent_id,
        )

    async def log_risk_check(
        self,
        decision_id: str,
        check_name: str,
        passed: bool,
        details: dict[str, Any],
    ) -> str:
        """Log a risk check result."""
        return await self.log(
            event_type="RISK",
            component="risk_office",
            action="risk_check_" + ("passed" if passed else "failed"),
            data={"check_name": check_name, "passed": passed, **details},
            decision_id=decision_id,
        )

    async def log_agent_decision(
        self,
        agent_id: str,
        decision_type: str,
        input_data: dict[str, Any],
        output_data: dict[str, Any],
        decision_id: str | None = None,
    ) -> str:
        """Log an agent decision."""
        return await self.log(
            event_type="AGENT",
            component=agent_id,
            action=decision_type,
            data={"input": input_data, "output": output_data},
            decision_id=decision_id,
            agent_id=agent_id,
        )

    async def log_fill(
        self,
        order_id: str,
        fill_data: dict[str, Any],
    ) -> str:
        """Log an execution fill."""
        return await self.log(
            event_type="FILL",
            component="execution",
            action="order_filled",
            data=fill_data,
            order_id=order_id,
        )

    async def read_entries(
        self,
        start_time: datetime | None = None,
        end_time: datetime | None = None,
        event_type: str | None = None,
        limit: int = 1000,
    ) -> list[AuditEntry]:
        """Read audit entries with optional filters."""
        await self._ensure_initialized()

        entries: list[AuditEntry] = []

        async with aiofiles.open(self._log_path, mode="r") as f:
            async for line in f:
                if not line.strip():
                    continue

                try:
                    d = json.loads(line)
                    entry = AuditEntry(
                        timestamp=datetime.fromisoformat(d["timestamp"]),
                        event_type=d["event_type"],
                        component=d["component"],
                        action=d["action"],
                        data=d["data"],
                        entry_id=d["entry_id"],
                        decision_id=d.get("decision_id"),
                        agent_id=d.get("agent_id"),
                        order_id=d.get("order_id"),
                    )

                    # Apply filters
                    if start_time and entry.timestamp < start_time:
                        continue
                    if end_time and entry.timestamp > end_time:
                        continue
                    if event_type and entry.event_type != event_type:
                        continue

                    entries.append(entry)

                    if len(entries) >= limit:
                        break

                except (json.JSONDecodeError, KeyError) as e:
                    logger.warning("invalid_audit_entry", error=str(e))
                    continue

        return entries


# Global audit logger instance
_audit_logger: AuditLogger | None = None


def get_audit_logger() -> AuditLogger:
    """Get or create the global audit logger instance."""
    global _audit_logger
    if _audit_logger is None:
        _audit_logger = AuditLogger()
    return _audit_logger
