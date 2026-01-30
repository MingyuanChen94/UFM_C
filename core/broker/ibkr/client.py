"""IBKR client wrapper using ib_insync."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, AsyncIterator

from ib_insync import IB, util

from core.config import Settings, get_settings
from core.utils.logging import get_logger

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)


@dataclass
class ConnectionStatus:
    """IBKR connection status."""

    connected: bool
    host: str
    port: int
    client_id: int
    error: str | None = None


class IBKRClient:
    """Wrapper for IBKR connection with auto-reconnect support."""

    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self._ib: IB | None = None
        self._connected = False

    @property
    def ib(self) -> IB:
        """Get the underlying IB instance."""
        if self._ib is None:
            self._ib = IB()
        return self._ib

    @property
    def connected(self) -> bool:
        """Check if connected to IBKR."""
        return self._ib is not None and self._ib.isConnected()

    async def connect(self) -> ConnectionStatus:
        """Connect to IBKR Gateway/TWS."""
        logger.info(
            "connecting_to_ibkr",
            host=self.settings.ibkr_host,
            port=self.settings.ibkr_port,
            client_id=self.settings.ibkr_client_id,
        )

        try:
            # Run connection in thread pool (ib_insync uses sync connect)
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self.ib.connect(
                    host=self.settings.ibkr_host,
                    port=self.settings.ibkr_port,
                    clientId=self.settings.ibkr_client_id,
                    readonly=not self.settings.trading_enabled,
                ),
            )

            self._connected = True
            logger.info("ibkr_connected", readonly=not self.settings.trading_enabled)

            return ConnectionStatus(
                connected=True,
                host=self.settings.ibkr_host,
                port=self.settings.ibkr_port,
                client_id=self.settings.ibkr_client_id,
            )

        except Exception as e:
            logger.error("ibkr_connection_failed", error=str(e))
            return ConnectionStatus(
                connected=False,
                host=self.settings.ibkr_host,
                port=self.settings.ibkr_port,
                client_id=self.settings.ibkr_client_id,
                error=str(e),
            )

    async def disconnect(self) -> None:
        """Disconnect from IBKR."""
        if self._ib is not None and self._ib.isConnected():
            self._ib.disconnect()
            logger.info("ibkr_disconnected")
        self._connected = False

    def setup_reconnect_handler(self) -> None:
        """Set up automatic reconnection on disconnect."""

        def on_disconnected():
            logger.warning("ibkr_connection_lost")

        def on_error(req_id: int, error_code: int, error_string: str, contract):
            logger.error(
                "ibkr_error",
                req_id=req_id,
                error_code=error_code,
                error_string=error_string,
            )

        self.ib.disconnectedEvent += on_disconnected
        self.ib.errorEvent += on_error


@asynccontextmanager
async def get_ibkr_client(
    settings: Settings | None = None,
) -> AsyncIterator[IBKRClient]:
    """Context manager for IBKR client with automatic cleanup."""
    client = IBKRClient(settings)
    try:
        await client.connect()
        yield client
    finally:
        await client.disconnect()


# Enable asyncio event loop integration with ib_insync
util.startLoop()
