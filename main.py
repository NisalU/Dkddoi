"""
Multi-Timeframe Market Structure Dashboard
==========================================
Entry point and analysis orchestrator.

Usage:
    python main.py
    python main.py --symbol ETH/USDT --exchange binance --interval 30
"""

import argparse
import logging
import signal
import sys
import threading
import time
from typing import Any, Dict, List, Optional

from config import (
    AppConfig, ExchangeConfig, DashboardConfig,
    IndicatorConfig, StructureConfig, StorageConfig,
    TIMEFRAMES,
)
from exchange.binance import BinanceExchange
from exchange.websocket import PriceFeed
from data.candles import CandleStore
from structure.swing import SwingDetector
from structure.bos import BOSDetector
from structure.choch import CHoCHDetector
from structure.trend import TrendAnalyzer
from liquidity.zones import LiquidityDetector
from liquidity.sweep import SweepDetector
from smc.orderblock import OrderBlockDetector
from smc.fvg import FVGDetector
from indicators.technical import TechnicalIndicators
from indicators.volume import VolumeAnalyzer
from storage.database import Database
from dashboard.terminal import TerminalDashboard


# ── Logging setup ─────────────────────────────────────────────────────────────

def _setup_logging(cfg: AppConfig) -> None:
    level = getattr(logging, cfg.log_level.upper(), logging.INFO)
    fmt   = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
    logging.basicConfig(
        level=level,
        format=fmt,
        handlers=[
            logging.FileHandler(cfg.log_file),
            # Don't log to stderr — Rich owns the terminal
        ],
    )
    # Quiet noisy libraries
    for lib in ("ccxt", "websockets", "asyncio", "urllib3"):
        logging.getLogger(lib).setLevel(logging.WARNING)


logger = logging.getLogger(__name__)


# ── Analysis engine ────────────────────────────────────────────────────────────

class MarketAnalyzer:
    """
    Runs full multi-timeframe analysis and produces a state dict for the dashboard.
    All analysis uses CLOSED candles only — no repainting.
    """

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self._swing     = SwingDetector(cfg.structure.swing_lookback)
        self._bos       = BOSDetector(cfg.structure.swing_lookback, cfg.structure.bos_lookback)
        self._choch     = CHoCHDetector(cfg.structure.swing_lookback, cfg.structure.choch_lookback)
        self._trend     = TrendAnalyzer(cfg.structure.swing_lookback)
        self._liq       = LiquidityDetector(cfg.structure.swing_lookback, cfg.structure.liquidity_tolerance_pct)
        self._sweep     = SweepDetector(cfg.structure.swing_lookback)
        self._ob        = OrderBlockDetector(cfg.structure.swing_lookback, cfg.structure.ob_lookback)
        self._fvg       = FVGDetector(cfg.structure.fvg_min_pct)
        self._tech      = TechnicalIndicators(cfg.indicators)
        self._vol       = VolumeAnalyzer()

    def analyse_timeframe(self, symbol: str, tf: str, df) -> Dict[str, Any]:
        """Run all modules on a single timeframe's candles."""
        if df is None or df.empty:
            return {}

        result: Dict[str, Any] = {}

        # ── Trend & structure ──────────────────────────────────────────────
        trend_state = self._trend.classify(df)
        last_bos    = self._bos.last_bos(df)
        last_choch  = self._choch.last_choch(df)

        result["trend"] = {
            "direction":       trend_state.direction,
            "swing_structure": self._trend.get_swing_structure(df),
            "hh": trend_state.hh, "hl": trend_state.hl,
            "lh": trend_state.lh, "ll": trend_state.ll,
            "last_high": trend_state.last_high,
            "last_low":  trend_state.last_low,
        }

        result["structure"] = {
            "last_bos":       f"{last_bos.kind}" if last_bos else None,
            "last_choch":     f"{last_choch.kind}" if last_choch else None,
            "liquidity_zones": len(self._liq.detect(df)),
        }

        # ── Indicators ─────────────────────────────────────────────────────
        ind = self._tech.compute(df)
        result["indicators"] = {
            "ema20":              ind.ema20,
            "ema50":              ind.ema50,
            "ema200":             ind.ema200,
            "rsi":                ind.rsi,
            "rsi_zone":           ind.rsi_zone,
            "atr":                ind.atr,
            "atr_pct":            ind.atr_pct,
            "macd":               ind.macd,
            "macd_signal":        ind.macd_signal,
            "macd_hist":          ind.macd_hist,
            "macd_signal_cross":  ind.macd_signal_cross,
            "vwap":               ind.vwap,
            "vwap_dev_pct":       ind.vwap_dev_pct,
            "ema_alignment":      ind.ema_alignment,
            "price_vs_ema20":     ind.price_vs_ema20,
            "price_vs_ema50":     ind.price_vs_ema50,
            "price_vs_ema200":    ind.price_vs_ema200,
        }

        # ── Volume ─────────────────────────────────────────────────────────
        vol = self._vol.compute(df)
        result["volume"] = {
            "current_volume":    vol.current_volume,
            "relative_volume":   vol.relative_volume,
            "volume_spike":      vol.volume_spike,
            "spike_ratio":       vol.spike_ratio,
            "delta":             vol.delta,
            "imbalance_pct":     vol.imbalance_pct,
            "imbalance_side":    vol.imbalance_side,
            "vwap":              vol.vwap,
            "vwap_deviation_pct": vol.vwap_deviation_pct,
            "volume_trend":      vol.volume_trend,
        }

        # ── SMC (OB + FVG) ─────────────────────────────────────────────────
        active_obs = self._ob.active_obs(df)
        nearest_fvg = self._fvg.nearest_fvg(df)
        open_fvgs   = self._fvg.open_fvgs(df)

        last_bull_ob = next((o for o in reversed(active_obs) if o.kind == "bullish"), None)
        last_bear_ob = next((o for o in reversed(active_obs) if o.kind == "bearish"), None)

        result["smc"] = {
            "active_ob":        (last_bull_ob.kind if last_bull_ob else (last_bear_ob.kind if last_bear_ob else None)),
            "bull_ob_level":    last_bull_ob.mid if last_bull_ob else None,
            "bear_ob_level":    last_bear_ob.mid if last_bear_ob else None,
            "ob_count":         len(active_obs),
            "nearest_fvg":      nearest_fvg.kind if nearest_fvg else None,
            "nearest_fvg_dist": nearest_fvg.distance_pct if nearest_fvg else None,
            "open_fvg_count":   len(open_fvgs),
        }

        return result

    def build_full_state(self, symbol: str, candles: CandleStore, ticker: Dict) -> Dict[str, Any]:
        """Build the complete state dict for the dashboard."""
        state: Dict[str, Any] = {"ticker": ticker, "timeframes": {}}

        # Analyse each timeframe
        for tf in TIMEFRAMES:
            df = candles.get(symbol, tf)
            state["timeframes"][tf] = self.analyse_timeframe(symbol, tf, df)

        # ── Consolidated levels (from 1H data) ──────────────────────────────
        df_1h = candles.get(symbol, "1h")
        state["levels"] = self._build_levels(df_1h, ticker)

        return state

    def _build_levels(self, df, ticker: Dict) -> Dict[str, Any]:
        if df is None or df.empty:
            return {}

        current = float(ticker.get("last") or df["close"].iloc[-1])
        swing_pts = self._swing.detect(df)

        # Closest swing highs above price → resistances
        resistances = sorted(
            [s.price for s in swing_pts if s.kind == "high" and s.price > current],
        )[:5]

        # Closest swing lows below price → supports
        supports = sorted(
            [s.price for s in swing_pts if s.kind == "low" and s.price < current],
            reverse=True,
        )[:5]

        # Liquidity zones
        liq_zones_raw = self._liq.detect(df)
        liq_list = [
            {
                "kind":    z.kind,
                "price":   z.price,
                "touches": z.touches,
                "swept":   z.swept,
            }
            for z in liq_zones_raw[:6]
        ]

        # Recent sweeps
        sweeps_raw = self._sweep.detect(df)
        sweep_list = [
            {
                "kind":         s.kind,
                "swept_level":  s.swept_level,
                "recovery_pct": s.recovery_pct,
            }
            for s in sweeps_raw[-3:]
        ]

        # Open FVGs on 1H
        open_fvgs_raw = self._fvg.open_fvgs(df)
        fvg_list = [
            {
                "kind":         f.kind,
                "top":          f.top,
                "bottom":       f.bottom,
                "distance_pct": f.distance_pct,
            }
            for f in open_fvgs_raw[:5]
        ]

        return {
            "supports":       supports,
            "resistances":    resistances,
            "liquidity_zones": liq_list,
            "recent_sweeps":   sweep_list,
            "open_fvgs":       fvg_list,
        }


# ── Main application ────────────────────────────────────────────────────────────

class MarketDashboardApp:
    """
    Top-level application: wires exchange, candles, analyser, WS feed and dashboard together.
    """

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg      = cfg
        self._running  = False

        # Core components
        self._exchange = BinanceExchange(cfg.exchange)
        self._candles  = CandleStore(self._exchange, cfg)
        self._db       = Database(cfg.storage)
        self._analyser = MarketAnalyzer(cfg)
        self._dashboard = TerminalDashboard(cfg)
        self._feed: Optional[PriceFeed] = None

        # Shutdown hook
        signal.signal(signal.SIGINT,  self._shutdown)
        signal.signal(signal.SIGTERM, self._shutdown)

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self) -> None:
        logger.info("Starting Market Structure Dashboard — %s on %s",
                    self._cfg.symbol, self._cfg.exchange.name)

        self._db.connect()
        self._running = True

        # Validate symbol
        if not self._exchange.validate_symbol(self._cfg.symbol):
            print(f"\n[ERROR] Symbol '{self._cfg.symbol}' not found on {self._cfg.exchange.name}.")
            print("Check the symbol format (e.g. BTC/USDT) and try again.\n")
            sys.exit(1)

        # Initial data load (all timeframes) before showing dashboard
        print(f"  Loading candles for {self._cfg.symbol}…")
        for tf in TIMEFRAMES:
            self._candles.get(self._cfg.symbol, tf, force=True)
        print("  Data loaded. Starting dashboard…")
        time.sleep(0.5)

        # Start WebSocket price feed
        self._feed = PriceFeed(
            exchange=self._exchange,
            symbol=self._cfg.symbol,
            cfg=self._cfg.dashboard,
            on_price=self._on_ws_price,
        )
        self._feed.start()

        # Analysis loop in background thread
        self._analysis_thread = threading.Thread(
            target=self._analysis_loop,
            daemon=True,
            name="analysis",
        )
        self._analysis_thread.start()

        # Run dashboard (blocking)
        self._dashboard.run(refresh_interval=0.5)

    def _shutdown(self, *_) -> None:
        self._running = False
        if self._feed:
            self._feed.stop()
        self._dashboard.stop()
        self._db.close()
        logger.info("Dashboard shut down cleanly.")
        sys.exit(0)

    # ── Loops ─────────────────────────────────────────────────────────────────

    def _analysis_loop(self) -> None:
        """Periodically refresh candles and run full analysis."""
        while self._running:
            try:
                self._run_analysis()
            except Exception as exc:
                logger.exception("Analysis loop error: %s", exc)
                self._dashboard.add_alert(f"[ERROR] Analysis: {exc}")
            time.sleep(self._cfg.dashboard.refresh_interval)

    def _run_analysis(self) -> None:
        symbol = self._cfg.symbol
        ticker = self._exchange.fetch_ticker(symbol)
        state  = self._analyser.build_full_state(symbol, self._candles, ticker)
        self._dashboard.update_state(state)

        # Log notable events to DB
        self._log_events(state, symbol)

    def _on_ws_price(self, price: float, bid: float, ask: float) -> None:
        """Called on every WebSocket price tick."""
        self._dashboard.update_ws_price(price, bid, ask)
        # Throttled DB logging (every 60 ticks ≈ every minute on busy pairs)
        if not hasattr(self, "_tick_count"):
            self._tick_count = 0
        self._tick_count += 1
        if self._tick_count % 60 == 0:
            self._db.log_price(self._cfg.symbol, price, bid, ask)

    # ── Event logging ─────────────────────────────────────────────────────────

    def _log_events(self, state: Dict, symbol: str) -> None:
        """Log new market structure events to database and alert log."""
        for tf, tf_data in state.get("timeframes", {}).items():
            struct = tf_data.get("structure", {})
            bos    = struct.get("last_bos")
            choch  = struct.get("last_choch")
            if bos:
                self._db.log_signal(symbol, tf, "bos", direction=bos)
            if choch:
                self._db.log_signal(symbol, tf, "choch", direction=choch)


# ── CLI ────────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(
        description="Multi-Timeframe Market Structure Dashboard",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py
  python main.py --symbol ETH/USDT
  python main.py --symbol BTC/USDT --interval 20
  python main.py --symbol SOL/USDT --exchange binance --market-type future
        """,
    )
    p.add_argument("--symbol",      default=None,    help="Trading pair (e.g. BTC/USDT)")
    p.add_argument("--exchange",    default="binance", choices=["binance"])
    p.add_argument("--market-type", default="future",  choices=["future", "spot"])
    p.add_argument("--interval",    type=float, default=15.0, help="Analysis refresh interval (seconds)")
    p.add_argument("--log-level",   default="INFO", choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    return p.parse_args()


def _prompt_symbol() -> str:
    print("\n" + "═" * 54)
    print("  ◈  Multi-Timeframe Market Structure Dashboard  ◈")
    print("═" * 54)
    print("  Supported exchanges: Binance Futures")
    print("  Symbol format:  BTC/USDT  |  ETH/USDT  |  SOL/USDT")
    print("═" * 54)
    symbol = input("\n  Enter symbol [BTC/USDT]: ").strip().upper() or "BTC/USDT"
    return symbol


def main() -> None:
    args = _parse_args()

    # Interactive symbol prompt if not provided via CLI
    symbol = args.symbol or _prompt_symbol()

    cfg = AppConfig(
        symbol=symbol,
        exchange=ExchangeConfig(
            name=args.exchange,
            market_type=args.market_type,
        ),
        dashboard=DashboardConfig(refresh_interval=args.interval),
        log_level=args.log_level,
    )

    _setup_logging(cfg)
    logger.info("Configuration: %s", cfg)

    app = MarketDashboardApp(cfg)
    app.start()


if __name__ == "__main__":
    main()
