"""
Abstract base class for exchange connectors.
New exchanges implement this interface so the rest of the app stays exchange-agnostic.
"""

from abc import ABC, abstractmethod
from typing import Dict, List, Optional, Tuple
import pandas as pd


class BaseExchange(ABC):
    """Exchange abstraction layer."""

    # ── Core data fetching ──────────────────────────────────────────────────

    @abstractmethod
    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 200,
    ) -> pd.DataFrame:
        """Return OHLCV DataFrame with columns [open, high, low, close, volume]
        and a DatetimeIndex (UTC).  Oldest bar first."""
        ...

    @abstractmethod
    def fetch_ticker(self, symbol: str) -> Dict:
        """Return dict with at least: last, bid, ask, change, percentage, quoteVolume."""
        ...

    @abstractmethod
    def fetch_order_book(self, symbol: str, limit: int = 20) -> Dict:
        """Return dict with 'bids' and 'asks' lists of [price, amount]."""
        ...

    # ── Symbol utilities ────────────────────────────────────────────────────

    @abstractmethod
    def get_supported_symbols(self) -> List[str]:
        """Return list of tradeable symbols on this exchange."""
        ...

    @abstractmethod
    def validate_symbol(self, symbol: str) -> bool:
        """Return True if symbol is tradeable."""
        ...

    # ── WebSocket ───────────────────────────────────────────────────────────

    @abstractmethod
    def get_ws_url(self, symbol: str) -> str:
        """Return the WebSocket URL for live price updates."""
        ...

    @abstractmethod
    def parse_ws_message(self, raw: dict) -> Optional[Tuple[float, float, float]]:
        """Parse a raw WS message.
        Returns (price, bid, ask) or None if not a price update."""
        ...

    # ── Exchange info ────────────────────────────────────────────────────────

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable exchange name."""
        ...

    @property
    @abstractmethod
    def supported_timeframes(self) -> List[str]:
        """Timeframes this exchange supports."""
        ...
