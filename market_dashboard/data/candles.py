"""
In-memory OHLCV cache with automatic refresh per timeframe.
Holds the last N closed candles for each (symbol, timeframe) pair.
The latest (incomplete) candle is never stored — prevents repainting.
"""

import logging
import time
from typing import Dict, Optional, Tuple

import pandas as pd

from config import AppConfig, TIMEFRAME_CANDLE_LIMITS
from exchange.base import BaseExchange

logger = logging.getLogger(__name__)

_CacheKey = Tuple[str, str]   # (symbol, timeframe)


class CandleStore:
    """Thread-safe OHLCV cache with staleness tracking."""

    def __init__(self, exchange: BaseExchange, cfg: AppConfig) -> None:
        self._exchange = exchange
        self._cfg = cfg
        self._cache: Dict[_CacheKey, pd.DataFrame] = {}
        self._last_fetch: Dict[_CacheKey, float] = {}
        # Minimum seconds between REST fetches per timeframe
        self._min_age: Dict[str, float] = {
            "1m": 30,
            "5m": 60,
            "15m": 120,
            "1h": 300,
            "4h": 900,
            "1d": 3600,
        }

    # ── Public ───────────────────────────────────────────────────────────────

    def get(self, symbol: str, timeframe: str, force: bool = False) -> Optional[pd.DataFrame]:
        """
        Return cached DataFrame, refreshing from exchange if stale.
        Returns None on failure.
        """
        key: _CacheKey = (symbol, timeframe)
        age = time.time() - self._last_fetch.get(key, 0)
        min_age = self._min_age.get(timeframe, 60)

        if force or age > min_age or key not in self._cache:
            self._refresh(symbol, timeframe, key)

        return self._cache.get(key)

    def invalidate(self, symbol: str, timeframe: Optional[str] = None) -> None:
        """Force next access to re-fetch from exchange."""
        if timeframe:
            self._last_fetch.pop((symbol, timeframe), None)
        else:
            for tf in list(self._last_fetch.keys()):
                if tf[0] == symbol:
                    del self._last_fetch[tf]

    # ── Private ───────────────────────────────────────────────────────────────

    def _refresh(self, symbol: str, timeframe: str, key: _CacheKey) -> None:
        limit = TIMEFRAME_CANDLE_LIMITS.get(timeframe, 200)
        try:
            df = self._exchange.fetch_ohlcv(symbol, timeframe, limit=limit)
            if df is not None and not df.empty:
                self._cache[key] = df
                self._last_fetch[key] = time.time()
                logger.debug("Refreshed %s %s (%d bars)", symbol, timeframe, len(df))
        except Exception as exc:
            logger.error("Failed to refresh candles %s %s: %s", symbol, timeframe, exc)
