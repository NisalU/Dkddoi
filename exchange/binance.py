"""
Binance Futures exchange connector.
Uses ccxt for REST and a raw WebSocket URL for live price ticks.
"""

import logging
from typing import Dict, List, Optional, Tuple

import ccxt
import pandas as pd

from config import ExchangeConfig
from .base import BaseExchange

logger = logging.getLogger(__name__)


class BinanceExchange(BaseExchange):
    """Binance Futures (USD-M) connector."""

    _SUPPORTED_TF = ["1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "6h", "8h", "12h", "1d", "3d", "1w", "1M"]

    def __init__(self, cfg: ExchangeConfig) -> None:
        self._cfg = cfg
        self._client = self._build_client()
        self._symbols_cache: List[str] = []

    # ── Private ─────────────────────────────────────────────────────────────

    def _build_client(self) -> ccxt.binanceusdm:
        opts: Dict = {
            "enableRateLimit": self._cfg.rate_limit,
            "timeout": self._cfg.timeout,
            "options": {"defaultType": "future"},
        }
        if self._cfg.api_key:
            opts["apiKey"] = self._cfg.api_key
            opts["secret"] = self._cfg.api_secret
        if self._cfg.sandbox:
            opts["sandbox"] = True

        client = ccxt.binanceusdm(opts)
        logger.info("Binance USDM client initialised (sandbox=%s)", self._cfg.sandbox)
        return client

    def _load_markets_once(self) -> None:
        if not self._symbols_cache:
            self._client.load_markets()
            self._symbols_cache = list(self._client.markets.keys())

    # ── BaseExchange implementation ──────────────────────────────────────────

    @property
    def name(self) -> str:
        return "Binance Futures (USD-M)"

    @property
    def supported_timeframes(self) -> List[str]:
        return self._SUPPORTED_TF

    def fetch_ohlcv(
        self,
        symbol: str,
        timeframe: str,
        limit: int = 200,
    ) -> pd.DataFrame:
        try:
            raw = self._client.fetch_ohlcv(symbol, timeframe, limit=limit)
            df = pd.DataFrame(
                raw,
                columns=["timestamp", "open", "high", "low", "close", "volume"],
            )
            df["timestamp"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
            df.set_index("timestamp", inplace=True)
            df = df.astype(float)
            # Drop the last (potentially incomplete) candle to avoid repainting
            if len(df) > 1:
                df = df.iloc[:-1]
            return df
        except ccxt.NetworkError as exc:
            logger.warning("Network error fetching OHLCV %s %s: %s", symbol, timeframe, exc)
            raise
        except ccxt.ExchangeError as exc:
            logger.error("Exchange error fetching OHLCV %s %s: %s", symbol, timeframe, exc)
            raise

    def fetch_ticker(self, symbol: str) -> Dict:
        try:
            return self._client.fetch_ticker(symbol)
        except Exception as exc:
            logger.warning("Failed to fetch ticker for %s: %s", symbol, exc)
            return {}

    def fetch_order_book(self, symbol: str, limit: int = 20) -> Dict:
        try:
            return self._client.fetch_order_book(symbol, limit)
        except Exception as exc:
            logger.warning("Failed to fetch order book for %s: %s", symbol, exc)
            return {"bids": [], "asks": []}

    def get_supported_symbols(self) -> List[str]:
        self._load_markets_once()
        return self._symbols_cache

    def validate_symbol(self, symbol: str) -> bool:
        self._load_markets_once()
        return symbol in self._symbols_cache

    def get_ws_url(self, symbol: str) -> str:
        """Binance Futures combined stream URL for book ticker (best bid/ask + last price)."""
        stream = symbol.replace("/", "").lower() + "@bookTicker"
        return f"wss://fstream.binance.com/ws/{stream}"

    def parse_ws_message(self, raw: dict) -> Optional[Tuple[float, float, float]]:
        """Parse Binance bookTicker message → (mid_price, bid, ask)."""
        try:
            bid = float(raw["b"])
            ask = float(raw["a"])
            mid = (bid + ask) / 2.0
            return mid, bid, ask
        except (KeyError, TypeError, ValueError):
            return None
