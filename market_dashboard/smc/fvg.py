"""
Fair Value Gap (FVG) / Imbalance detection.
An FVG is a 3-candle pattern where candle[i-1].high < candle[i+1].low (bullish)
or candle[i-1].low > candle[i+1].high (bearish).
"""

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd


@dataclass
class FVG:
    kind: str               # "bullish" | "bearish"
    top: float              # upper boundary of the gap
    bottom: float           # lower boundary of the gap
    timestamp: pd.Timestamp # timestamp of the middle candle (candle[i])
    filled: bool = False    # True if price has traded into the gap
    fill_pct: float = 0.0   # percentage of the gap that has been filled
    distance_pct: float = 0.0  # distance from current price as % of current price

    def __repr__(self) -> str:
        status = f"{self.fill_pct:.0f}% filled" if self.filled else "OPEN"
        return f"FVG({self.kind} {self.bottom:.4f}-{self.top:.4f} [{status}])"

    @property
    def size(self) -> float:
        return self.top - self.bottom

    @property
    def mid(self) -> float:
        return (self.top + self.bottom) / 2.0


class FVGDetector:
    """
    Scans all closed candles for FVGs and tracks fill status.
    """

    def __init__(self, min_gap_pct: float = 0.05) -> None:
        """
        min_gap_pct: minimum gap size as % of the close price to qualify.
        """
        self._min_gap_pct = min_gap_pct / 100.0

    # ── Public ─────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[FVG]:
        if len(df) < 3:
            return []

        current_price = float(df["close"].iloc[-1])
        fvgs: List[FVG] = []

        for i in range(1, len(df) - 1):
            prev  = df.iloc[i - 1]
            curr  = df.iloc[i]
            nxt   = df.iloc[i + 1]

            # Bullish FVG: gap between prev high and next low (price moved up fast)
            if nxt["low"] > prev["high"]:
                gap_size = nxt["low"] - prev["high"]
                if gap_size / curr["close"] >= self._min_gap_pct:
                    fvg = FVG(
                        kind="bullish",
                        top=float(nxt["low"]),
                        bottom=float(prev["high"]),
                        timestamp=df.index[i],
                    )
                    fvg.filled, fvg.fill_pct = self._check_fill(df, i + 1, fvg)
                    fvg.distance_pct = round(abs(current_price - fvg.mid) / current_price * 100, 2)
                    fvgs.append(fvg)

            # Bearish FVG: gap between prev low and next high (price moved down fast)
            elif nxt["high"] < prev["low"]:
                gap_size = prev["low"] - nxt["high"]
                if gap_size / curr["close"] >= self._min_gap_pct:
                    fvg = FVG(
                        kind="bearish",
                        top=float(prev["low"]),
                        bottom=float(nxt["high"]),
                        timestamp=df.index[i],
                    )
                    fvg.filled, fvg.fill_pct = self._check_fill(df, i + 1, fvg)
                    fvg.distance_pct = round(abs(current_price - fvg.mid) / current_price * 100, 2)
                    fvgs.append(fvg)

        return fvgs

    def open_fvgs(self, df: pd.DataFrame) -> List[FVG]:
        return [f for f in self.detect(df) if not f.filled]

    def nearest_fvg(self, df: pd.DataFrame) -> Optional[FVG]:
        open_f = self.open_fvgs(df)
        if not open_f:
            return None
        current = float(df["close"].iloc[-1])
        return min(open_f, key=lambda f: abs(f.mid - current))

    # ── Private ────────────────────────────────────────────────────────────

    def _check_fill(self, df: pd.DataFrame, from_idx: int, fvg: FVG):
        """Check how much of the FVG has been filled by subsequent bars."""
        future = df.iloc[from_idx:]
        if future.empty:
            return False, 0.0

        max_fill = 0.0
        for _, row in future.iterrows():
            if fvg.kind == "bullish":
                # Price returns down into the gap
                if row["low"] <= fvg.top:
                    penetration = fvg.top - max(row["low"], fvg.bottom)
                    fill_pct = penetration / fvg.size if fvg.size > 0 else 0
                    max_fill = max(max_fill, fill_pct)
            else:
                # Price returns up into the gap
                if row["high"] >= fvg.bottom:
                    penetration = min(row["high"], fvg.top) - fvg.bottom
                    fill_pct = penetration / fvg.size if fvg.size > 0 else 0
                    max_fill = max(max_fill, fill_pct)

        filled = max_fill >= 0.5   # 50% fill = considered filled
        return filled, round(max_fill * 100, 1)
