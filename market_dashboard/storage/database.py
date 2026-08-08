"""
SQLite-backed signal store.
Persists detected market structure events (BOS, CHoCH, sweeps, OBs, FVGs)
so the user can review historical detections.
Uses synchronous sqlite3 to keep threading simple.
"""

import json
import logging
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from config import StorageConfig

logger = logging.getLogger(__name__)

_DDL = """
CREATE TABLE IF NOT EXISTS signals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT    NOT NULL,
    symbol      TEXT    NOT NULL,
    timeframe   TEXT    NOT NULL,
    kind        TEXT    NOT NULL,   -- bos | choch | sweep | ob | fvg | liquidity
    direction   TEXT,               -- bullish | bearish | null
    price       REAL,
    extra       TEXT                -- JSON blob for extra fields
);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol);
CREATE INDEX IF NOT EXISTS idx_signals_ts     ON signals(ts DESC);

CREATE TABLE IF NOT EXISTS price_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT    NOT NULL,
    symbol      TEXT    NOT NULL,
    price       REAL    NOT NULL,
    bid         REAL,
    ask         REAL
);
CREATE INDEX IF NOT EXISTS idx_ph_symbol ON price_history(symbol);
"""


class Database:
    """Thread-safe synchronous SQLite store."""

    def __init__(self, cfg: StorageConfig) -> None:
        self._path = cfg.db_path
        self._max_rows = cfg.max_signals_stored
        self._conn: Optional[sqlite3.Connection] = None

    # ── Lifecycle ────────────────────────────────────────────────────────────

    def connect(self) -> None:
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(_DDL)
        self._conn.commit()
        logger.info("Database connected: %s", self._path)

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    # ── Signal logging ────────────────────────────────────────────────────────

    def log_signal(
        self,
        symbol: str,
        timeframe: str,
        kind: str,
        direction: Optional[str] = None,
        price: Optional[float] = None,
        extra: Optional[Dict[str, Any]] = None,
    ) -> None:
        if not self._conn:
            return
        ts = datetime.now(timezone.utc).isoformat()
        extra_json = json.dumps(extra) if extra else None
        try:
            self._conn.execute(
                "INSERT INTO signals (ts, symbol, timeframe, kind, direction, price, extra) VALUES (?,?,?,?,?,?,?)",
                (ts, symbol, timeframe, kind, direction, price, extra_json),
            )
            self._conn.commit()
            self._prune_signals()
        except Exception as exc:
            logger.warning("Failed to log signal: %s", exc)

    def get_recent_signals(
        self,
        symbol: str,
        limit: int = 50,
        kind: Optional[str] = None,
    ) -> List[Dict]:
        if not self._conn:
            return []
        query = "SELECT * FROM signals WHERE symbol=?"
        params: List[Any] = [symbol]
        if kind:
            query += " AND kind=?"
            params.append(kind)
        query += " ORDER BY ts DESC LIMIT ?"
        params.append(limit)
        rows = self._conn.execute(query, params).fetchall()
        return [dict(r) for r in rows]

    # ── Price history ─────────────────────────────────────────────────────────

    def log_price(self, symbol: str, price: float, bid: float, ask: float) -> None:
        if not self._conn:
            return
        ts = datetime.now(timezone.utc).isoformat()
        try:
            self._conn.execute(
                "INSERT INTO price_history (ts, symbol, price, bid, ask) VALUES (?,?,?,?,?)",
                (ts, symbol, price, bid, ask),
            )
            self._conn.commit()
        except Exception as exc:
            logger.warning("Failed to log price: %s", exc)

    # ── Private ───────────────────────────────────────────────────────────────

    def _prune_signals(self) -> None:
        """Keep table within max_rows by deleting oldest rows."""
        count = self._conn.execute("SELECT COUNT(*) FROM signals").fetchone()[0]  # type: ignore[index]
        if count > self._max_rows:
            excess = count - self._max_rows
            self._conn.execute(  # type: ignore[union-attr]
                "DELETE FROM signals WHERE id IN (SELECT id FROM signals ORDER BY ts ASC LIMIT ?)",
                (excess,),
            )
            self._conn.commit()  # type: ignore[union-attr]
