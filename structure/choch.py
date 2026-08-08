"""
Change of Character (CHoCH) detection.
CHoCH = price breaks a swing point AGAINST the prevailing trend direction.
Signals a potential reversal, not merely a continuation BOS.
"""

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from .swing import SwingDetector, SwingPoint
from .trend import TrendAnalyzer


@dataclass
class CHoCHResult:
    kind: str               # "bullish_choch" | "bearish_choch"
    broken_level: float
    broken_at: pd.Timestamp
    swing: SwingPoint
    prior_trend: str        # the trend that was disrupted

    def __repr__(self) -> str:
        return f"CHoCH({self.kind} of {self.broken_level:.4f} @ {self.broken_at})"


class CHoCHDetector:
    """
    CHoCH occurs when:
    - In a downtrend, price closes ABOVE a recent swing HIGH   → bullish CHoCH
    - In an uptrend,  price closes BELOW a recent swing LOW    → bearish CHoCH
    """

    def __init__(self, swing_lookback: int = 5, trend_lookback: int = 30) -> None:
        self._swing = SwingDetector(swing_lookback)
        self._trend = TrendAnalyzer(swing_lookback)
        self._lookback = trend_lookback

    # ── Public ─────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[CHoCHResult]:
        if len(df) < self._lookback + 10:
            return []

        swings = self._swing.detect(df)
        closes = df["close"]
        results: List[CHoCHResult] = []
        used = set()

        for swing in swings:
            if swing.index in used:
                continue
            # Determine prevailing trend BEFORE this swing
            lookback_start = max(0, swing.index - self._lookback)
            prior_df = df.iloc[lookback_start: swing.index]
            if len(prior_df) < 10:
                continue
            trend_state = self._trend.classify(prior_df)
            prior_trend = trend_state.direction

            for bar_i in range(swing.index + 1, min(swing.index + 50, len(df))):
                close = closes.iloc[bar_i]
                # Bullish CHoCH: in downtrend, break above swing HIGH
                if prior_trend == "bearish" and swing.kind == "high" and close > swing.price:
                    results.append(CHoCHResult(
                        kind="bullish_choch",
                        broken_level=swing.price,
                        broken_at=df.index[bar_i],
                        swing=swing,
                        prior_trend=prior_trend,
                    ))
                    used.add(swing.index)
                    break
                # Bearish CHoCH: in uptrend, break below swing LOW
                elif prior_trend == "bullish" and swing.kind == "low" and close < swing.price:
                    results.append(CHoCHResult(
                        kind="bearish_choch",
                        broken_level=swing.price,
                        broken_at=df.index[bar_i],
                        swing=swing,
                        prior_trend=prior_trend,
                    ))
                    used.add(swing.index)
                    break

        return results

    def last_choch(self, df: pd.DataFrame) -> Optional[CHoCHResult]:
        all_choch = self.detect(df)
        return all_choch[-1] if all_choch else None
