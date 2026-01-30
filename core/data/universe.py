"""Trading universe management."""

from dataclasses import dataclass

from core.config import get_settings
from core.utils.logging import get_logger

logger = get_logger(__name__)


@dataclass
class UniverseEntry:
    """An entry in the trading universe."""

    symbol: str
    name: str | None = None
    sector: str | None = None
    weight: float = 1.0  # For equal-weighted universe


class Universe:
    """Manages the trading universe."""

    def __init__(self, symbols: list[str] | None = None) -> None:
        if symbols is None:
            settings = get_settings()
            symbols = settings.universe_list

        self._entries: dict[str, UniverseEntry] = {
            symbol: UniverseEntry(symbol=symbol)
            for symbol in symbols
        }

    @property
    def symbols(self) -> list[str]:
        """Get all symbols in the universe."""
        return list(self._entries.keys())

    @property
    def size(self) -> int:
        """Get universe size."""
        return len(self._entries)

    def contains(self, symbol: str) -> bool:
        """Check if symbol is in universe."""
        return symbol.upper() in self._entries

    def get_entry(self, symbol: str) -> UniverseEntry | None:
        """Get entry for a symbol."""
        return self._entries.get(symbol.upper())

    def add_symbol(
        self,
        symbol: str,
        name: str | None = None,
        sector: str | None = None,
        weight: float = 1.0,
    ) -> None:
        """Add a symbol to the universe."""
        symbol = symbol.upper()
        self._entries[symbol] = UniverseEntry(
            symbol=symbol,
            name=name,
            sector=sector,
            weight=weight,
        )
        logger.info("symbol_added_to_universe", symbol=symbol)

    def remove_symbol(self, symbol: str) -> bool:
        """Remove a symbol from the universe."""
        symbol = symbol.upper()
        if symbol in self._entries:
            del self._entries[symbol]
            logger.info("symbol_removed_from_universe", symbol=symbol)
            return True
        return False

    def get_weights(self) -> dict[str, float]:
        """Get normalized weights for all symbols."""
        total_weight = sum(e.weight for e in self._entries.values())
        if total_weight == 0:
            return {}
        return {
            symbol: entry.weight / total_weight
            for symbol, entry in self._entries.items()
        }


# Default universe instance
_universe: Universe | None = None


def get_universe() -> Universe:
    """Get or create the default universe."""
    global _universe
    if _universe is None:
        _universe = Universe()
    return _universe
