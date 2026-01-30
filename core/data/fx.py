"""FX conversion utilities."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from ib_insync import Forex

from core.config import get_settings
from core.utils.logging import get_logger

if TYPE_CHECKING:
    from core.broker.ibkr.client import IBKRClient

logger = get_logger(__name__)


@dataclass
class FXRate:
    """An FX rate."""

    base_currency: str
    quote_currency: str
    rate: Decimal
    timestamp: datetime


class FXConverter:
    """FX conversion handler with IBKR rate fetching."""

    def __init__(self, client: IBKRClient | None = None) -> None:
        self._client = client
        self._cache: dict[str, FXRate] = {}
        self._cache_ttl_seconds = 60  # Cache rates for 1 minute

    def _get_pair_key(self, base: str, quote: str) -> str:
        """Get cache key for currency pair."""
        return f"{base}/{quote}"

    def _is_cache_valid(self, rate: FXRate) -> bool:
        """Check if cached rate is still valid."""
        age = (datetime.utcnow() - rate.timestamp).total_seconds()
        return age < self._cache_ttl_seconds

    async def get_rate(self, base: str, quote: str) -> FXRate | None:
        """Get FX rate from base to quote currency."""
        if base == quote:
            return FXRate(
                base_currency=base,
                quote_currency=quote,
                rate=Decimal("1.0"),
                timestamp=datetime.utcnow(),
            )

        # Check cache
        key = self._get_pair_key(base, quote)
        if key in self._cache and self._is_cache_valid(self._cache[key]):
            return self._cache[key]

        # Try to fetch from IBKR
        if self._client is not None and self._client.connected:
            rate = await self._fetch_rate_ibkr(base, quote)
            if rate is not None:
                self._cache[key] = rate
                return rate

        # Fallback: check inverse
        inverse_key = self._get_pair_key(quote, base)
        if inverse_key in self._cache and self._is_cache_valid(self._cache[inverse_key]):
            inverse_rate = self._cache[inverse_key]
            rate = FXRate(
                base_currency=base,
                quote_currency=quote,
                rate=Decimal("1") / inverse_rate.rate,
                timestamp=inverse_rate.timestamp,
            )
            self._cache[key] = rate
            return rate

        logger.warning("fx_rate_not_available", base=base, quote=quote)
        return None

    async def _fetch_rate_ibkr(self, base: str, quote: str) -> FXRate | None:
        """Fetch FX rate from IBKR."""
        try:
            # Create forex contract
            pair = f"{base}{quote}"
            contract = Forex(pair)

            # Qualify contract
            await asyncio.get_event_loop().run_in_executor(
                None,
                lambda: self._client.ib.qualifyContracts(contract),
            )

            # Get market data snapshot
            ticker = self._client.ib.reqMktData(contract, "", True, False)

            # Wait briefly for data
            await asyncio.sleep(0.5)

            rate_value = ticker.marketPrice()
            self._client.ib.cancelMktData(contract)

            if rate_value is None or rate_value <= 0:
                return None

            return FXRate(
                base_currency=base,
                quote_currency=quote,
                rate=Decimal(str(rate_value)),
                timestamp=datetime.utcnow(),
            )

        except Exception as e:
            logger.error("fx_fetch_failed", base=base, quote=quote, error=str(e))
            return None

    async def convert(
        self,
        amount: Decimal,
        from_currency: str,
        to_currency: str,
    ) -> Decimal | None:
        """Convert amount from one currency to another."""
        if from_currency == to_currency:
            return amount

        rate = await self.get_rate(from_currency, to_currency)
        if rate is None:
            return None

        return amount * rate.rate

    async def to_base_currency(
        self,
        amount: Decimal,
        from_currency: str,
    ) -> tuple[Decimal, Decimal] | None:
        """Convert amount to base currency (GBP).

        Returns (converted_amount, fx_rate) or None if rate unavailable.
        """
        settings = get_settings()
        base_ccy = settings.account_base_ccy

        if from_currency == base_ccy:
            return (amount, Decimal("1.0"))

        rate = await self.get_rate(from_currency, base_ccy)
        if rate is None:
            return None

        return (amount * rate.rate, rate.rate)

    def set_static_rate(self, base: str, quote: str, rate: Decimal) -> None:
        """Set a static rate (useful for testing or fallback)."""
        key = self._get_pair_key(base, quote)
        self._cache[key] = FXRate(
            base_currency=base,
            quote_currency=quote,
            rate=rate,
            timestamp=datetime.utcnow(),
        )
        logger.info("static_fx_rate_set", base=base, quote=quote, rate=str(rate))


# Global FX converter instance
_fx_converter: FXConverter | None = None


def get_fx_converter(client: IBKRClient | None = None) -> FXConverter:
    """Get or create the global FX converter instance."""
    global _fx_converter
    if _fx_converter is None:
        _fx_converter = FXConverter(client)
    return _fx_converter
