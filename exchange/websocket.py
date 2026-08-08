"""
Async WebSocket price feed.
Runs in a background thread; drops price updates into a thread-safe queue.
"""

import asyncio
import json
import logging
import queue
import threading
import time
from typing import Callable, Optional

import websockets

from config import DashboardConfig
from .base import BaseExchange

logger = logging.getLogger(__name__)


class PriceFeed:
    """
    Manages a live WebSocket connection to the exchange.
    Parsed price tuples (price, bid, ask) are placed into `self.queue`.
    """

    def __init__(
        self,
        exchange: BaseExchange,
        symbol: str,
        cfg: DashboardConfig,
        on_price: Optional[Callable[[float, float, float], None]] = None,
    ) -> None:
        self._exchange = exchange
        self._symbol = symbol
        self._cfg = cfg
        self._on_price = on_price
        self.queue: queue.Queue = queue.Queue(maxsize=500)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_price: float = 0.0

    # ── Public API ──────────────────────────────────────────────────────────

    def start(self) -> None:
        """Launch the WebSocket listener in a daemon thread."""
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True, name="ws-feed")
        self._thread.start()
        logger.info("WebSocket feed started for %s", self._symbol)

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("WebSocket feed stopped")

    @property
    def last_price(self) -> float:
        return self._last_price

    # ── Internal ────────────────────────────────────────────────────────────

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        while not self._stop_event.is_set():
            try:
                loop.run_until_complete(self._listen())
            except Exception as exc:
                logger.warning("WS loop error: %s — reconnecting in %.0fs", exc, self._cfg.ws_reconnect_delay)
                time.sleep(self._cfg.ws_reconnect_delay)
        loop.close()

    async def _listen(self) -> None:
        url = self._exchange.get_ws_url(self._symbol)
        logger.debug("Connecting WebSocket: %s", url)
        async with websockets.connect(url, ping_interval=20, ping_timeout=10) as ws:
            while not self._stop_event.is_set():
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=30)
                    msg = json.loads(raw)
                    result = self._exchange.parse_ws_message(msg)
                    if result:
                        price, bid, ask = result
                        self._last_price = price
                        # Non-blocking put; drop message if queue full
                        try:
                            self.queue.put_nowait((price, bid, ask))
                        except queue.Full:
                            pass
                        if self._on_price:
                            self._on_price(price, bid, ask)
                except asyncio.TimeoutError:
                    logger.debug("WS recv timeout — still alive")
                    continue
