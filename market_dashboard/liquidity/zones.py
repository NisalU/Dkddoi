"""
Liquidity zone detection.
Identifies:
  - Equal highs / equal lows (clustered stops)
  - Liquidity pools (dense areas of prior swing points)
"""

from dataclasses import dataclass, field
from typing import List

import numpy as np
import pandas as pd

from structure.swing import SwingDetector, SwingPoint


@dataclass
class LiquidityZone:
    kind: str               # "equal_high" | "equal_low" | "pool_high" | "pool_low"
    price: float            # representative price of the zone
    price_low: float        # lower bound
    price_high: float       # upper bound
    touches: int            # number of swing points in this cluster
    swept: bool = False     # True if price has already traded through it
    timestamps: List[pd.Timestamp] = field(default_factory=list)

    def __repr__(self) -> str:
        return f"LiqZone({self.kind} @ {self.price:.4f} x{self.touches}{'[SWEPT]' if self.swept else ''})"


class LiquidityDetector:
    """
    Groups swing highs/lows that are within a tolerance band → equal H/L.
    Clusters with 2+ touches are flagged as liquidity zones.
    """

    def __init__(
        self,
        swing_lookback: int = 5,
        tolerance_pct: float = 0.10,   # 0.10 % tolerance
    ) -> None:
        self._swing = SwingDetector(swing_lookback)
        self._tolerance_pct = tolerance_pct / 100.0

    # ── Public ─────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[LiquidityZone]:
        swings = self._swing.detect(df)
        current_price = float(df["close"].iloc[-1])

        highs = [s for s in swings if s.kind == "high"]
        lows  = [s for s in swings if s.kind == "low"]

        zones: List[LiquidityZone] = []
        zones.extend(self._cluster(highs, current_price, "equal_high"))
        zones.extend(self._cluster(lows,  current_price, "equal_low"))
        return zones

    def equal_highs(self, df: pd.DataFrame) -> List[LiquidityZone]:
        return [z for z in self.detect(df) if z.kind == "equal_high"]

    def equal_lows(self, df: pd.DataFrame) -> List[LiquidityZone]:
        return [z for z in self.detect(df) if z.kind == "equal_low"]

    # ── Private ────────────────────────────────────────────────────────────

    def _cluster(
        self,
        points: List[SwingPoint],
        current_price: float,
        kind: str,
    ) -> List[LiquidityZone]:
        """Group swing points within tolerance band into clusters."""
        if not points:
            return []

        prices = np.array([p.price for p in points])
        used = [False] * len(prices)
        clusters: List[LiquidityZone] = []

        for i, pivot in enumerate(points):
            if used[i]:
                continue
            tol = pivot.price * self._tolerance_pct
            mask = np.abs(prices - pivot.price) <= tol
            cluster_pts = [points[j] for j in range(len(points)) if mask[j]]
            for j in range(len(points)):
                if mask[j]:
                    used[j] = True

            if len(cluster_pts) < 2:
                continue

            cluster_prices = [p.price for p in cluster_pts]
            mean_price = float(np.mean(cluster_prices))
            # Swept if current price has already passed the zone
            if kind == "equal_high":
                swept = current_price > mean_price
                price_low = min(cluster_prices)
                price_high = max(cluster_prices)
            else:
                swept = current_price < mean_price
                price_low = min(cluster_prices)
                price_high = max(cluster_prices)

            clusters.append(LiquidityZone(
                kind=kind,
                price=mean_price,
                price_low=price_low,
                price_high=price_high,
                touches=len(cluster_pts),
                swept=swept,
                timestamps=[p.timestamp for p in cluster_pts],
            ))

        return clusters
