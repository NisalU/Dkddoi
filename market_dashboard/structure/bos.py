"""
Break of Structure (BOS) detection.
BOS = price closes BEYOND a confirmed swing point, continuing the prevailing trend.
"""

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from .swing import SwingDetector, SwingPoint


@dataclass
class BOSResult:
    kind: str               # "bullish" | "bearish"
    broken_level: float     # price of the broken swing point
    broken_at: pd.Timestamp # candle that broke the level
    swing: SwingPoint       # the swing point that was broken
    confirmed: bool = True  # always True here — close-based

    def __repr__(self) -> str:
        return f"BOS({self.kind} break of {self.broken_level:.4f} @ {self.broken_at})"


class BOSDetector:
    """
    Detects BOS on a closed-candle basis.
    Bullish BOS: close > last confirmed swing HIGH.
    Bearish BOS: close < last confirmed swing LOW.
    """

    def __init__(self, lookback: int = 5, history: int = 20) -> None:
        self._swing = SwingDetector(lookback)
        self._history = history   # how many bars of history to scan

    # ── Public ─────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[BOSResult]:
        """Return all BOS events in chronological order."""
        swings = self._swing.detect(df)
        if not swings:
            return []

        closes = df["close"]
        results: List[BOSResult] = []
        used_swing_indices = set()

        # Walk forward from oldest swing
        for swing in swings:
            if swing.index in used_swing_indices:
                continue
            # Scan bars after the swing to see if price broke and closed beyond it
            for bar_i in range(swing.index + 1, len(df)):
                close = closes.iloc[bar_i]
                if swing.kind == "high" and close > swing.price:
                    results.append(BOSResult(
                        kind="bullish",
                        broken_level=swing.price,
                        broken_at=df.index[bar_i],
                        swing=swing,
                    ))
                    used_swing_indices.add(swing.index)
                    break
                elif swing.kind == "low" and close < swing.price:
                    results.append(BOSResult(
                        kind="bearish",
                        broken_level=swing.price,
                        broken_at=df.index[bar_i],
                        swing=swing,
                    ))
                    used_swing_indices.add(swing.index)
                    break

        return results

    def last_bos(self, df: pd.DataFrame) -> Optional[BOSResult]:
        """Return the most recent BOS."""
        all_bos = self.detect(df)
        return all_bos[-1] if all_bos else None

    def recent_bos(self, df: pd.DataFrame, n: int = 3) -> List[BOSResult]:
        return self.detect(df)[-n:]
