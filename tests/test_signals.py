"""Checks on the signal logic that has broken quietly before (or would, silently).

Run:  python tests/test_signals.py     (or pytest, if installed)
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from data import outlook  # noqa: E402
from data.cycle import _phase, realtime_signal  # noqa: E402
from data.fred import monthly_filled  # noqa: E402


def test_monthly_filled_keeps_12m_lookback_across_a_missing_print():
    # Oct-2025 CPI was never published: positional iloc[-13] must still mean 12 months back.
    idx = pd.date_range("2024-11-01", "2025-11-01", freq="MS").drop(pd.Timestamp("2025-10-01"))
    s = pd.Series(np.arange(len(idx), dtype=float), index=idx)
    m = monthly_filled(s)
    assert len(m) == 13 and m.index[-13] == pd.Timestamp("2024-11-01")
    assert m.loc["2025-10-01"] == (m.loc["2025-09-01"] + m.loc["2025-11-01"]) / 2


def _vintages() -> pd.DataFrame:
    """Jan–Jul 2020, each printed the next month at 100+i, then all revised +10 on 2020-09-15.
    Plus a 2019-06 value that first appears in that later vintage (back history)."""
    rows = []
    for i, d in enumerate(pd.date_range("2020-01-01", "2020-07-01", freq="MS")):
        rel = (d + pd.DateOffset(months=1, days=14)).strftime("%Y-%m-%d")
        rows.append((d.strftime("%Y-%m-%d"), 100.0 + i, rel, "2020-09-14"))
        rows.append((d.strftime("%Y-%m-%d"), 110.0 + i, "2020-09-15", "9999-12-31"))
    rows.append(("2019-06-01", 50.0, "2020-09-15", "9999-12-31"))
    return pd.DataFrame(rows, columns=["date", "value", "rs", "re"])


def test_realtime_signal_uses_first_print_and_prior_as_of_that_vintage():
    x = realtime_signal(_vintages(), "chg", 1)
    # Jul's 6m change = first print 106 minus Jan as known on 2020-08-15 (100), not the revised 110.
    assert x.loc["2020-07-01"] == 6.0
    assert pd.Timestamp("2019-06-01") not in x.index   # printed >4m late: not real-time
    assert (realtime_signal(_vintages(), "chg", -1) == -x).all()
    lvl = realtime_signal(_vintages(), "level", 1)
    assert lvl.loc["2020-03-01"] == 102.0            # first print, not the revision


def test_phase_quadrants():
    assert _phase(0.5, 0.1) == "Expansion" and _phase(0.5, -0.1) == "Slowdown"
    assert _phase(-0.5, -0.1) == "Downturn" and _phase(-0.5, 0.1) == "Recovery"


def test_grade_ic_sign_and_size():
    rng = np.random.default_rng(0)
    idx = pd.date_range("2015-01-31", periods=60, freq="ME")
    px = pd.DataFrame(np.cumprod(1 + rng.normal(0, 0.04, (60, 6)), axis=0), index=idx,
                      columns=list("ABCDEF"))
    nxt = px.shift(-1) / px - 1
    perfect = outlook.grade(nxt, px)
    assert perfect["ic"] == 1.0 and perfect["hit"] == 100 and perfect["n"] == 59
    assert outlook.grade(-nxt, px)["ic"] == -1.0
    assert outlook.grade(nxt.iloc[:20], px) is None   # under 24 months: no grade


def test_options_memo_skips_empty_yahoo_responses():
    # A throttled cloud IP gets an empty expiry list, not an error; it must not stick for the TTL.
    from data import options
    options.time.sleep = lambda s: None
    calls = iter([[], [], ["2026-12-19"]])
    fn = lambda: next(calls)
    assert options._cached(("t_exps",), fn) == []           # empty, retried once, still empty
    assert ("t_exps",) not in options._memo
    assert options._cached(("t_exps",), fn) == ["2026-12-19"]
    assert options._cached(("t_exps",), lambda: []) == ["2026-12-19"]  # good value now memoised


def test_publish_keeps_journal_local_and_out_of_seed():
    import sqlite3, tempfile, os
    from scripts.publish_seed import merge, strip_private
    d = tempfile.mkdtemp()
    seed, local, out = (os.path.join(d, f) for f in ("seed.db", "local.db", "out.db"))
    for p in (seed, local):
        c = sqlite3.connect(p)
        c.execute("CREATE TABLE daily_prices (ticker TEXT, date TEXT, close REAL, PRIMARY KEY (ticker, date))")
        c.commit(); c.close()
    c = sqlite3.connect(local)
    c.execute("CREATE TABLE pm_journal (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, date TEXT, regime TEXT, note TEXT)")
    c.execute("INSERT INTO pm_journal (ts, date, regime, note) VALUES ('t', '2026-12-01', 'RISK-ON', 'private')")
    c.commit(); c.close()
    merge(seed, local, out)          # seed already stripped -> local notes must survive in the merged cache copy
    assert sqlite3.connect(out).execute("SELECT note FROM pm_journal").fetchall() == [("private",)]
    strip_private(out)
    assert not sqlite3.connect(out).execute("SELECT name FROM sqlite_master WHERE name='pm_journal'").fetchall()


def test_seed_sync_recopies_on_cloud_never_locally():
    import os, tempfile, time
    from data import db
    d = tempfile.mkdtemp()
    seed, cache = os.path.join(d, "seed.db"), os.path.join(d, "cache", "macro.db")
    saved = db._SEED_PATH, db.DB_PATH, db._STAMP_PATH, db._SYNC
    db._SEED_PATH, db.DB_PATH, db._STAMP_PATH = seed, cache, cache + ".seed"
    try:
        open(seed, "w").write("v1")
        db._SYNC = True
        assert db.sync_seed() and open(cache).read() == "v1"   # first boot restores
        assert not db.sync_seed()                               # unchanged seed: no copy
        time.sleep(0.01); open(seed, "w").write("v2-new")       # git pull lands a new seed
        assert db.sync_seed() and open(cache).read() == "v2-new"
        db._SYNC = False                                        # local: live DB is never overwritten
        open(cache, "w").write("local-live")
        open(seed, "w").write("v3")
        assert not db.sync_seed() and open(cache).read() == "local-live"
    finally:
        db._SEED_PATH, db.DB_PATH, db._STAMP_PATH, db._SYNC = saved


if __name__ == "__main__":
    tests = [f for n, f in sorted(globals().items()) if n.startswith("test_")]
    for f in tests:
        f()
        print("ok ", f.__name__)
    print(f"{len(tests)} passed")
