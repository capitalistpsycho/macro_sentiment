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


def cycle_board() -> dict:
    groups, z, rows = {}, {}, []
    for sid, label, group, tf, sign in INDICATORS:
        m = _monthly(sid)
        if len(m) < _MINP + 6:
            continue
        sig = _signal(m, tf, sign)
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


if __name__ == "__main__":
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
