"""
Trend classification via swing-point sequencing.
Identifies Higher Highs, Higher Lows, Lower Highs, Lower Lows
and derives the prevailing structural trend.
"""

from dataclasses import dataclass, field
from typing import List, Optional

import pandas as pd

from .swing import SwingDetector, SwingPoint


@dataclass
class TrendState:
    direction: str              # "bullish" | "bearish" | "ranging" | "undefined"
    hh: bool = False            # last swing high was higher than previous
    hl: bool = False            # last swing low was higher than previous
    lh: bool = False            # last swing high was lower than previous
    ll: bool = False            # last swing low was lower than previous
    last_high: Optional[float] = None
    last_low: Optional[float] = None
    swing_sequence: List[str] = field(default_factory=list)   # recent HH/HL/LH/LL

    def __repr__(self) -> str:
        seq = " ".join(self.swing_sequence[-4:])
        return f"Trend({self.direction} | {seq})"


class TrendAnalyzer:
    """Classify trend by comparing consecutive confirmed swing points."""

    def __init__(self, lookback: int = 5) -> None:
        self._swing = SwingDetector(lookback)

    # ── Public ────────────────────────────────────────────────────────────

    def classify(self, df: pd.DataFrame) -> TrendState:
        swings = self._swing.detect(df)
        if len(swings) < 4:
            return TrendState(direction="undefined")

        highs = [s for s in swings if s.kind == "high"]
        lows  = [s for s in swings if s.kind == "low"]

        if len(highs) < 2 or len(lows) < 2:
            return TrendState(direction="undefined")

        # Compare last two swing highs and lows
        last_h, prev_h = highs[-1], highs[-2]
        last_l, prev_l = lows[-1],  lows[-2]

        hh = last_h.price > prev_h.price
        hl = last_l.price > prev_l.price
        lh = last_h.price < prev_h.price
        ll = last_l.price < prev_l.price

        # Build sequence label list
        seq: List[str] = []
        for i in range(1, min(5, len(highs))):
            seq.append("HH" if highs[-i].price > highs[-(i + 1)].price else "LH")
        for i in range(1, min(5, len(lows))):
            seq.append("HL" if lows[-i].price > lows[-(i + 1)].price else "LL")

        # Determine direction
        if hh and hl:
            direction = "bullish"
        elif lh and ll:
            direction = "bearish"
        elif hh and ll or lh and hl:
            direction = "ranging"
        else:
            direction = "ranging"

        return TrendState(
            direction=direction,
            hh=hh, hl=hl, lh=lh, ll=ll,
            last_high=last_h.price,
            last_low=last_l.price,
            swing_sequence=seq,
        )

    def get_swing_structure(self, df: pd.DataFrame) -> str:
        """Return a compact human-readable structure string."""
        state = self.classify(df)
        if state.direction == "bullish":
            return f"Bullish (HH+HL)"
        elif state.direction == "bearish":
            return f"Bearish (LH+LL)"
        elif state.direction == "ranging":
            return "Ranging"
        return "Undefined"
