"""
Technical indicator calculations: EMA, RSI, ATR, MACD, VWAP.
All calculated on closed candles; returns typed dataclass.
"""

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

from config import IndicatorConfig


@dataclass
class IndicatorResult:
    ema20: Optional[float] = None
    ema50: Optional[float] = None
    ema200: Optional[float] = None
    rsi: Optional[float] = None
    atr: Optional[float] = None
    atr_pct: Optional[float] = None      # ATR as % of price
    macd: Optional[float] = None
    macd_signal: Optional[float] = None
    macd_hist: Optional[float] = None
    vwap: Optional[float] = None
    vwap_dev_pct: Optional[float] = None  # % deviation from VWAP

    # Derived signals
    price_vs_ema20: Optional[str] = None  # "above" | "below"
    price_vs_ema50: Optional[str] = None
    price_vs_ema200: Optional[str] = None
    ema_alignment: Optional[str] = None   # "bullish" | "bearish" | "mixed"
    rsi_zone: Optional[str] = None        # "overbought" | "oversold" | "neutral"
    macd_signal_cross: Optional[str] = None  # "bullish_cross" | "bearish_cross" | "none"


class TechnicalIndicators:
    """Compute all indicators from an OHLCV DataFrame."""

    def __init__(self, cfg: IndicatorConfig) -> None:
        self._cfg = cfg

    def compute(self, df: pd.DataFrame) -> IndicatorResult:
        if len(df) < 30:
            return IndicatorResult()

        close = df["close"]
        high  = df["high"]
        low   = df["low"]
        vol   = df["volume"]
        result = IndicatorResult()

        # ── EMAs ─────────────────────────────────────────────────────────────
        result.ema20  = self._ema(close, self._cfg.ema_fast)
        result.ema50  = self._ema(close, self._cfg.ema_mid)
        result.ema200 = self._ema(close, self._cfg.ema_slow)
        current = float(close.iloc[-1])

        if result.ema20:
            result.price_vs_ema20 = "above" if current > result.ema20 else "below"
        if result.ema50:
            result.price_vs_ema50 = "above" if current > result.ema50 else "below"
        if result.ema200:
            result.price_vs_ema200 = "above" if current > result.ema200 else "below"

        if all([result.ema20, result.ema50, result.ema200]):
            if result.ema20 > result.ema50 > result.ema200:  # type: ignore[operator]
                result.ema_alignment = "bullish"
            elif result.ema20 < result.ema50 < result.ema200:  # type: ignore[operator]
                result.ema_alignment = "bearish"
            else:
                result.ema_alignment = "mixed"

        # ── RSI ──────────────────────────────────────────────────────────────
        result.rsi = self._rsi(close, self._cfg.rsi_period)
        if result.rsi is not None:
            if result.rsi >= 70:
                result.rsi_zone = "overbought"
            elif result.rsi <= 30:
                result.rsi_zone = "oversold"
            else:
                result.rsi_zone = "neutral"

        # ── ATR ──────────────────────────────────────────────────────────────
        result.atr = self._atr(high, low, close, self._cfg.atr_period)
        if result.atr and current > 0:
            result.atr_pct = round(result.atr / current * 100, 3)

        # ── MACD ─────────────────────────────────────────────────────────────
        macd_line, signal_line, hist = self._macd(
            close, self._cfg.macd_fast, self._cfg.macd_slow, self._cfg.macd_signal
        )
        result.macd        = macd_line
        result.macd_signal = signal_line
        result.macd_hist   = hist
        if macd_line is not None and signal_line is not None:
            if len(df) >= 2:
                prev_close = df["close"].iloc[-2]
                prev_macd  = self._ema_series(close.iloc[:-1], self._cfg.macd_fast)
                # simple cross check using histogram sign change
                prev_hist = self._macd_hist_prev(close, self._cfg.macd_fast, self._cfg.macd_slow, self._cfg.macd_signal)
                if prev_hist is not None and hist is not None:
                    if prev_hist < 0 and hist >= 0:
                        result.macd_signal_cross = "bullish_cross"
                    elif prev_hist > 0 and hist <= 0:
                        result.macd_signal_cross = "bearish_cross"
                    else:
                        result.macd_signal_cross = "none"

        # ── VWAP ─────────────────────────────────────────────────────────────
        result.vwap = self._vwap(high, low, close, vol)
        if result.vwap and result.vwap > 0 and current > 0:
            result.vwap_dev_pct = round((current - result.vwap) / result.vwap * 100, 2)

        return result

    # ── Static helpers ───────────────────────────────────────────────────────

    @staticmethod
    def _ema(series: pd.Series, period: int) -> Optional[float]:
        if len(series) < period:
            return None
        return float(series.ewm(span=period, adjust=False).mean().iloc[-1])

    @staticmethod
    def _ema_series(series: pd.Series, period: int) -> Optional[float]:
        if len(series) < period:
            return None
        return float(series.ewm(span=period, adjust=False).mean().iloc[-1])

    @staticmethod
    def _rsi(close: pd.Series, period: int) -> Optional[float]:
        if len(close) < period + 1:
            return None
        delta = close.diff()
        gain = delta.clip(lower=0).ewm(com=period - 1, adjust=False).mean()
        loss = (-delta.clip(upper=0)).ewm(com=period - 1, adjust=False).mean()
        rs = gain / loss.replace(0, np.nan)
        rsi = 100 - (100 / (1 + rs))
        return round(float(rsi.iloc[-1]), 2)

    @staticmethod
    def _atr(high: pd.Series, low: pd.Series, close: pd.Series, period: int) -> Optional[float]:
        if len(close) < period + 1:
            return None
        prev_close = close.shift(1)
        tr = pd.concat([
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ], axis=1).max(axis=1)
        atr = tr.ewm(com=period - 1, adjust=False).mean()
        return round(float(atr.iloc[-1]), 4)

    @staticmethod
    def _macd(
        close: pd.Series,
        fast: int,
        slow: int,
        signal: int,
    ):
        if len(close) < slow + signal:
            return None, None, None
        ema_fast = close.ewm(span=fast, adjust=False).mean()
        ema_slow = close.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        hist = macd_line - signal_line
        return (
            round(float(macd_line.iloc[-1]), 4),
            round(float(signal_line.iloc[-1]), 4),
            round(float(hist.iloc[-1]), 4),
        )

    @staticmethod
    def _macd_hist_prev(close: pd.Series, fast: int, slow: int, signal: int) -> Optional[float]:
        if len(close) < slow + signal + 1:
            return None
        close_prev = close.iloc[:-1]
        ema_fast = close_prev.ewm(span=fast, adjust=False).mean()
        ema_slow = close_prev.ewm(span=slow, adjust=False).mean()
        macd_line = ema_fast - ema_slow
        signal_line = macd_line.ewm(span=signal, adjust=False).mean()
        hist = macd_line - signal_line
        return float(hist.iloc[-1])

    @staticmethod
    def _vwap(high: pd.Series, low: pd.Series, close: pd.Series, volume: pd.Series) -> Optional[float]:
        if volume.sum() == 0:
            return None
        typical = (high + low + close) / 3
        vwap = (typical * volume).cumsum() / volume.cumsum()
        return round(float(vwap.iloc[-1]), 4)
