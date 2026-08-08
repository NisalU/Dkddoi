"""
Rich-based terminal dashboard.
Renders all multi-timeframe analysis in a structured, colour-coded layout.
Runs its own refresh loop and accepts live price updates from the WS feed.
"""

import logging
import time
import threading
from datetime import datetime, timezone
from typing import Any, Callable, Dict, Optional

from rich.align import Align
from rich.columns import Columns
from rich.console import Console
from rich.layout import Layout
from rich.live import Live
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich import box

from config import AppConfig, TIMEFRAME_LABELS

logger = logging.getLogger(__name__)

# ── Colour palette ────────────────────────────────────────────────────────────
C_BULL   = "bright_green"
C_BEAR   = "bright_red"
C_NEUT   = "bright_yellow"
C_DIM    = "grey62"
C_TITLE  = "bold bright_white"
C_LABEL  = "bright_cyan"
C_PRICE  = "bold bright_white"
C_UP     = "bright_green"
C_DOWN   = "bright_red"
C_PANEL  = "bright_blue"


def _trend_color(direction: Optional[str]) -> str:
    if not direction:
        return C_DIM
    d = direction.lower()
    if "bull" in d:
        return C_BULL
    if "bear" in d:
        return C_BEAR
    return C_NEUT


def _pct_color(pct: Optional[float]) -> str:
    if pct is None:
        return C_DIM
    return C_UP if pct >= 0 else C_DOWN


def _fmt(val: Any, decimals: int = 2, suffix: str = "") -> str:
    if val is None:
        return "[grey62]—[/]"
    if isinstance(val, float):
        return f"{val:,.{decimals}f}{suffix}"
    return str(val)


def _tag(val: Optional[str], true_str: str = "", false_str: str = "") -> Text:
    if val is None:
        return Text("—", style=C_DIM)
    v = val.lower()
    if "bull" in v or "up" in v or "above" in v or "hh" in v or "hl" in v:
        return Text(val.upper(), style=C_BULL)
    if "bear" in v or "down" in v or "below" in v or "lh" in v or "ll" in v:
        return Text(val.upper(), style=C_BEAR)
    if "rang" in v or "neutral" in v or "mixed" in v or "flat" in v:
        return Text(val.upper(), style=C_NEUT)
    return Text(val, style=C_DIM)


class TerminalDashboard:
    """
    Manages the Rich Live display.  Call `update_state()` to push new analysis
    data, and `run()` to start the blocking render loop.
    """

    def __init__(self, cfg: AppConfig) -> None:
        self._cfg = cfg
        self._console = Console()
        self._state: Dict[str, Any] = {}
        self._lock = threading.Lock()
        self._running = False
        self._last_ws_price: Optional[float] = None
        self._last_ws_bid: Optional[float] = None
        self._last_ws_ask: Optional[float] = None
        self._last_refresh: str = "—"
        self._alerts: list = []

    # ── Public API ────────────────────────────────────────────────────────────

    def update_state(self, state: Dict[str, Any]) -> None:
        with self._lock:
            self._state = state
            self._last_refresh = datetime.now(timezone.utc).strftime(self._cfg.dashboard.date_fmt)

    def update_ws_price(self, price: float, bid: float, ask: float) -> None:
        self._last_ws_price = price
        self._last_ws_bid   = bid
        self._last_ws_ask   = ask

    def add_alert(self, message: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%H:%M:%S")
        self._alerts = ([f"[{ts}] {message}"] + self._alerts)[:self._cfg.dashboard.max_log_lines]

    def run(self, refresh_interval: float = 1.0) -> None:
        """Start the blocking Rich Live display loop."""
        self._running = True
        with Live(
            self._build_layout(),
            console=self._console,
            refresh_per_second=1,
            screen=True,
        ) as live:
            while self._running:
                try:
                    live.update(self._build_layout())
                    time.sleep(refresh_interval)
                except KeyboardInterrupt:
                    break
        self._running = False

    def stop(self) -> None:
        self._running = False

    # ── Layout construction ───────────────────────────────────────────────────

    def _build_layout(self) -> Layout:
        with self._lock:
            state = dict(self._state)

        layout = Layout()
        layout.split_column(
            Layout(name="header",   size=5),
            Layout(name="body",     ratio=1),
            Layout(name="footer",   size=7),
        )
        layout["body"].split_row(
            Layout(name="left",  ratio=3),
            Layout(name="right", ratio=2),
        )
        layout["left"].split_column(
            Layout(name="tf_upper", ratio=3),
            Layout(name="tf_lower", ratio=2),
        )
        layout["tf_upper"].split_row(
            Layout(name="tf_1d",  ratio=1),
            Layout(name="tf_4h",  ratio=1),
            Layout(name="tf_1h",  ratio=1),
        )
        layout["tf_lower"].split_row(
            Layout(name="tf_15m", ratio=1),
            Layout(name="tf_5m",  ratio=1),
            Layout(name="tf_1m",  ratio=1),
        )
        layout["right"].split_column(
            Layout(name="price_panel",  size=9),
            Layout(name="levels",       ratio=1),
            Layout(name="indicators",   size=14),
        )

        # ── Sections ─────────────────────────────────────────────────────────
        layout["header"].update(self._render_header(state))

        for tf in ["1d", "4h", "1h", "15m", "5m", "1m"]:
            key = f"tf_{tf}"
            layout[key].update(self._render_tf_panel(state, tf))

        layout["price_panel"].update(self._render_price_panel(state))
        layout["levels"].update(self._render_levels(state))
        layout["indicators"].update(self._render_indicators(state))
        layout["footer"].update(self._render_alerts())
        return layout

    # ── Panel renderers ───────────────────────────────────────────────────────

    def _render_header(self, state: Dict) -> Panel:
        symbol  = self._cfg.symbol
        exchange = self._cfg.exchange.name.upper()
        market   = self._cfg.exchange.market_type.upper()
        title = Text(
            f" ◈  {symbol}  ▸  {exchange} {market}  ◈  Multi-Timeframe Market Structure  ◈ ",
            style="bold bright_white on navy_blue",
            justify="center",
        )
        subtitle = Text(
            f" Refreshed: {self._last_refresh}  │  Interval: {self._cfg.dashboard.refresh_interval}s",
            style="grey62",
            justify="center",
        )
        content = Align.center(Text.assemble(title, "\n", subtitle))
        return Panel(content, style="bold blue", box=box.DOUBLE_EDGE)

    def _render_tf_panel(self, state: Dict, tf: str) -> Panel:
        label = TIMEFRAME_LABELS.get(tf, tf.upper())
        tf_data: Dict = state.get("timeframes", {}).get(tf, {})

        table = Table.grid(padding=(0, 1))
        table.add_column(style=C_LABEL, width=14)
        table.add_column()

        def row(label_: str, val: Any, style: str = "") -> None:
            if isinstance(val, Text):
                table.add_row(label_, val)
            elif isinstance(val, str) and val:
                table.add_row(label_, Text(val, style=style) if style else Text(val))
            else:
                table.add_row(label_, Text(_fmt(val), style=style))

        trend  = tf_data.get("trend", {})
        struct = tf_data.get("structure", {})
        indic  = tf_data.get("indicators", {})
        vol    = tf_data.get("volume", {})
        smc    = tf_data.get("smc", {})

        if tf == "1d":
            row("Trend",     _tag(trend.get("direction")))
            row("Structure", _tag(trend.get("swing_structure")))
            row("Phase",     _tag(trend.get("ema_alignment")))
            row("RSI",       f"{_fmt(indic.get('rsi', None))} [{indic.get('rsi_zone','?')}]")
            row("ATR%",      _fmt(indic.get("atr_pct"), 3, "%"))

        elif tf == "4h":
            row("Trend",     _tag(trend.get("direction")))
            bos = struct.get("last_bos")
            row("BOS",       Text(bos, style=_trend_color(bos)) if bos else Text("—", style=C_DIM))
            choch = struct.get("last_choch")
            row("CHoCH",     Text(choch, style=_trend_color(choch)) if choch else Text("—", style=C_DIM))
            lz = struct.get("liquidity_zones", 0)
            row("Liq Zones", f"{lz} zone(s)")
            ob = smc.get("active_ob")
            row("Order Blk", _tag(ob) if ob else Text("—", style=C_DIM))

        elif tf == "1h":
            row("Trend",     _tag(trend.get("direction")))
            fvg = smc.get("nearest_fvg")
            row("FVG",       Text(fvg, style=_trend_color(fvg)) if fvg else Text("—", style=C_DIM))
            ob = smc.get("active_ob")
            row("Order Blk", _tag(ob) if ob else Text("—", style=C_DIM))
            row("EMA Align", _tag(indic.get("ema_alignment")))
            row("vs EMA200", _tag(indic.get("price_vs_ema200")))

        elif tf == "15m":
            row("Trend",     _tag(trend.get("direction")))
            row("Vol Spike", "YES" if vol.get("volume_spike") else "no",
                style=C_BULL if vol.get("volume_spike") else C_DIM)
            row("Rel Vol",   _fmt(vol.get("relative_volume"), 2, "x"))
            fvg = smc.get("nearest_fvg")
            row("FVG",       Text(fvg, style=_trend_color(fvg)) if fvg else Text("—", style=C_DIM))
            row("VWAP Dev",  _fmt(vol.get("vwap_deviation_pct"), 2, "%"))

        elif tf == "5m":
            row("Trend",     _tag(trend.get("direction")))
            row("BOS",       _tag(struct.get("last_bos")))
            row("CHoCH",     _tag(struct.get("last_choch")))
            row("Delta",     _fmt(vol.get("delta"), 2))
            row("Imbalance", _tag(vol.get("imbalance_side")))

        elif tf == "1m":
            row("Price Act", _tag(trend.get("direction")))
            row("EMA20 pos", _tag(indic.get("price_vs_ema20")))
            row("RSI",       _fmt(indic.get("rsi"), 1))
            row("Vol Trend", _tag(vol.get("volume_trend")))
            row("MACD",      _tag(indic.get("macd_signal_cross")))

        tf_color = {
            "1d": "bold magenta", "4h": "bold blue", "1h": "bold cyan",
            "15m": "bold green", "5m": "bold yellow", "1m": "bold white",
        }.get(tf, "white")

        return Panel(table, title=f"[{tf_color}]{label}[/]", border_style=tf_color, box=box.ROUNDED)

    def _render_price_panel(self, state: Dict) -> Panel:
        ticker = state.get("ticker", {})
        price  = self._last_ws_price or ticker.get("last") or 0
        bid    = self._last_ws_bid   or ticker.get("bid")  or 0
        ask    = self._last_ws_ask   or ticker.get("ask")  or 0
        spread = ask - bid if ask and bid else 0
        change = ticker.get("change", 0) or 0
        pct    = ticker.get("percentage", 0) or 0
        vol24  = ticker.get("quoteVolume", 0) or 0

        pct_style = C_UP if pct >= 0 else C_DOWN
        sign = "▲" if pct >= 0 else "▼"

        table = Table.grid(padding=(0, 1))
        table.add_column(style=C_LABEL, width=12)
        table.add_column()

        def row(lbl: str, val: str, style: str = "") -> None:
            table.add_row(lbl, Text(val, style=style))

        row("Price",    f"${price:>14,.4f}", C_PRICE)
        row("24H Chg",  f"{sign} {abs(change):,.4f}  ({pct:+.2f}%)", pct_style)
        row("Bid",      f"${bid:,.4f}", C_BULL)
        row("Ask",      f"${ask:,.4f}", C_BEAR)
        row("Spread",   f"${spread:,.4f}", C_NEUT)
        row("24H Vol",  f"${vol24:,.0f}")

        return Panel(table, title="[bold bright_white]◈ LIVE PRICE[/]",
                     border_style="bright_white", box=box.ROUNDED)

    def _render_levels(self, state: Dict) -> Panel:
        levels = state.get("levels", {})
        table  = Table.grid(padding=(0, 1))
        table.add_column(style=C_LABEL, width=14)
        table.add_column()

        supports    = levels.get("supports", [])
        resistances = levels.get("resistances", [])
        liq_zones   = levels.get("liquidity_zones", [])
        sweeps      = levels.get("recent_sweeps", [])
        fvgs        = levels.get("open_fvgs", [])

        def row(lbl: str, val: str, style: str = "") -> None:
            table.add_row(lbl, Text(val, style=style))

        # Support levels
        for i, lvl in enumerate(supports[:3], 1):
            row(f"Support {i}", f"${lvl:,.4f}", C_BULL)

        # Resistance levels
        for i, lvl in enumerate(resistances[:3], 1):
            row(f"Resist {i}",  f"${lvl:,.4f}", C_BEAR)

        # Liquidity zones
        if liq_zones:
            table.add_row(Text("─ LIQUIDITY ─", style=C_DIM))
            for z in liq_zones[:4]:
                swept = "[SWEPT]" if z.get("swept") else ""
                kind  = z.get("kind", "")
                color = C_BULL if "low" in kind else C_BEAR
                label = "EqHigh" if "high" in kind else "EqLow "
                row(label, f"${z.get('price', 0):,.4f} x{z.get('touches', 0)} {swept}", color)

        # Open FVGs
        if fvgs:
            table.add_row(Text("─ OPEN FVGs ─", style=C_DIM))
            for fvg in fvgs[:3]:
                kind  = fvg.get("kind", "")
                color = C_BULL if kind == "bullish" else C_BEAR
                row(f"FVG {kind[:4].upper()}", f"${fvg.get('bottom', 0):,.4f}–${fvg.get('top', 0):,.4f} ({fvg.get('distance_pct', 0):.2f}% away)", color)

        # Recent sweeps
        if sweeps:
            table.add_row(Text("─ SWEEPS ─", style=C_DIM))
            for s in sweeps[:2]:
                kind  = s.get("kind", "")
                color = C_BULL if "bull" in kind else C_BEAR
                row("Sweep", f"{kind}  ${s.get('swept_level', 0):,.4f}", color)

        return Panel(table, title="[bold bright_cyan]◈ KEY LEVELS[/]",
                     border_style="cyan", box=box.ROUNDED)

    def _render_indicators(self, state: Dict) -> Panel:
        """Show consolidated indicator snapshot from the 1H timeframe."""
        ind = state.get("timeframes", {}).get("1h", {}).get("indicators", {})

        table = Table.grid(padding=(0, 1))
        table.add_column(style=C_LABEL, width=10)
        table.add_column(width=14)
        table.add_column(style=C_LABEL, width=10)
        table.add_column()

        def pair(l1: str, v1: str, l2: str, v2: str, s1: str = "", s2: str = "") -> None:
            table.add_row(l1, Text(v1, style=s1), l2, Text(v2, style=s2))

        ema20  = _fmt(ind.get("ema20"),  4)
        ema50  = _fmt(ind.get("ema50"),  4)
        ema200 = _fmt(ind.get("ema200"), 4)
        rsi    = _fmt(ind.get("rsi"),    1)
        atr    = _fmt(ind.get("atr"),    4)
        macd   = _fmt(ind.get("macd"),   4)
        sig    = _fmt(ind.get("macd_signal"), 4)
        hist   = _fmt(ind.get("macd_hist"),   4)
        vwap   = _fmt(ind.get("vwap"),   4)
        vdev   = _fmt(ind.get("vwap_dev_pct"), 2, "%") if ind.get("vwap_dev_pct") is not None else "—"

        rsi_style  = C_BULL if ind.get("rsi_zone") == "oversold" else (C_BEAR if ind.get("rsi_zone") == "overbought" else "")
        macd_style = C_BULL if (ind.get("macd_hist") or 0) > 0 else C_BEAR
        vdev_style = C_UP   if (ind.get("vwap_dev_pct") or 0) > 0 else C_DOWN

        pair("EMA 20",  f"${ema20}",  "EMA 50",   f"${ema50}")
        pair("EMA 200", f"${ema200}", "RSI",       rsi, s2=rsi_style)
        pair("ATR",     f"${atr}",    "MACD",      macd, s2=macd_style)
        pair("Signal",  sig,          "Hist",      hist, s2=macd_style)
        pair("VWAP",    f"${vwap}",   "VWAP Dev",  vdev, s2=vdev_style)

        return Panel(table, title="[bold bright_yellow]◈ INDICATORS (1H)[/]",
                     border_style="yellow", box=box.ROUNDED)

    def _render_alerts(self) -> Panel:
        lines = self._alerts[:6] if self._alerts else ["[grey62]No alerts yet[/]"]
        text = Text("\n".join(lines))
        return Panel(text, title="[bold white]◈ EVENT LOG[/]", border_style="white",
                     box=box.ROUNDED)
