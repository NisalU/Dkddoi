"""
Swing high / low detection using a left-right lookback pivot algorithm.
All detected swings are from CLOSED candles only → no repainting.
"""

from dataclasses import dataclass
from typing import List, Optional

import numpy as np
import pandas as pd


@dataclass
class SwingPoint:
    index: int              # positional index in DataFrame
    timestamp: pd.Timestamp
    price: float
    kind: str               # "high" | "low"

    def __repr__(self) -> str:
        return f"Swing{self.kind.upper()}({self.price:.4f} @ {self.timestamp})"


class SwingDetector:
    """
    Detects pivot highs and lows using a fixed left/right bar lookback.
    A pivot high at bar i requires: high[i] > high[i-n..i-1] and high[i] > high[i+1..i+n]
    Because we need n bars to the right, the last n bars are excluded → no repaint.
    """

    def __init__(self, lookback: int = 5) -> None:
        if lookback < 1:
            raise ValueError("lookback must be >= 1")
        self._lookback = lookback

    # ── Public ────────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[SwingPoint]:
        """Return all swing points from the DataFrame (oldest → newest)."""
        if len(df) < self._lookback * 2 + 1:
            return []

        n = self._lookback
        highs = df["high"].to_numpy()
        lows = df["low"].to_numpy()
        swings: List[SwingPoint] = []

        # Only iterate up to len-n so right side is always confirmed
        for i in range(n, len(df) - n):
            left_h = highs[i - n: i]
            right_h = highs[i + 1: i + n + 1]
            if highs[i] > np.max(left_h) and highs[i] > np.max(right_h):
                swings.append(SwingPoint(
                    index=i,
                    timestamp=df.index[i],
                    price=float(highs[i]),
                    kind="high",
                ))

            left_l = lows[i - n: i]
            right_l = lows[i + 1: i + n + 1]
            if lows[i] < np.min(left_l) and lows[i] < np.min(right_l):
                swings.append(SwingPoint(
                    index=i,
                    timestamp=df.index[i],
                    price=float(lows[i]),
                    kind="low",
                ))

        swings.sort(key=lambda s: s.index)
        return swings

    def recent_highs(self, df: pd.DataFrame, n: int = 5) -> List[SwingPoint]:
        """Return the n most recent confirmed swing highs."""
        return [s for s in self.detect(df) if s.kind == "high"][-n:]

    def recent_lows(self, df: pd.DataFrame, n: int = 5) -> List[SwingPoint]:
        """Return the n most recent confirmed swing lows."""
        return [s for s in self.detect(df) if s.kind == "low"][-n:]

    def last_high(self, df: pd.DataFrame) -> Optional[SwingPoint]:
        h = self.recent_highs(df, 1)
        return h[0] if h else None

    def last_low(self, df: pd.DataFrame) -> Optional[SwingPoint]:
        l = self.recent_lows(df, 1)
        return l[0] if l else None
