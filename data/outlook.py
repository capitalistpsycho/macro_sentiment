"""
Outlook grid — forward-looking cross-sectional signals per bucket, graded honestly.

Within each group (asset classes, sectors, styles, regions) every bucket gets:
  * trend  — 12-1m time-series momentum (Moskowitz, Ooi & Pedersen 2012);
  * value  — 5y reversal, minus the 60m return (De Bondt & Thaler; Asness, Moskowitz &
             Pedersen 2013 use it as the cross-asset value proxy);
  * cycle  — the bucket's average excess vs SPY in the cycle phase known today, from
             an EXPANDING window of past months only (no look-ahead);
  * composite — equal-weight average of the cross-sectional z-scores (no fitted
             weights: the combination puzzle says fitted ones rarely beat 1/N OOS).

Grading: each month, Spearman rank IC between the signal and next-month return
across the group's buckets; mean IC, its t-stat over non-overlapping months, and
the hit rate (% of months IC > 0). The signal definitions are textbook, not tuned
here, so the whole history is out-of-sample for them, apart from revised cycle data.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SIGNALS = ("trend", "value", "cycle")
_MIN_PHASE_OBS = 12


def _cycle_signal(monthly_px: pd.DataFrame, phase: pd.Series, bench: str, lag: int) -> pd.DataFrame:
    """Expanding-window mean excess vs bench in the phase known at each month-end."""
    px = monthly_px.copy()
    px.index = px.index.to_period("M")
    nxt = px.shift(-1) / px - 1
    ex = nxt.sub(nxt[bench], axis=0)
    ph = phase.copy()
    ph.index = ph.index.to_period("M") + lag
    ph = ph.reindex(px.index).ffill(limit=3)                     # latest published phase persists
    out = pd.DataFrame(np.nan, index=px.index, columns=px.columns)
    for p in ph.dropna().unique():
        mask = (ph == p).astype(float)
        realised = ex.mul(mask, axis=0).shift(1)                 # only months already completed
        cnt = ex.notna().mul(mask, axis=0).shift(1).cumsum()
        mean = realised.fillna(0).cumsum() / cnt
        rows = ph == p
        out.loc[rows] = mean.where(cnt >= _MIN_PHASE_OBS).loc[rows]
    out.index = monthly_px.index
    return out


def signals(monthly_px: pd.DataFrame, phase: pd.Series | None = None, bench: str = "SPY",
            lag: int = 1) -> dict[str, pd.DataFrame]:
    """Raw signal panels (month-end x ticker), each known at that month-end."""
    out = {"trend": monthly_px.shift(1) / monthly_px.shift(12) - 1,
           "value": -(monthly_px / monthly_px.shift(60) - 1)}
    if phase is not None and bench in monthly_px:
        out["cycle"] = _cycle_signal(monthly_px, phase, bench, lag)
    return out


def _xs_z(df: pd.DataFrame) -> pd.DataFrame:
    return df.sub(df.mean(axis=1), axis=0).div(df.std(axis=1), axis=0)


def composite(sig: dict[str, pd.DataFrame], cols: list[str]) -> pd.DataFrame:
    zs = [_xs_z(s[cols]) for s in sig.values()]
    return pd.concat(zs).groupby(level=0).mean()               # mean of available z's


def grade(signal: pd.DataFrame, monthly_px: pd.DataFrame, min_names: int = 4) -> dict | None:
    """Monthly cross-sectional Spearman IC vs next-month return."""
    nxt = monthly_px.shift(-1) / monthly_px - 1
    ics = []
    for d in signal.index:
        pair = pd.concat([signal.loc[d], nxt.loc[d]], axis=1).dropna()
        if len(pair) >= min_names:
            ics.append(pair.iloc[:, 0].rank().corr(pair.iloc[:, 1].rank()))
    ic = pd.Series(ics).dropna()
    if len(ic) < 24:
        return None
    return {"ic": round(float(ic.mean()), 3), "t": round(float(ic.mean() / ic.std() * np.sqrt(len(ic))), 1),
            "hit": round(float((ic > 0).mean() * 100)), "n": int(len(ic))}


def outlook(monthly_px: pd.DataFrame, groups: dict[str, list[tuple[str, str]]],
            phase: pd.Series | None = None) -> dict:
    """Current signal readings + historical grades, per group."""
    sig = signals(monthly_px, phase)
    res = {}
    for g, rows in groups.items():
        cols = [t for t, _ in rows if t in monthly_px]
        comp = composite(sig, cols)
        panels = {**{k: v[cols] for k, v in sig.items()}, "composite": comp}
        grades = {k: grade(v, monthly_px[cols]) for k, v in panels.items()}
        last = comp.dropna(how="all").index[-1]
        cur = []
        for t, label in rows:
            if t not in cols:
                continue
            cur.append({"ticker": t, "label": label,
                        **{k: (round(float(sig[k].at[last, t]) * 100, 1)
                               if k in sig and pd.notna(sig[k].at[last, t]) else None) for k in SIGNALS},
                        "score": round(float(comp.at[last, t]), 2) if pd.notna(comp.at[last, t]) else None})
        cur.sort(key=lambda r: -(r["score"] if r["score"] is not None else -9))
        res[g] = {"rows": cur, "grades": grades}
    return res


if __name__ == "__main__":
    # Self-check: a planted predictable signal grades strongly; noise doesn't; cycle has no look-ahead.
    rng = np.random.default_rng(0)
    idx = pd.date_range("1995-01-31", periods=240, freq="ME")
    cols = ["SPY", "A", "B", "C", "D", "E"]
    rets = pd.DataFrame(rng.normal(0.005, 0.04, (240, 6)), index=idx, columns=cols)
    planted = pd.DataFrame(rng.normal(0, 1, (240, 6)), index=idx, columns=cols)
    rets = rets + 0.02 * planted.shift(1).fillna(0)            # planted_t predicts ret_{t+1}
    px = (1 + rets).cumprod() * 100
    g = grade(planted, px)
    assert g["ic"] > 0.3 and g["t"] > 5, g
    noise = grade(pd.DataFrame(rng.normal(0, 1, (240, 6)), index=idx, columns=cols), px)
    assert abs(noise["t"]) < 3, noise
    # cycle signal at month t must not change when a future return is altered.
    ph = pd.Series("Expansion", index=pd.date_range("1995-01-01", periods=240, freq="MS"))
    c1 = _cycle_signal(px, ph, "SPY", 1)
    px2 = px.copy()
    px2.iloc[200:, 1] *= 2                                     # shock B from month 200 on
    c2 = _cycle_signal(px2, ph, "SPY", 1)
    assert np.allclose(c1.iloc[:200].fillna(0), c2.iloc[:200].fillna(0)), "look-ahead in cycle signal"
    assert not np.allclose(c1.iloc[201:].fillna(0), c2.iloc[201:].fillna(0))
    print("ok")
