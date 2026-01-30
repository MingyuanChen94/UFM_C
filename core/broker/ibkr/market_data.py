"""Market data subscriptions from IBKR."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Callable

from ib_insync import Stock, Ticker

from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.client import IBKRClient

logger = get_logger(__name__)


@dataclass
class Quote:
    """A market quote."""

    symbol: str
    timestamp: datetime
    bid: Decimal | None
    ask: Decimal | None
    last: Decimal | None
    volume: int
    bid_size: int
    ask_size: int

    @property
    def mid(self) -> Decimal | None:
        """Calculate mid price."""
        if self.bid is not None and self.ask is not None:
            return (self.bid + self.ask) / 2
        return self.last

    @property
    def spread(self) -> Decimal | None:
        """Calculate bid-ask spread."""
        if self.bid is not None and self.ask is not None:
            return self.ask - self.bid
        return None


QuoteCallback = Callable[[Quote], None]


class MarketDataManager:
    """Manages market data subscriptions."""

    def __init__(self, client: IBKRClient) -> None:
        self._client = client
        self._subscriptions: dict[str, Ticker] = {}
        self._callbacks: dict[str, list[QuoteCallback]] = {}

    @property
    def subscribed_symbols(self) -> list[str]:
        """Get list of subscribed symbols."""
        return list(self._subscriptions.keys())

    async def subscribe(
        self,
        symbol: str,
        callback: QuoteCallback | None = None,
    ) -> Ticker | None:
        """Subscribe to market data for a symbol."""
        if not self._client.connected:
            logger.error("cannot_subscribe_not_connected", symbol=symbol)
            return None

        if symbol in self._subscriptions:
            logger.debug("already_subscribed", symbol=symbol)
            if callback:
                self._add_callback(symbol, callback)
            return self._subscriptions[symbol]

        try:
            # Create stock contract
            contract = Stock(symbol, "SMART", "USD")

            # Qualify contract to get full details
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self._client.ib.qualifyContracts(contract),
            )

            # Request market data
            ticker = self._client.ib.reqMktData(contract, "", False, False)

            # Set up update handler
            def on_update(ticker: Ticker):
                self._handle_ticker_update(symbol, ticker)

            ticker.updateEvent += on_update

            self._subscriptions[symbol] = ticker

            if callback:
                self._add_callback(symbol, callback)

            logger.info("subscribed_to_market_data", symbol=symbol)
            return ticker

        except Exception as e:
            logger.error("subscription_failed", symbol=symbol, error=str(e))
            return None

    def _add_callback(self, symbol: str, callback: QuoteCallback) -> None:
        """Add a callback for a symbol."""
        if symbol not in self._callbacks:
            self._callbacks[symbol] = []
        self._callbacks[symbol].append(callback)

    def _safe_int(self, value) -> int:
        """Safely convert value to int, handling NaN and None."""
        import math
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return 0
        return int(value)

    def _safe_decimal(self, value) -> Decimal | None:
        """Safely convert value to Decimal, handling NaN and None."""
        import math
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return None
        return Decimal(str(value))

    def _handle_ticker_update(self, symbol: str, ticker: Ticker) -> None:
        """Handle ticker update and notify callbacks."""
        quote = Quote(
            symbol=symbol,
            timestamp=datetime.utcnow(),
            bid=self._safe_decimal(ticker.bid),
            ask=self._safe_decimal(ticker.ask),
            last=self._safe_decimal(ticker.last),
            volume=self._safe_int(ticker.volume),
            bid_size=self._safe_int(ticker.bidSize),
            ask_size=self._safe_int(ticker.askSize),
        )

        for callback in self._callbacks.get(symbol, []):
            try:
                callback(quote)
            except Exception as e:
                logger.error("callback_error", symbol=symbol, error=str(e))

    async def unsubscribe(self, symbol: str) -> None:
        """Unsubscribe from market data for a symbol."""
        if symbol not in self._subscriptions:
            return

        ticker = self._subscriptions.pop(symbol)
        self._callbacks.pop(symbol, None)

        try:
            self._client.ib.cancelMktData(ticker.contract)
            logger.info("unsubscribed_from_market_data", symbol=symbol)
        except Exception as e:
            logger.error("unsubscribe_failed", symbol=symbol, error=str(e))

    async def unsubscribe_all(self) -> None:
        """Unsubscribe from all market data."""
        symbols = list(self._subscriptions.keys())
        for symbol in symbols:
            await self.unsubscribe(symbol)

    def get_quote(self, symbol: str) -> Quote | None:
        """Get current quote for a symbol."""
        ticker = self._subscriptions.get(symbol)
        if ticker is None:
            return None

        return Quote(
            symbol=symbol,
            timestamp=datetime.utcnow(),
            bid=self._safe_decimal(ticker.bid),
            ask=self._safe_decimal(ticker.ask),
            last=self._safe_decimal(ticker.last),
            volume=self._safe_int(ticker.volume),
            bid_size=self._safe_int(ticker.bidSize),
            ask_size=self._safe_int(ticker.askSize),
        )

    async def subscribe_universe(
        self,
        symbols: list[str],
        callback: QuoteCallback | None = None,
    ) -> dict[str, Ticker | None]:
        """Subscribe to market data for multiple symbols."""
        results: dict[str, Ticker | None] = {}

        for symbol in symbols:
            results[symbol] = await self.subscribe(symbol, callback)
            # Small delay to avoid overwhelming the API
            await asyncio.sleep(0.1)

        subscribed = sum(1 for t in results.values() if t is not None)
        logger.info(
            "universe_subscribed",
            total=len(symbols),
            subscribed=subscribed,
        )

        return results
