"""
Volume and order-flow analysis.
Calculates: volume spike ratio, relative volume, VWAP deviation,
candle volume imbalance.
"""

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd


@dataclass
class VolumeResult:
    current_volume: float = 0.0
    avg_volume: float = 0.0
    relative_volume: float = 0.0        # current / avg
    volume_spike: bool = False          # relative > threshold
    spike_ratio: float = 0.0
    buy_volume_est: float = 0.0         # estimated using close position in candle
    sell_volume_est: float = 0.0
    delta: float = 0.0                  # buy_vol - sell_vol
    imbalance_pct: float = 0.0          # |delta| / total as %
    imbalance_side: str = "neutral"     # "buy_dominated" | "sell_dominated" | "neutral"
    vwap: Optional[float] = None
    vwap_deviation_pct: Optional[float] = None
    volume_trend: str = "flat"          # "increasing" | "decreasing" | "flat"


class VolumeAnalyzer:
    """
    Analyse volume characteristics of a candle series.
    """

    def __init__(self, avg_period: int = 20, spike_threshold: float = 2.0) -> None:
        self._avg_period = avg_period
        self._spike_threshold = spike_threshold

    def compute(self, df: pd.DataFrame) -> VolumeResult:
        if len(df) < self._avg_period + 1:
            return VolumeResult()

        result = VolumeResult()
        volumes = df["volume"]
        closes  = df["close"]
        highs   = df["high"]
        lows    = df["low"]

        # Current vs average
        result.current_volume = float(volumes.iloc[-1])
        result.avg_volume     = float(volumes.iloc[-(self._avg_period + 1):-1].mean())

        if result.avg_volume > 0:
            result.relative_volume = round(result.current_volume / result.avg_volume, 2)
            result.spike_ratio     = result.relative_volume
            result.volume_spike    = result.relative_volume >= self._spike_threshold

        # Estimated buy/sell volume via close position within candle range
        # buy_pct: how close to the high the candle closed (0 = low, 1 = high)
        candle_range = highs - lows
        close_pos = (closes - lows) / candle_range.replace(0, np.nan)
        latest_pos = float(close_pos.iloc[-1]) if not np.isnan(close_pos.iloc[-1]) else 0.5
        result.buy_volume_est  = round(result.current_volume * latest_pos, 2)
        result.sell_volume_est = round(result.current_volume * (1 - latest_pos), 2)
        result.delta           = round(result.buy_volume_est - result.sell_volume_est, 2)

        if result.current_volume > 0:
            result.imbalance_pct = round(abs(result.delta) / result.current_volume * 100, 1)

        if result.delta > result.current_volume * 0.1:
            result.imbalance_side = "buy_dominated"
        elif result.delta < -result.current_volume * 0.1:
            result.imbalance_side = "sell_dominated"

        # VWAP
        typical = (highs + lows + closes) / 3
        if volumes.sum() > 0:
            result.vwap = round(float((typical * volumes).cumsum().iloc[-1] / volumes.cumsum().iloc[-1]), 4)
            if result.vwap and result.vwap > 0:
                current_price = float(closes.iloc[-1])
                result.vwap_deviation_pct = round((current_price - result.vwap) / result.vwap * 100, 2)

        # Volume trend: compare recent half to older half
        mid = len(volumes) // 2
        older_avg = float(volumes.iloc[:mid].mean())
        recent_avg = float(volumes.iloc[mid:].mean())
        if older_avg > 0:
            ratio = recent_avg / older_avg
            if ratio > 1.15:
                result.volume_trend = "increasing"
            elif ratio < 0.85:
                result.volume_trend = "decreasing"

        return result
