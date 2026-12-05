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


def ts_z(df: pd.DataFrame, win: int = 120, minp: int = 60) -> pd.DataFrame:
    """Each column vs its own trailing 10y (min 5y): makes unlike value measures rankable."""
    r = df.rolling(win, min_periods=minp)
    return (df - r.mean()) / r.std()


# ── Asset-class value: yield/spread-based cheapness (Asness, Moskowitz & Pedersen 2013;
#    Ilmanen "Expected Returns"). Higher = cheaper. Inputs are month-end, lagged to
#    publication: monthly macro data and Shiller earnings by one month, daily yields not.
SHILLER_URLS = ["https://img1.wsimg.com/blobby/go/e5e77e0b-59d1-44d9-ab25-4763ac982e53/downloads/ie_data.xls",
                "http://www.econ.yale.edu/~shiller/data/ie_data.xls"]


def _to_m(s: pd.Series, idx: pd.DatetimeIndex, lag: int = 0) -> pd.Series:
    s = s.dropna()
    m = s.groupby(s.index.to_period("M")).last()
    m.index = m.index + lag
    return m.reindex(idx.to_period("M")).ffill(limit=3).set_axis(idx)


def shiller_cape() -> pd.Series:
    """Shiller CAPE (month-start index) from the first source that answers."""
    for url in SHILLER_URLS:
        try:
            x = pd.read_excel(url, sheet_name="Data", header=7, usecols=[0, 12])
            x.columns = ["date", "cape"]
            x = x[pd.to_numeric(x["date"], errors="coerce").notna()].dropna()
            d = x["date"].astype(float).map(lambda v: f"{v:.2f}")    # 2024.10 = Oct, not Jan
            return pd.Series(x["cape"].astype(float).to_numpy(),
                             index=pd.to_datetime(d.str[:4] + "-" + d.str[5:7] + "-01"))
        except Exception:
            continue
    return pd.Series(dtype=float)


def asset_class_value(idx: pd.DatetimeIndex, f: dict[str, pd.Series], cape: pd.Series,
                      spx: pd.Series, px: pd.DataFrame) -> pd.DataFrame:
    """Cheapness measures per asset-class ticker (raw units; ts_z them before ranking)."""
    cpi = f["CPILFESL"].dropna()
    cpi_m = cpi.groupby(cpi.index.to_period("M")).last()
    yoy = (cpi_m / cpi_m.shift(12) - 1) * 100                      # on full history, then align
    core = _to_m(f["CPILFESL"], idx, lag=1)
    infl = _to_m(yoy.set_axis(yoy.index.to_timestamp()), idx, lag=1)
    y10, y2 = _to_m(f["DGS10"], idx), _to_m(f["DGS2"], idx)
    real10 = y10 - infl
    c = _to_m(cape, idx, lag=1)
    # ponytail: Shiller's file lags 1-2y; past its end CAPE is scaled by S&P price (assumes
    # flat 10y real earnings). Swap in a fresher CAPE source if the gap matters.
    last = cape.dropna().index.max() if not cape.empty else None
    if last is not None:
        s = _to_m(spx, idx)
        after = c.index.to_period("M") > last.to_period("M") + 1
        base = s[~after].dropna()
        if after.any() and not base.empty:
            c[after] = c[~after].dropna().iloc[-1] * s[after] / base.iloc[-1]
    gold = px["GLD"] if "GLD" in px else pd.Series(np.nan, index=idx)
    out = {"SPY": 100 / c - real10,                                # excess CAPE yield
           "TLT": _to_m(f["THREEFYTP10"], idx), "IEF": _to_m(f["THREEFYTP10"], idx),
           "SHY": y2 - infl, "TIP": real10,
           "LQD": _to_m(f["BAA10Y"], idx), "HYG": _to_m(f["GZ_SPREAD"], idx, lag=1),
           "GLD": -np.log(gold / core),                            # real gold price, inverted
           "DJP": -(px["DJP"] / px["DJP"].shift(60) - 1) if "DJP" in px else pd.Series(np.nan, index=idx)}
    return pd.DataFrame(out, index=idx)


def load_value_inputs() -> tuple[dict, pd.Series, pd.Series]:
    from data import store
    from data.macro_risk import long_series
    f = {k: long_series(k) for k in ("CPILFESL", "DGS10", "DGS2", "THREEFYTP10", "BAA10Y", "GZ_SPREAD")}
    spx = store.long_closes("^GSPC")
    spx = spx.set_index(pd.to_datetime(spx["date"]))["close"] if not spx.empty else pd.Series(dtype=float)
    return f, shiller_cape(), spx


# ── Volatility forecast: RiskMetrics EWMA (λ = 0.94). Tested 2026-12: scaling it by a
#    pooled, expanding-window cycle-phase multiplier added nothing (same R² and RMSE,
#    multiplier ≈ 1) — phase "sorts vol" only because vol persists, which EWMA captures.
_LAMBDA = 0.94


def vol_panels(daily_px: pd.DataFrame) -> dict:
    """Month-end panels (annualised %): EWMA forecast and the vol realised next month."""
    r = np.log(daily_px / daily_px.shift(1))
    ewma = np.sqrt(r.pow(2).ewm(alpha=1 - _LAMBDA, min_periods=60).mean() * 252) * 100
    ewma = ewma.resample("ME").last()
    g = r.groupby(r.index.to_period("M"))
    real = (g.std() * np.sqrt(252) * 100).where(g.count() >= 15)
    real.index = real.index.to_timestamp("M").normalize()
    real = real.reindex(ewma.index).shift(-1)                   # vol realised over month t+1
    return {"ewma": ewma, "realised_next": real}


def grade_vol(fc: pd.DataFrame, real: pd.DataFrame, cols: list[str]) -> dict | None:
    """Pooled log-vol fit: R² of log realised on log forecast, mean log error (bias), RMSE."""
    a = np.log(fc[cols]).stack()
    b = np.log(real[cols]).stack()
    d = pd.concat([a, b], axis=1).dropna()
    if len(d) < 100:
        return None
    e = d.iloc[:, 1] - d.iloc[:, 0]
    return {"r2": round(float(d.corr().iloc[0, 1] ** 2), 3), "bias": round(float(e.mean()), 3),
            "rmse": round(float(np.sqrt((e ** 2).mean())), 3), "n": int(len(d))}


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
            phase: pd.Series | None = None, value_z: dict[str, pd.DataFrame] | None = None,
            vol: dict | None = None) -> dict:
    """Current signal readings + historical grades, per group.

    ``value_z`` maps a group name to a ts-z cheapness panel that replaces the default
    5y-reversal value signal for that group (the asset-class yield measures).
    ``vol`` is ``vol_panels(daily_px)``: adds the EWMA forecast, its grade, and
    tilt = score x 10% / forecast vol (a risk-scaled position hint).
    """
    base = signals(monthly_px, phase)
    res = {}
    for g, rows in groups.items():
        cols = [t for t, _ in rows if t in monthly_px]
        vz = (value_z or {}).get(g)
        sig = {**base, "value": vz.reindex(index=monthly_px.index, columns=cols)} if vz is not None else base
        comp = composite(sig, cols)
        panels = {**{k: v[cols] for k, v in sig.items()}, "composite": comp}
        grades = {k: grade(v, monthly_px[cols]) for k, v in panels.items()}
        if vz is not None:  # keep the price-reversal grade alongside, for comparison
            grades["value_5y_reversal"] = grade(base["value"][cols], monthly_px[cols])
        last = comp.dropna(how="all").index[-1]

        def cell(k, t):
            x = sig[k].at[last, t] if k in sig else np.nan
            if pd.isna(x):
                return None
            if k == "value":                       # display: z (cheap +) or 5y return %
                return round(float(x), 2) if vz is not None else round(float(-x) * 100, 1)
            return round(float(x) * 100, 1)

        cur = [{"ticker": t, "label": label, **{k: cell(k, t) for k in SIGNALS},
                "score": round(float(comp.at[last, t]), 2) if pd.notna(comp.at[last, t]) else None}
               for t, label in rows if t in cols]
        if vol is not None:
            grades["vol"] = grade_vol(vol["ewma"], vol["realised_next"], cols)
            for r in cur:
                vf = vol["ewma"][r["ticker"]].dropna()
                r["vol"] = round(float(vf.iloc[-1]), 1) if not vf.empty else None
                r["tilt"] = (round(r["score"] * 10 / r["vol"], 2)
                             if r["score"] is not None and r["vol"] else None)
        cur.sort(key=lambda r: -(r["score"] if r["score"] is not None else -9))
        res[g] = {"rows": cur, "grades": grades,
                  "value_label": "Value z (cheap +)" if vz is not None else "5y return"}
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
    # vol_panels: a constant 20%-vol random walk forecasts ~20% and realises ~20%.
    di = pd.bdate_range("2000-01-03", periods=2000)
    walk = pd.DataFrame({"X": 100 * np.exp(np.cumsum(rng.normal(0, 0.20 / np.sqrt(252), 2000)))}, index=di)
    vp = vol_panels(walk)
    assert abs(vp["ewma"]["X"].iloc[-12:].mean() - 20) < 3, vp["ewma"].tail()
    assert abs(vp["realised_next"]["X"].dropna().mean() - 20) < 1.5
    assert np.isnan(vp["realised_next"]["X"].iloc[-1])          # next month not yet realised
    # asset_class_value: past Shiller's last month, CAPE scales with the S&P price.
    mi = pd.date_range("2020-01-31", periods=12, freq="ME")
    daily = lambda v: pd.Series(v, index=pd.date_range("2018-01-01", "2020-12-31", freq="D"))  # noqa: E731
    fin = {"CPILFESL": daily(100.0), "DGS10": daily(2.0), "DGS2": daily(1.0), "THREEFYTP10": daily(0.5),
           "BAA10Y": daily(2.0), "GZ_SPREAD": daily(1.5)}
    cp = pd.Series(25.0, index=pd.date_range("2019-01-01", "2020-03-01", freq="MS"))   # ends Mar-2020
    sp = daily(100.0)
    sp[sp.index >= "2020-06-01"] = 120.0
    v = asset_class_value(mi, fin, cp, sp, pd.DataFrame(index=mi))
    assert abs(v.loc["2020-04-30", "SPY"] - (100 / 25 - 2)) < 1e-9   # flat CPI; Mar CAPE known in Apr
    assert abs(v.loc["2020-07-31", "SPY"] - (100 / (25 * 1.2) - 2)) < 1e-9, v["SPY"]  # scaled by +20%
    print("ok")
