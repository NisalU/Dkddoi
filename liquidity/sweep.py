"""
Liquidity sweep / stop hunt detection.
A sweep occurs when price briefly trades beyond a swing high/low (taking stops)
then reverses and closes back inside the prior range.
"""

from dataclasses import dataclass
from typing import List, Optional

import pandas as pd

from structure.swing import SwingDetector, SwingPoint


@dataclass
class SweepResult:
    kind: str               # "bull_sweep" | "bear_sweep"
    swept_level: float      # price level that was swept
    sweep_bar: pd.Timestamp # bar where the wick went beyond
    close_bar: float        # close of that bar (confirms rejection)
    swing: SwingPoint
    recovery_pct: float     # how much price recovered after the sweep

    def __repr__(self) -> str:
        return f"Sweep({self.kind} of {self.swept_level:.4f} @ {self.sweep_bar})"


class SweepDetector:
    """
    Detects liquidity sweeps:
    - Bear sweep: wick above prior swing HIGH, close BELOW it (bull stops taken)
    - Bull sweep: wick below prior swing LOW, close ABOVE it (bear stops taken)
    """

    def __init__(self, swing_lookback: int = 5, min_recovery_pct: float = 0.02) -> None:
        self._swing = SwingDetector(swing_lookback)
        self._min_recovery = min_recovery_pct / 100.0

    # ── Public ─────────────────────────────────────────────────────────────

    def detect(self, df: pd.DataFrame) -> List[SweepResult]:
        swings = self._swing.detect(df)
        if not swings:
            return []

        results: List[SweepResult] = []
        used = set()

        for swing in swings:
            for bar_i in range(swing.index + 1, len(df)):
                bar = df.iloc[bar_i]
                if swing.index in used:
                    break

                if swing.kind == "high":
                    # Wick above, close below → bear sweep (taking buy-side liquidity)
                    if bar["high"] > swing.price and bar["close"] < swing.price:
                        excess = bar["high"] - swing.price
                        recovery = (bar["high"] - bar["close"]) / bar["high"]
                        if recovery >= self._min_recovery:
                            results.append(SweepResult(
                                kind="bear_sweep",
                                swept_level=swing.price,
                                sweep_bar=df.index[bar_i],
                                close_bar=float(bar["close"]),
                                swing=swing,
                                recovery_pct=round(recovery * 100, 2),
                            ))
                            used.add(swing.index)
                            break

                elif swing.kind == "low":
                    # Wick below, close above → bull sweep (taking sell-side liquidity)
                    if bar["low"] < swing.price and bar["close"] > swing.price:
                        recovery = (bar["close"] - bar["low"]) / bar["close"]
                        if recovery >= self._min_recovery:
                            results.append(SweepResult(
                                kind="bull_sweep",
                                swept_level=swing.price,
                                sweep_bar=df.index[bar_i],
                                close_bar=float(bar["close"]),
                                swing=swing,
                                recovery_pct=round(recovery * 100, 2),
                            ))
                            used.add(swing.index)
                            break

        return results

    def last_sweep(self, df: pd.DataFrame) -> Optional[SweepResult]:
        all_sweeps = self.detect(df)
        return all_sweeps[-1] if all_sweeps else None
