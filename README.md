# Multi-Timeframe Market Structure Dashboard

A professional terminal-based cryptocurrency market structure scanner for Binance Futures.
Displays objective technical analysis across 6 timeframes with no AI or trade execution.

---

## Features

| Module | What it detects |
|---|---|
| **Structure** | Swing H/L, BOS, CHoCH, HH/HL/LH/LL trend |
| **Liquidity** | Equal highs/lows, liquidity pools, sweeps, stop hunts |
| **Order Blocks** | Bullish/bearish OBs, mitigation status, strength score |
| **FVG** | Fair Value Gaps, fill %, distance from price |
| **Indicators** | EMA 20/50/200, RSI, ATR, MACD, VWAP |
| **Volume** | Relative volume, spike detection, delta, imbalance |

All analysis uses **closed candles only** — no repainting.

---

## Installation

### 1. Create a virtual environment (recommended)

```bash
python3 -m venv venv
source venv/bin/activate        # Linux / macOS
venv\Scripts\activate           # Windows
```

### 2. Install dependencies

```bash
cd market_dashboard
pip install -r requirements.txt
```

### 3. (Optional) API keys

Public market data requires no API keys.
Copy `.env.example` to `.env` only if you need private endpoints:

```bash
cp .env.example .env
# Edit .env with your Binance API key and secret
```

---

## Usage

### Interactive mode (prompts for symbol)

```bash
python main.py
```

### CLI arguments

```bash
# BTC/USDT Binance Futures, 15-second refresh
python main.py --symbol BTC/USDT --interval 15

# ETH/USDT with 30-second refresh
python main.py --symbol ETH/USDT --interval 30

# SOL/USDT spot market
python main.py --symbol SOL/USDT --market-type spot

# Debug logging
python main.py --symbol BTC/USDT --log-level DEBUG
```

### All options

| Flag | Default | Description |
|---|---|---|
| `--symbol` | (prompted) | Trading pair, e.g. `BTC/USDT` |
| `--exchange` | `binance` | Exchange name |
| `--market-type` | `future` | `future` or `spot` |
| `--interval` | `15` | Analysis refresh in seconds |
| `--log-level` | `INFO` | `DEBUG` / `INFO` / `WARNING` / `ERROR` |

Press **Ctrl+C** to exit cleanly.

---

## Architecture

```
market_dashboard/
├── main.py              # Entry point & orchestrator
├── config.py            # All configuration dataclasses
├── requirements.txt
├── .env.example
│
├── exchange/
│   ├── base.py          # Abstract exchange interface
│   ├── binance.py       # Binance Futures (USD-M) connector
│   └── websocket.py     # Async WS price feed
│
├── data/
│   └── candles.py       # OHLCV cache with staleness tracking
│
├── structure/
│   ├── swing.py         # Pivot high/low detection (no repaint)
│   ├── bos.py           # Break of Structure
│   ├── choch.py         # Change of Character
│   └── trend.py         # HH/HL/LH/LL classifier
│
├── liquidity/
│   ├── zones.py         # Equal highs/lows, liquidity pools
│   └── sweep.py         # Liquidity sweep / stop hunt
│
├── smc/
│   ├── orderblock.py    # Order block detection & mitigation
│   └── fvg.py           # Fair Value Gap detection & fill tracking
│
├── indicators/
│   ├── technical.py     # EMA, RSI, ATR, MACD, VWAP
│   └── volume.py        # Relative volume, delta, imbalance
│
├── dashboard/
│   └── terminal.py      # Rich terminal UI renderer
│
└── storage/
    └── database.py      # SQLite signal/price history store
```

---

## Adding a New Exchange

1. Create `exchange/my_exchange.py`
2. Subclass `BaseExchange` and implement all abstract methods
3. In `main.py`, add it to the exchange factory

---

## Data Storage

Signal events are stored in `market_dashboard.db` (SQLite).
Query it directly:

```sql
-- Last 20 BOS events on BTC/USDT
SELECT ts, timeframe, kind, direction, price
FROM signals
WHERE symbol='BTC/USDT' AND kind='bos'
ORDER BY ts DESC LIMIT 20;
```

---

## Disclaimer

This tool displays objective market structure information only.
It is **not** financial advice and does **not** execute trades.
