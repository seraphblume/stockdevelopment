"""
SQLite persistence - replaces the Google Sheets split-sheet store.

  candles : OHLC archive per symbol (PK symbol+time, idempotent upserts)
  signals : fired alerts, audit log + same-bar dedupe
  state   : last evaluated action per symbol, for edge-triggered alerting
  regime  : latest FRED macro regime (single row), persisted across restarts

NOTE: the candle archive is for retention/backtesting; live signals recompute
from a fresh provider pull, so trimming the archive never affects calculations.
"""
import os
import sqlite3
from datetime import datetime, timezone
import pandas as pd

DB_PATH = os.path.join(os.path.dirname(__file__), "data", "market.db")


def _conn():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    c = sqlite3.connect(DB_PATH)
    c.execute("PRAGMA journal_mode=WAL;")
    return c


def init_db():
    with _conn() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS candles(
            symbol TEXT, time TEXT, open REAL, high REAL, low REAL,
            close REAL, volume REAL, PRIMARY KEY(symbol, time))""")
        c.execute("""CREATE TABLE IF NOT EXISTS signals(
            symbol TEXT, time TEXT, action TEXT, price REAL, sent_at TEXT,
            PRIMARY KEY(symbol, time, action))""")
        c.execute("""CREATE TABLE IF NOT EXISTS state(
            symbol TEXT PRIMARY KEY, last_action TEXT, last_bar_time TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS regime(
            id INTEGER PRIMARY KEY CHECK(id=1), regime TEXT, yoy REAL,
            jobs_delta REAL, updated_at TEXT)""")


# ---------------------------------------------------------------- candles
def upsert_candles(symbol, df):
    if df is None or df.empty:
        return 0
    rows = [(symbol, t.isoformat(), o, h, l, cl, v)
            for t, o, h, l, cl, v in df[["time", "open", "high", "low", "close", "volume"]]
            .itertuples(index=False, name=None)]
    with _conn() as c:
        c.executemany("INSERT OR REPLACE INTO candles VALUES(?,?,?,?,?,?,?)", rows)
    return len(rows)


def load_candles(symbol, limit=500):
    with _conn() as c:
        df = pd.read_sql_query(
            "SELECT time,open,high,low,close,volume FROM candles "
            "WHERE symbol=? ORDER BY time DESC LIMIT ?", c, params=(symbol, limit))
    df["time"] = pd.to_datetime(df["time"], utc=True)
    return df.sort_values("time").reset_index(drop=True)


def trim_candles(symbol, keep):
    """Keep only the most recent `keep` candles for a symbol. Returns rows removed."""
    with _conn() as c:
        cur = c.execute(
            "DELETE FROM candles WHERE symbol=? AND time NOT IN "
            "(SELECT time FROM candles WHERE symbol=? ORDER BY time DESC LIMIT ?)",
            (symbol, symbol, keep))
        return cur.rowcount


def trim_all(keep, symbols):
    return {s: trim_candles(s, keep) for s in symbols}


# ---------------------------------------------------------------- signals / state
def signal_exists(symbol, time_iso, action):
    with _conn() as c:
        return c.execute("SELECT 1 FROM signals WHERE symbol=? AND time=? AND action=?",
                         (symbol, time_iso, action)).fetchone() is not None


def record_signal(symbol, time_iso, action, price):
    with _conn() as c:
        c.execute("INSERT OR IGNORE INTO signals VALUES(?,?,?,?,?)",
                  (symbol, time_iso, action, price,
                   datetime.now(timezone.utc).isoformat()))


def get_state(symbol):
    with _conn() as c:
        row = c.execute("SELECT last_action FROM state WHERE symbol=?", (symbol,)).fetchone()
        return row[0] if row else None


def set_state(symbol, action, bar_time):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO state VALUES(?,?,?)", (symbol, action, bar_time))


# ---------------------------------------------------------------- regime
def save_regime(d):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO regime VALUES(1,?,?,?,?)",
                  (d.get("regime"), d.get("yoy"), d.get("jobs_delta"),
                   datetime.now(timezone.utc).isoformat()))


def load_regime():
    with _conn() as c:
        row = c.execute(
            "SELECT regime,yoy,jobs_delta,updated_at FROM regime WHERE id=1").fetchone()
    if not row:
        return None
    return {"regime": row[0], "yoy": row[1], "jobs_delta": row[2], "updated_at": row[3]}


def recent_signals(n=8):
    with _conn() as c:
        return c.execute(
            "SELECT symbol,action,price,sent_at FROM signals "
            "ORDER BY sent_at DESC LIMIT ?", (n,)).fetchall()


def last_state(symbol):
    with _conn() as c:
        row = c.execute("SELECT last_action,last_bar_time FROM state WHERE symbol=?",
                        (symbol,)).fetchone()
    return (row[0], row[1]) if row else (None, None)


def candle_count(symbol):
    with _conn() as c:
        return c.execute("SELECT COUNT(*) FROM candles WHERE symbol=?", (symbol,)).fetchone()[0]
