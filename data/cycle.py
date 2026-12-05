"""
Business-cycle indicator board — leading, coincident and lagging.

Conference Board-style grouping (the LEI itself is proprietary, so we build an
equal-weighted analogue from public FRED series). Each indicator becomes a
"signal" — its 6-month change (or level, for the yield curve), signed so that
up = stronger economy — standardised against its own trailing 10 years. Then:

  * diffusion: share of a group's indicators running above their 10y norm;
  * composite: average z of the group (needs >=60% of indicators reporting);
  * cycle clock (OECD CLI method): 3m-smoothed leading composite level (vs its
    10y norm) x its 3m momentum -> Expansion / Slowdown / Downturn / Recovery.
    "Downturn" = below trend and falling, NOT an NBER recession call;
  * lead time: lag (months) maximising corr(leading_t, coincident_t+k).

Caveat: FRED final vintages — revised data, not what was known at the time.
Data live in ``fred_long`` (refreshed by run_macro via macro_risk.refresh_long).
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from data.fred import monthly_filled
from data.macro_risk import long_series

# sid, label, group, transform ("pct" 6m % chg | "diff" 6m chg | "level"), sign
INDICATORS: list[tuple[str, str, str, str, int]] = [
    ("ICSA",          "Initial jobless claims",          "Leading",    "pct",   -1),
    ("PERMIT",        "Building permits",                "Leading",    "pct",   +1),
    ("T10Y3M",        "Yield curve 10Y−3M",              "Leading",    "level", +1),
    ("AWHMAN",        "Avg weekly hours, manufacturing", "Leading",    "diff",  +1),
    ("NEWORDER",      "Core capex orders",               "Leading",    "pct",   +1),
    ("ACOGNO",        "Consumer goods orders",           "Leading",    "pct",   +1),
    ("UMCSENT",       "UMich consumer sentiment",        "Leading",    "diff",  +1),
    ("BAA10Y",        "Baa corporate spread",            "Leading",    "diff",  -1),
    ("^GSPC",         "S&P 500",                         "Leading",    "pct",   +1),
    ("PAYEMS",        "Nonfarm payrolls",                "Coincident", "pct",   +1),
    ("INDPRO",        "Industrial production",           "Coincident", "pct",   +1),
    ("W875RX1",       "Real income ex-transfers",        "Coincident", "pct",   +1),
    ("CMRMTSPL",      "Real mfg & trade sales",          "Coincident", "pct",   +1),
    ("UNRATE",        "Unemployment rate",               "Lagging",    "diff",  -1),
    ("UEMPMEAN",      "Avg unemployment duration",       "Lagging",    "diff",  -1),
    ("BUSLOANS",      "C&I loans",                       "Lagging",    "pct",   +1),
    ("ISRATIO",       "Inventory / sales ratio",         "Lagging",    "diff",  -1),
    ("CUSR0000SASLE", "Core services CPI",               "Lagging",    "pct",   +1),
]
CYCLE_FRED = [i[0] for i in INDICATORS if not i[0].startswith("^")]
GROUPS = ("Leading", "Coincident", "Lagging")
_WIN, _MINP = 120, 60  # trailing 10y z-score window (months), min 5y


def _monthly(sid: str) -> pd.Series:
    if sid.startswith("^"):
        from data import store
        df = store.long_closes(sid)
        s = df.set_index("date")["close"] if not df.empty else pd.Series(dtype=float)
    else:
        s = long_series(sid)
    return monthly_filled(s)


def _signal(m: pd.Series, transform: str, sign: int) -> pd.Series:
    if transform == "pct":
        x = (m / m.shift(6) - 1) * 100
    elif transform == "diff":
        x = m - m.shift(6)
    else:
        x = m
    return sign * x


def _z(x: pd.Series) -> pd.Series:
    r = x.rolling(_WIN, min_periods=_MINP)
    return ((x - r.mean()) / r.std()).clip(-3, 3)


# ── Real-time (ALFRED) signals — what was knowable when each month was first printed.
# Each 6m change is taken INSIDE the vintage that first published the newer month, so
# rebasings (e.g. INDPRO 2017=100) never contaminate a change. Market series aren't
# revised. ponytail: ICSA (weekly) stays on revised data — its monthly real-time mean
# needs a weekly vintage rebuild and its revisions are small; add if it ever matters.
_REALTIME_SKIP = {"T10Y3M", "BAA10Y", "^GSPC", "ICSA"}


def _alfred(sid: str) -> pd.DataFrame:
    """Full revision history: [date, value, rs, re] (ISO strings compare correctly)."""
    import requests
    from data.fred import FRED_BASE, _api_key
    rows, offset = [], 0
    while True:
        r = requests.get(f"{FRED_BASE}/series/observations", timeout=120, params={
            "series_id": sid, "api_key": _api_key(), "file_type": "json", "output_type": 1,
            "realtime_start": "1776-07-04", "realtime_end": "9999-12-31",
            "observation_start": "1950-01-01", "limit": 100000, "offset": offset})
        r.raise_for_status()
        obs = r.json().get("observations", [])
        rows += obs
        if len(obs) < 100000:
            break
        offset += len(obs)
    df = pd.DataFrame(rows, columns=["date", "value", "realtime_start", "realtime_end"])
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df.dropna().rename(columns={"realtime_start": "rs", "realtime_end": "re"})


def realtime_signal(hist: pd.DataFrame, transform: str, sign: int) -> pd.Series:
    """First-release signal per month from a revision history (see _alfred)."""
    if hist.empty:
        return pd.Series(dtype=float)
    first = hist.loc[hist.groupby("date")["rs"].idxmin(), ["date", "value", "rs"]]
    # A series' first vintage also carries its back history (printed years later): only
    # months first released within 4 months of the month itself count as real-time.
    first = first[pd.to_datetime(first["rs"]) <= pd.to_datetime(first["date"]) + pd.DateOffset(months=4)]
    if transform == "level":
        x = first.set_index("date")["value"]
    else:
        first["prior"] = (pd.to_datetime(first["date"]) - pd.DateOffset(months=6)).dt.strftime("%Y-%m-%d")
        m = first.merge(hist, left_on="prior", right_on="date", suffixes=("", "_p"))
        m = m[(m["rs_p"] <= m["rs"]) & (m["rs"] < m["re"])]            # prior value as of that vintage
        m = m.set_index("date")
        x = (m["value"] / m["value_p"] - 1) * 100 if transform == "pct" else m["value"] - m["value_p"]
    x.index = pd.to_datetime(x.index)
    return (sign * x).sort_index()


def _phase(level: float, mom: float) -> str:
    if level >= 0:
        return "Expansion" if mom >= 0 else "Slowdown"
    return "Recovery" if mom >= 0 else "Downturn"


def _composites(z: pd.DataFrame, groups: dict) -> pd.DataFrame:
    out = {}
    for g in GROUPS:
        cols = [c for c in z.columns if groups[c] == g]
        sub = z[cols]
        comp = sub.mean(axis=1).where(sub.notna().sum(axis=1) >= 0.6 * len(cols))
        out[g] = comp
        out[f"{g}_diff"] = ((sub > 0).sum(axis=1) / sub.notna().sum(axis=1) * 100).where(comp.notna())
    return pd.DataFrame(out)


def lead_time(lead: pd.Series, coin: pd.Series, max_lag: int = 18) -> tuple[int, float]:
    d = pd.concat([lead, coin], axis=1).dropna()
    corrs = [d.iloc[:, 0].corr(d.iloc[:, 1].shift(-k)) for k in range(max_lag + 1)]
    k = int(np.nanargmax(corrs))
    return k, round(float(corrs[k]), 2)


def cycle_board(realtime: bool = False) -> dict:
    """Live board. ``realtime=True`` swaps in first-release (ALFRED) signals wherever a
    vintage exists, revised data before that — for backtests; slow (one API pull per series)."""
    groups, z, rows, rt_from = {}, {}, [], {}
    for sid, label, group, tf, sign in INDICATORS:
        m = _monthly(sid)
        if len(m) < _MINP + 6:
            continue
        sig = _signal(m, tf, sign)
        if realtime and sid not in _REALTIME_SKIP:
            try:
                rt = realtime_signal(_alfred(sid), tf, sign)
            except Exception:
                rt = pd.Series(dtype=float)
            if not rt.empty:
                rt_from[sid] = rt.index[0].strftime("%Y-%m")
                sig = rt.combine_first(sig)
        zs = _z(sig)
        groups[sid], z[sid] = group, zs
        zz = zs.dropna()
        if zz.empty:
            continue
        rows.append({"sid": sid, "label": label, "group": group, "z": round(float(zz.iloc[-1]), 2),
                     "z_3m_ago": round(float(zz.iloc[-4]), 2) if len(zz) > 3 else None,
                     "raw": round(float(m.dropna().iloc[-1]), 2),
                     "chg6": round(float(sig.dropna().iloc[-1] * sign), 2), "tf": tf,
                     "as_of": zz.index[-1].strftime("%Y-%m")})
    if not rows:
        return {}
    zdf = pd.DataFrame(z)
    comp = _composites(zdf, groups).dropna(subset=["Leading", "Coincident"], how="all")
    lead = comp["Leading"].dropna().rolling(3).mean()  # smoothing stops monthly whipsaw
    mom = lead - lead.shift(3)
    hist = pd.DataFrame({"level": lead, "mom": mom}).dropna()
    hist["phase"] = [_phase(a, b) for a, b in zip(hist["level"], hist["mom"])]
    out = {"indicators": rows, "history": comp, "clock": hist}
    if realtime:
        out["realtime_from"] = rt_from
    for g in GROUPS:
        s = comp[g].dropna()
        if s.empty:
            continue
        out[g] = {"z": round(float(s.iloc[-1]), 2), "as_of": s.index[-1].strftime("%Y-%m"),
                  "chg_3m": round(float(s.iloc[-1] - s.iloc[-4]), 2) if len(s) > 3 else None,
                  "diffusion": round(float(comp[f"{g}_diff"].loc[s.index[-1]]), 0)}
    if not hist.empty:
        cur = hist.iloc[-1]
        run = (hist["phase"][::-1] != cur["phase"]).cumsum()
        out["phase"] = {"phase": cur["phase"], "level": round(float(cur["level"]), 2),
                        "mom": round(float(cur["mom"]), 2), "as_of": hist.index[-1].strftime("%Y-%m"),
                        "months_in": int((run == 0).sum())}
    rec = long_series("USREC")
    if not rec.empty and not hist.empty:  # how each phase lines up with NBER recessions
        r = rec.resample("MS").max().reindex(hist.index)
        out["nber_by_phase"] = (r.groupby(hist["phase"]).mean() * 100).round(0).to_dict()
        out["phase_share"] = (hist["phase"].value_counts(normalize=True) * 100).round(0).to_dict()
    if "Coincident" in comp:
        k, r = lead_time(comp["Leading"], comp["Coincident"])
        out["lead"] = {"months": k, "corr": r}
    return out


PHASES = ("Recovery", "Expansion", "Slowdown", "Downturn")


def phase_returns(monthly_px: pd.DataFrame, phase: pd.Series, bench: str = "SPY",
                  lag: int = 1) -> dict:
    """Next-month return of each column, grouped by the cycle phase known beforehand.

    ``phase`` is indexed by data month (month-start). Data for month m are published
    during m+1, so the phase is treated as known at the end of month m+``lag`` and
    scored against the return over the month after that — no look-ahead beyond the
    use of revised data. Non-overlapping monthly returns, so t-stats are honest-ish.
    Returns {ticker: {phase: {mean, excess, hit, n, t, vol}}}: means in % per month,
    vol annualised %.
    """
    px = monthly_px.copy()
    px.index = px.index.to_period("M")
    nxt = (px.shift(-1) / px - 1) * 100            # return over month t+1, at row t
    ph = phase.copy()
    ph.index = ph.index.to_period("M") + lag       # row t = phase known at end of t
    df = nxt.join(ph.rename("_phase"), how="inner").dropna(subset=["_phase"])
    out: dict = {}
    for tk in monthly_px.columns:
        out[tk] = {}
        for p, g in df.groupby("_phase"):
            r = g[tk].dropna()
            if len(r) < 6:
                continue
            ex = (r - g[bench].reindex(r.index)).dropna() if bench in g and tk != bench else None
            sd = ex.std() if ex is not None and len(ex) > 1 else np.nan
            out[tk][p] = {"mean": round(float(r.mean()), 2), "hit": round(float((r > 0).mean() * 100)),
                          "n": int(len(r)), "vol": round(float(r.std() * np.sqrt(12)), 1),
                          "excess": round(float(ex.mean()), 2) if ex is not None else None,
                          "t": round(float(ex.mean() / (sd / np.sqrt(len(ex)))), 1)
                          if ex is not None and sd > 0 else None}
    return out


if __name__ == "__main__":
    # realtime_signal: vintage B rebases the series x2; changes must be taken within one vintage.
    ms = pd.date_range("1999-07-01", "2000-02-01", freq="MS").strftime("%Y-%m-%d")
    A = [(d, 100 + i, "2000-02-10", "2000-03-09") for i, d in enumerate(ms[:-1])]   # Jul..Jan, base 1
    B = [(d, 2 * (100 + i), "2000-03-10", "9999-12-31") for i, d in enumerate(ms)]  # Jul..Feb, base 2
    h = pd.DataFrame(A + B, columns=["date", "value", "rs", "re"])
    rs_ = realtime_signal(h, "pct", 1)
    assert abs(rs_["2000-01-01"] - (106 / 100 - 1) * 100) < 1e-9, rs_   # Jan first printed in A
    assert abs(rs_["2000-02-01"] - (214 / 202 - 1) * 100) < 1e-9, rs_   # Feb in B: no x2 jump
    # phase_returns lag: phase of data month m scores the return earned during month m+2.
    mi = pd.date_range("2000-01-31", periods=10, freq="ME")
    pxs = pd.DataFrame({"SPY": 100.0, "A": 100.0}, index=mi)
    pxs.loc[mi[3]:, "A"] = 110.0                   # A jumps +10% during month 3
    phs = pd.Series(["Expansion"] * 10, index=pd.date_range("2000-01-01", periods=10, freq="MS"))
    phs.iloc[1] = "Downturn"                       # known end of month 2 -> scores month 3
    phs.iloc[2:] = "Downturn"
    one = phase_returns(pxs, phs)
    assert one["A"]["Downturn"]["mean"] == round(10 / 7, 2), one   # months 3..9 scored, one is +10%
    assert one["A"]["Downturn"]["excess"] == one["A"]["Downturn"]["mean"]
    phs.iloc[1] = "Expansion"                      # move the jump month's label away
    two = phase_returns(pxs, phs)
    assert "Downturn" in two["A"] and two["A"]["Downturn"]["mean"] == 0.0, two
    # Self-check on synthetic data: phases, and lead_time recovers a known 6m lead.
    assert _phase(1, 1) == "Expansion" and _phase(1, -1) == "Slowdown"
    assert _phase(-1, -1) == "Downturn" and _phase(-1, 1) == "Recovery"
    idx = pd.date_range("1980-01-01", periods=480, freq="MS")
    base = pd.Series(np.sin(np.arange(480 + 6) / 15.0))
    lead = pd.Series(base.iloc[6:].to_numpy(), index=idx)      # leads by 6
    coin = pd.Series(base.iloc[:480].to_numpy(), index=idx)
    k, r = lead_time(lead, coin)
    assert k == 6 and r > 0.99, (k, r)
    m = pd.Series(np.linspace(100, 200, 200), index=pd.date_range("2000-01-01", periods=200, freq="MS"))
    assert abs(_signal(m, "pct", 1).iloc[6] - (m.iloc[6] / m.iloc[0] - 1) * 100) < 1e-9
    print("ok")
