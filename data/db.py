"""
SQLite storage for the Macro Compass (cache/macro.db).

Three tables:
  daily_prices   — full 1-year time series per ticker with rolling metrics
  macro_signals  — one row per refresh: VIX, spreads, trends, risk score, regime
  signal_scores  — one row per refresh: the 7 MacroSignal dimensions + compass score

History accrues one row per calendar date (INSERT OR REPLACE), so the signal
tables double as a time series for the sentiment-trend charts.
"""

from __future__ import annotations

import os
import shutil
import sqlite3
from contextlib import contextmanager

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DB_PATH = os.environ.get("NORTHSTAR_MACRO_DB", os.path.join(_ROOT, "cache", "macro.db"))

# A committed snapshot of macro.db. On an ephemeral host (e.g. Streamlit Cloud)
# the working cache under cache/ starts empty on every boot, so we restore this
# seed once per process to ship history. Refresh it with:
#   cp cache/macro.db data/seed_macro.db && git commit
_SEED_PATH = os.path.join(_ROOT, "data", "seed_macro.db")
_STAMP_PATH = DB_PATH + ".seed"   # which seed the cache was restored from

# Streamlit Cloud pulls new commits in place without wiping cache/, so a seed that
# changes after first boot must be re-copied. Never locally: there cache/macro.db is
# the live DB (journal, local-only rows) and a `git pull` must not overwrite it.
# ponytail: cloud detected by its /mount/src checkout path; MACRO_SEED_SYNC overrides.
_SYNC = os.environ.get("MACRO_SEED_SYNC", "1" if _ROOT.startswith("/mount/src") else "0") == "1"


def _seed_stamp() -> str:
    st = os.stat(_SEED_PATH)
    return f"{st.st_size}:{st.st_mtime_ns}"


def _ensure_db_file(sync: bool = False) -> bool:
    """Restore the committed seed into the cache path if no live DB exists yet, or
    (with sync) if the seed changed since it was restored. True if it copied."""
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    if not os.path.exists(_SEED_PATH):
        return False
    stamp = _seed_stamp()
    if os.path.exists(DB_PATH):
        if not sync:
            return False
        try:
            with open(_STAMP_PATH) as f:
                if f.read() == stamp:
                    return False
        except OSError:
            pass
    try:
        tmp = DB_PATH + ".tmp"
        shutil.copy2(_SEED_PATH, tmp)
        os.replace(tmp, DB_PATH)   # atomic: open connections keep the old file
        with open(_STAMP_PATH, "w") as f:
            f.write(stamp)
        return True
    except Exception:
        return False


def sync_seed() -> bool:
    """Call once per app run; True means the data changed and caches should clear."""
    return _ensure_db_file(sync=_SYNC)


@contextmanager
def get_db():
    _ensure_db_file()
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with get_db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS daily_prices (
            ticker     TEXT NOT NULL,
            date       TEXT NOT NULL,
            close      REAL,
            return_1d  REAL,
            return_5d  REAL,
            return_1m  REAL,
            return_3m  REAL,
            return_6m  REAL,
            return_1y  REAL,
            return_ytd REAL,
            ma20       REAL,
            ma50       REAL,
            ma200      REAL,
            rsi14      REAL,
            vol20d     REAL,
            PRIMARY KEY (ticker, date)
        );
        CREATE INDEX IF NOT EXISTS idx_dp_ticker ON daily_prices(ticker);
        CREATE INDEX IF NOT EXISTS idx_dp_date   ON daily_prices(date);

        CREATE TABLE IF NOT EXISTS macro_signals (
            date                TEXT PRIMARY KEY,
            run_ts              TEXT,
            vix_level           REAL,
            vix_20d_avg         REAL,
            yield_curve_spread  REAL,
            credit_spread_proxy REAL,
            usd_trend           REAL,
            gold_trend          REAL,
            oil_trend           REAL,
            copper_trend        REAL,
            breadth             REAL,
            risk_score          REAL,
            regime              TEXT,
            macro_regime        TEXT,
            growth_score        REAL,
            inflation_score     REAL,
            conviction          REAL
        );

        CREATE TABLE IF NOT EXISTS signal_scores (
            date            TEXT PRIMARY KEY,
            run_ts          TEXT,
            equity_momentum REAL,
            style           REAL,
            regional        REAL,
            yield_curve     REAL,
            credit          REAL,
            commodity       REAL,
            volatility      REAL,
            compass_score   REAL
        );

        CREATE TABLE IF NOT EXISTS fred_series (
            series_id  TEXT NOT NULL,
            date       TEXT NOT NULL,
            value      REAL,
            PRIMARY KEY (series_id, date)
        );
        CREATE INDEX IF NOT EXISTS idx_fred_series ON fred_series(series_id);

        CREATE TABLE IF NOT EXISTS cot_positioning (
            market      TEXT NOT NULL,
            report_date TEXT NOT NULL,
            net         REAL,
            long_pos    REAL,
            short_pos   REAL,
            open_interest REAL,
            PRIMARY KEY (market, report_date)
        );

        -- Max-length close history for a few anchors (wk_regime), kept apart so
        -- daily_prices stays 2y and the metrics pipeline is untouched.
        CREATE TABLE IF NOT EXISTS long_closes (
            ticker     TEXT NOT NULL,
            date       TEXT NOT NULL,
            close      REAL,
            PRIMARY KEY (ticker, date)
        );

        -- Full-history macro series for the long-sample models (recession probit,
        -- growth-at-risk, liquidity, uncertainty). Separate from fred_series so the
        -- existing ~6y percentile reads keep their meaning.
        CREATE TABLE IF NOT EXISTS fred_long (
            series_id  TEXT NOT NULL,
            date       TEXT NOT NULL,
            value      REAL,
            PRIMARY KEY (series_id, date)
        );

        CREATE TABLE IF NOT EXISTS pm_journal (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            ts        TEXT,
            date      TEXT,
            regime    TEXT,
            note      TEXT
        );
        """)
        # Migrations for DBs created before a column existed (e.g. the seed).
        cols = {r[1] for r in c.execute("PRAGMA table_info(daily_prices)").fetchall()}
        if "return_ytd" not in cols:
            c.execute("ALTER TABLE daily_prices ADD COLUMN return_ytd REAL")
        mcols = {r[1] for r in c.execute("PRAGMA table_info(macro_signals)").fetchall()}
        for col in ("growth_score", "inflation_score", "conviction"):
            if col not in mcols:
                c.execute(f"ALTER TABLE macro_signals ADD COLUMN {col} REAL")


# ── Writers ───────────────────────────────────────────────────────────────────

_PRICE_COLS = [
    "ticker", "date", "close", "return_1d", "return_5d", "return_1m",
    "return_3m", "return_6m", "return_1y", "return_ytd", "ma20", "ma50",
    "ma200", "rsi14", "vol20d",
]


def upsert_daily_prices(rows: list[tuple]) -> int:
    """rows: list of tuples matching _PRICE_COLS order."""
    if not rows:
        return 0
    placeholders = ",".join("?" * len(_PRICE_COLS))
    sql = f"INSERT OR REPLACE INTO daily_prices ({','.join(_PRICE_COLS)}) VALUES ({placeholders})"
    with get_db() as c:
        c.executemany(sql, rows)
    return len(rows)


def store_macro_signals(d: dict) -> None:
    cols = ["date", "run_ts", "vix_level", "vix_20d_avg", "yield_curve_spread",
            "credit_spread_proxy", "usd_trend", "gold_trend", "oil_trend",
            "copper_trend", "breadth", "risk_score", "regime", "macro_regime",
            "growth_score", "inflation_score", "conviction"]
    vals = [d.get(k) for k in cols]
    placeholders = ",".join("?" * len(cols))
    with get_db() as c:
        c.execute(f"INSERT OR REPLACE INTO macro_signals ({','.join(cols)}) "
                  f"VALUES ({placeholders})", vals)


def store_signal_scores(d: dict) -> None:
    cols = ["date", "run_ts", "equity_momentum", "style", "regional",
            "yield_curve", "credit", "commodity", "volatility", "compass_score"]
    vals = [d.get(k) for k in cols]
    placeholders = ",".join("?" * len(cols))
    with get_db() as c:
        c.execute(f"INSERT OR REPLACE INTO signal_scores ({','.join(cols)}) "
                  f"VALUES ({placeholders})", vals)


def upsert_long_closes(rows: list[tuple]) -> int:
    """rows: (ticker, date, close)."""
    if not rows:
        return 0
    with get_db() as c:
        c.executemany("INSERT OR REPLACE INTO long_closes (ticker, date, close) "
                      "VALUES (?,?,?)", rows)
    return len(rows)


def upsert_fred_long(rows: list[tuple]) -> int:
    """rows: (series_id, date, value)."""
    if not rows:
        return 0
    with get_db() as c:
        c.executemany("INSERT OR REPLACE INTO fred_long (series_id, date, value) "
                      "VALUES (?,?,?)", rows)
    return len(rows)


def upsert_fred(rows: list[tuple]) -> int:
    """rows: (series_id, date, value)."""
    if not rows:
        return 0
    with get_db() as c:
        c.executemany("INSERT OR REPLACE INTO fred_series (series_id, date, value) "
                      "VALUES (?,?,?)", rows)
    return len(rows)


def upsert_cot(rows: list[tuple]) -> int:
    """rows: (market, report_date, net, long_pos, short_pos, open_interest)."""
    if not rows:
        return 0
    with get_db() as c:
        c.executemany("INSERT OR REPLACE INTO cot_positioning "
                      "(market, report_date, net, long_pos, short_pos, open_interest) "
                      "VALUES (?,?,?,?,?,?)", rows)
    return len(rows)


def add_journal_note(date: str, regime: str, note: str) -> None:
    from datetime import datetime
    with get_db() as c:
        c.execute("INSERT INTO pm_journal (ts, date, regime, note) VALUES (?,?,?,?)",
                  (datetime.now().isoformat(timespec="seconds"), date, regime, note))


def journal_notes(limit: int = 50) -> list[dict]:
    try:
        with get_db() as c:
            rows = c.execute("SELECT id, ts, date, regime, note FROM pm_journal "
                             "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []
