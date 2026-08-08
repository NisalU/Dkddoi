"""
Configuration for Multi-Timeframe Market Structure Dashboard.
All settings are centralised here — no hardcoded values in other modules.
"""

from dataclasses import dataclass, field
from typing import List, Optional
import os
from dotenv import load_dotenv

load_dotenv()

# ──────────────────────────────────────────────
# Timeframe definitions
# ──────────────────────────────────────────────
TIMEFRAMES: List[str] = ["1m", "5m", "15m", "1h", "4h", "1d"]

TIMEFRAME_LABELS: dict = {
    "1m":  "1 Minute",
    "5m":  "5 Minute",
    "15m": "15 Minute",
    "1h":  "1 Hour",
    "4h":  "4 Hour",
    "1d":  "Daily",
}

# Candles to fetch per timeframe
TIMEFRAME_CANDLE_LIMITS: dict = {
    "1m":  200,
    "5m":  200,
    "15m": 200,
    "1h":  300,
    "4h":  300,
    "1d":  365,
}


@dataclass
class ExchangeConfig:
    name: str = "binance"
    market_type: str = "future"          # "future" | "spot"
    api_key: str = field(default_factory=lambda: os.getenv("API_KEY", ""))
    api_secret: str = field(default_factory=lambda: os.getenv("API_SECRET", ""))
    sandbox: bool = False
    timeout: int = 30_000                # ms
    rate_limit: bool = True


@dataclass
class DashboardConfig:
    refresh_interval: float = 15.0      # seconds between full refreshes
    ws_reconnect_delay: float = 5.0     # seconds before WS reconnect
    max_log_lines: int = 50
    date_fmt: str = "%Y-%m-%d %H:%M:%S"


@dataclass
class IndicatorConfig:
    ema_fast: int = 20
    ema_mid: int = 50
    ema_slow: int = 200
    rsi_period: int = 14
    atr_period: int = 14
    macd_fast: int = 12
    macd_slow: int = 26
    macd_signal: int = 9
    vwap_anchor: str = "D"              # D = daily reset


@dataclass
class StructureConfig:
    swing_lookback: int = 5             # bars left/right for pivot detection
    bos_lookback: int = 20              # bars to look back for BOS
    choch_lookback: int = 30
    fvg_min_pct: float = 0.05          # minimum gap size as % of price
    ob_lookback: int = 50
    liquidity_tolerance_pct: float = 0.1  # % tolerance for equal H/L detection


@dataclass
class StorageConfig:
    db_path: str = "market_dashboard.db"
    max_signals_stored: int = 10_000


@dataclass
class AppConfig:
    symbol: str = "BTC/USDT"
    exchange: ExchangeConfig = field(default_factory=ExchangeConfig)
    dashboard: DashboardConfig = field(default_factory=DashboardConfig)
    indicators: IndicatorConfig = field(default_factory=IndicatorConfig)
    structure: StructureConfig = field(default_factory=StructureConfig)
    storage: StorageConfig = field(default_factory=StorageConfig)
    log_level: str = "INFO"
    log_file: str = "market_dashboard.log"
