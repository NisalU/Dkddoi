"""
Order Block detection.
An order block is the last opposing candle before an impulsive move that causes a BOS.
Bullish OB: last bearish candle before a bullish BOS.
Bearish OB: last bullish candle before a bearish BOS.
"""

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from structure.bos import BOSDetector, BOSResult


@dataclass
class OrderBlock:
    kind: str               # "bullish" | "bearish"
    ob_open: float
    ob_high: float
    ob_low: float
    ob_close: float
    timestamp: pd.Timestamp
    bos: BOSResult          # the BOS this OB caused
    mitigated: bool = False # True if price returned to the OB
    strength: float = 0.0   # body-size relative to ATR at that bar

    def __repr__(self) -> str:
        tag = "MITIGATED" if self.mitigated else "ACTIVE"
        return f"OB({self.kind} {self.ob_low:.4f}-{self.ob_high:.4f} [{tag}])"

    @property
    def mid(self) -> float:
        return (self.ob_high + self.ob_low) / 2.0

    @property
    def size(self) -> float:
        return self.ob_high - self.ob_low


class OrderBlockDetector:
    """
    For each confirmed BOS, scan backwards to find the last opposing candle.
    Marks OB as mitigated when current price re-enters the OB range.
    """

    def __init__(self, swing_lookback: int = 5, lookback: int = 50) -> None:
        self._bos = BOSDetector(swing_lookback, lookback)

    # ── Public ─────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[OrderBlock]:
        bos_list = self._bos.detect(df)
        current_price = float(df["close"].iloc[-1])
        obs: List[OrderBlock] = []

        for bos in bos_list:
            ob = self._find_ob_for_bos(df, bos)
            if ob is None:
                continue
            # Check mitigation
            ob.mitigated = self._is_mitigated(df, ob, bos)
            # Compute simple strength: OB body / average OB body in window
            ob.strength = self._compute_strength(df, ob)
            obs.append(ob)

        return obs

    def active_obs(self, df: pd.DataFrame) -> List[OrderBlock]:
        return [ob for ob in self.detect(df) if not ob.mitigated]

    def last_bullish_ob(self, df: pd.DataFrame) -> Optional[OrderBlock]:
        active = [ob for ob in self.active_obs(df) if ob.kind == "bullish"]
        return active[-1] if active else None

    def last_bearish_ob(self, df: pd.DataFrame) -> Optional[OrderBlock]:
        active = [ob for ob in self.active_obs(df) if ob.kind == "bearish"]
        return active[-1] if active else None

    # ── Private ────────────────────────────────────────────────────────────

    def _find_ob_for_bos(self, df: pd.DataFrame, bos: BOSResult) -> Optional[OrderBlock]:
        bos_bar_idx = df.index.get_loc(bos.broken_at) if bos.broken_at in df.index else None
        if bos_bar_idx is None:
            return None

        swing_bar_idx = bos.swing.index
        search_range = df.iloc[max(0, swing_bar_idx - 20): swing_bar_idx + 1]

        if bos.kind == "bullish":
            # Find last bearish candle before the bullish BOS swing high
            for i in range(len(search_range) - 1, -1, -1):
                row = search_range.iloc[i]
                if row["close"] < row["open"]:   # bearish candle
                    return OrderBlock(
                        kind="bullish",
                        ob_open=float(row["open"]),
                        ob_high=float(row["high"]),
                        ob_low=float(row["low"]),
                        ob_close=float(row["close"]),
                        timestamp=search_range.index[i],
                        bos=bos,
                    )
        else:  # bearish BOS
            for i in range(len(search_range) - 1, -1, -1):
                row = search_range.iloc[i]
                if row["close"] > row["open"]:   # bullish candle
                    return OrderBlock(
                        kind="bearish",
                        ob_open=float(row["open"]),
                        ob_high=float(row["high"]),
                        ob_low=float(row["low"]),
                        ob_close=float(row["close"]),
                        timestamp=search_range.index[i],
                        bos=bos,
                    )
        return None

    def _is_mitigated(self, df: pd.DataFrame, ob: OrderBlock, bos: BOSResult) -> bool:
        """Mitigated when price re-enters the 50% of the OB body after the BOS."""
        if ob.timestamp not in df.index:
            return False
        ob_idx = df.index.get_loc(ob.timestamp)
        future = df.iloc[ob_idx + 1:]
        mid = ob.mid
        if ob.kind == "bullish":
            return bool((future["low"] <= mid).any())
        else:
            return bool((future["high"] >= mid).any())

    def _compute_strength(self, df: pd.DataFrame, ob: OrderBlock) -> float:
        """OB body size normalised to recent average body size (0–1 scale)."""
        ob_body = abs(ob.ob_close - ob.ob_open)
        recent = df.iloc[-30:]
        avg_body = (recent["close"] - recent["open"]).abs().mean()
        if avg_body == 0:
            return 0.0
        return round(min(ob_body / avg_body, 3.0) / 3.0, 2)
