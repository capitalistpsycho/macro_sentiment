"""Page I — OVERVIEW: the market cover page."""

from __future__ import annotations

import streamlit as st

from dashboard.styles import (
    GOLD, WHITE, GREY, GREEN, RED, AMBER, CARD, BORDER, section_header,
)
from dashboard.components import (
    risk_gauge, regime_badge, stat_card, pct_color, fmt_pct, fmt_num, trend_arrow,
)
from dashboard.polaris import render_polaris_bar
from dashboard.page_data import (
    load_metrics, load_signals, load_context_percentiles, load_backtest,
    load_narrative, load_analogues, load_valuation, load_track_record, load_long_validation, load_outlook,
)

_LV_NAMES = {
    "compass": "MacroCompass", "compass_equal": "Compass (equal-weight)", "risk_score": "Risk-on/off",
    "dim_equity_momentum": "· Equity momentum", "dim_volatility": "· Volatility",
    "dim_credit": "· Credit", "dim_yield_curve": "· Yield curve", "dim_commodity": "· Commodity",
    "dim_style": "· Style", "dim_regional": "· Regional",
}


def _long_validation_table() -> None:
    lv = load_long_validation()
    sigs, meta = lv.get("signals") or {}, lv.get("_meta") or {}
    if not sigs:
        return
    def tcol(t):  # |t| ≥ 2 ≈ significant at 5%
        return GREEN if abs(t) >= 2 else GREY
    body = ""
    for key, name in _LV_NAMES.items():
        v = sigs.get(key)
        if not v:
            continue
        r2 = v.get("oos_r2")
        body += (f'<tr><td style="font-weight:600">{name}</td>'
                 f'<td style="text-align:right;color:{tcol(v["t"])}" class="mono">{v["ic"]:+.2f} '
                 f'<span style="color:{GREY};font-size:10px">t {v["t"]:+.1f}</span></td>'
                 f'<td style="text-align:right;color:{GREEN if (r2 or 0) > 0 else GREY}" class="mono">'
                 f'{"—" if r2 is None else f"{r2:+.2f}%"}</td>'
                 f'<td style="text-align:right;color:{tcol(v["vol_t"])}" class="mono">{v["vol_ic"]:+.2f} '
                 f'<span style="color:{GREY};font-size:10px">t {v["vol_t"]:+.1f}</span></td></tr>')
    head = ("<tr><th>Signal</th><th style='text-align:right'>Return IC</th>"
            "<th style='text-align:right'>OOS R² vs mean</th>"
            "<th style='text-align:right'>Next-month vol IC</th></tr>")
    st.markdown(f'<div style="color:{GOLD};font-size:11px;font-weight:600;letter-spacing:1px;'
                f'margin:14px 0 6px 0">LONG SAMPLE — {meta.get("start")} → {meta.get("end")} · '
                f'{meta.get("months")} NON-OVERLAPPING MONTHS</div>'
                f'<table class="data-grid" style="width:100%"><thead>{head}</thead>'
                f'<tbody>{body}</tbody></table>', unsafe_allow_html=True)
    st.caption("Signals rebuilt at every month-end since 2007 with the live scoring code, graded on "
               "non-overlapping 1-month S&P returns. OOS R² = Campbell–Thompson out-of-sample R² vs the "
               "expanding historical mean (Welch–Goyal benchmark): ≤ 0 means no better than assuming the "
               "average return. Green = |t| ≥ 2. Finding: the Compass does **not** forecast returns, but "
               "strongly forecasts next-month volatility (negative IC = risk-on reading → calmer month) — "
               "read it as a risk-state gauge, not a return call. "
               f"Generated {meta.get('generated', '—')}; rebuilt weekly by the seed refresh, or run "
               "`python scripts/long_backtest.py`.")


_OL_COLS = [("trend", "Trend 12-1m"), ("value", "5y return"), ("cycle", "Cycle edge"), ("composite", "Score"),
            ("vol", "Vol fcst"), ("tilt", "Tilt @10% vol")]


def _outlook_grid() -> None:
    d = load_outlook()
    if not d.get("groups"):
        return
    st.markdown(section_header(f"OUTLOOK — TREND, VALUE & CYCLE BY BUCKET · PHASE: {(d.get('phase') or '—').upper()}",
                                "edge", "asset classes only"),
                unsafe_allow_html=True)
    for tab, (g, v) in zip(st.tabs(list(d["groups"])), d["groups"].items()):
        gr = v["grades"]
        zval = v.get("value_label", "").startswith("Value z")
        head = "<th></th>"
        for k, name in _OL_COLS:
            name = v.get("value_label", name) if k == "value" else name
            x = gr.get(k)
            if x and k == "vol":
                sub = f'<div style="font-size:10px;font-weight:400;color:{GREY}">R² {x["r2"]:.2f}</div>'
            elif x:
                sub = (f'<div style="font-size:10px;font-weight:400;color:{GREEN if x["t"] >= 2 else RED if x["t"] <= -2 else GREY}">'
                       f'IC {x["ic"]:+.2f} · t {x["t"]:+.1f}</div>')
            else:
                sub = ""
            head += f'<th style="text-align:right">{name}{sub}</th>'
        body = ""
        for r in v["rows"]:
            cyc, sc, val = r["cycle"], r["score"], r["value"]
            cells = [
                (f'{r["trend"]:+.1f}%' if r["trend"] is not None else "—", pct_color(r["trend"] or 0)),
                ("—", GREY) if val is None else
                (f'{val:+.2f}σ', pct_color(val)) if zval else (f'{val:+.0f}%', GREY),
                (f'{cyc:+.2f}%/mo' if cyc is not None else "—", pct_color(cyc or 0)),
                (f'{sc:+.2f}' if sc is not None else "—", GREEN if (sc or 0) > 0.5 else RED if (sc or 0) < -0.5 else WHITE),
                (f'{r["vol"]:.0f}%' if r.get("vol") is not None else "—", GREY),
                (f'{r["tilt"]:+.2f}' if r.get("tilt") is not None else "—", pct_color(r.get("tilt") or 0)),
            ]
            body += (f'<tr><td style="font-size:12px">{r["label"]} <span style="color:{GREY};font-size:10px">'
                     f'{r["ticker"]}</span></td>' + "".join(
                         f'<td style="text-align:right;color:{c}" class="mono">{t}</td>' for t, c in cells) + "</tr>")
        tab.markdown(f'<table class="data-grid" style="width:100%"><thead><tr>{head}</tr></thead>'
                     f'<tbody>{body}</tbody></table>', unsafe_allow_html=True)
    st.caption("Ranked within each group by Score = equal-weight average of cross-sectional z-scores of trend "
               "(12-1m return), value and cycle edge (the bucket's average next-month excess vs SPY in today's "
               "phase, from past months only). Value for asset classes is yield-based, each vs its own 10y "
               "history: equities = CAPE earnings yield − real 10y; Treasuries = term premium (2y: real yield); "
               "TIPS = real 10y; IG = Baa spread; HY = GZ spread; gold = inverse real gold price; commodities = "
               "5y reversal. Elsewhere value = 5y reversal (shown as the 5y return). Header = each signal's "
               "monthly rank IC vs next-month return within the group, over each ETF's history; colour = |t| ≥ 2. "
               "Only asset classes are reliably ranked: trend, yield value and cycle edge (phase from "
               "first-release data) each clear t ≈ 2 and the composite is strongest (t ≈ 4); price-based 5y "
               "reversal ran the wrong way there. Nothing reliably ranks "
               "sectors, styles or regions, so read those tabs as context. "
               "Vol fcst = RiskMetrics EWMA (λ 0.94) of daily returns, annualised; header R² = how much of next "
               "month's realised (log) vol it explained historically. Scaling it by cycle phase was tested and "
               "added nothing. Tilt = Score × 10% ÷ vol fcst: a risk-scaled sizing hint, so a calm bucket with a "
               "modest score can outrank a volatile one. "
               f"Shiller CAPE ends {d.get('cape_through') or '—'} and is extended with the S&P price. "
               f"As of {d.get('as_of')}; rebuilt weekly by the seed refresh, or run "
               "`python scripts/phase_backtest.py`.")


def _level(m, tk):
    return m.get(tk, {}).get("close")


def _quadrant_equities(m) -> str:
    rows = ""
    for tk, name in (("^GSPTSE", "S&P/TSX"), ("^GSPC", "S&P 500")):
        r = m.get(tk, {})
        px, d1, d1m = r.get("close"), r.get("return_1d"), r.get("return_1m")
        rows += (
            f'<div style="display:flex;justify-content:space-between;align-items:center;'
            f'padding:6px 0;border-bottom:1px solid #1e1e1e">'
            f'<span style="color:{WHITE};font-weight:600">{name}</span>'
            f'<span style="font-family:JetBrains Mono,monospace">'
            f'<span style="color:{WHITE}">{fmt_num(px, 0) if px else "—"}</span> '
            f'<span style="color:{pct_color(d1)}">{fmt_pct(d1)}</span>'
            f'<span style="color:{GREY};font-size:11px"> 1d</span> '
            f'{trend_arrow(d1m)}<span style="color:{GREY};font-size:11px"> 1m</span></span></div>')
    return rows


def _quadrant_macro(sig) -> str:
    s = sig["summary"]
    spread = s.get("yield_curve_spread")
    if spread is None: curve = "—"
    elif spread < 0:   curve = f'<span style="color:{RED}">Inverted ({spread:+.2f})</span>'
    elif spread < 0.5: curve = f'<span style="color:{AMBER}">Flat ({spread:+.2f})</span>'
    else:              curve = f'<span style="color:{GREEN}">Normal ({spread:+.2f})</span>'
    vix = s.get("vix_level")
    vix_c = GREEN if (vix or 99) < 18 else (AMBER if (vix or 99) < 25 else RED)
    credit = s.get("credit_spread_proxy")
    credit_txt = ("Tightening" if (credit or 0) > 0 else "Widening") if credit is not None else "—"
    credit_c = GREEN if (credit or 0) > 0 else RED
    def row(lbl, val):
        return (f'<div style="display:flex;justify-content:space-between;padding:6px 0;'
                f'border-bottom:1px solid #1e1e1e"><span style="color:{GREY}">{lbl}</span>'
                f'<span style="font-family:JetBrains Mono,monospace">{val}</span></div>')
    return (row("Yield curve", curve)
            + row("VIX", f'<span style="color:{vix_c}">{fmt_num(vix, 1)}</span>')
            + row("Credit", f'<span style="color:{credit_c}">{credit_txt}</span>'))


STYLE_MAP = [("IWF", "Growth"), ("IWD", "Value"), ("MTUM", "Momentum"),
             ("USMV", "Low Vol"), ("QUAL", "Quality")]


def _quadrant_style(m) -> str:
    best, best_v = None, -1e9
    for tk, name in STYLE_MAP:
        v = m.get(tk, {}).get("return_1m")
        if v is not None and v > best_v:
            best, best_v = name, v
    leader = f'<span style="color:{GOLD};font-weight:700;font-size:18px">{best or "—"}</span>'
    body = (f'<div style="padding:4px 0 10px 0">Leading style (1m)<br>{leader} '
            f'<span style="color:{pct_color(best_v)};font-family:JetBrains Mono,monospace">'
            f'{fmt_pct(best_v) if best is not None else ""}</span></div>')
    for tk, name in STYLE_MAP:
        v = m.get(tk, {}).get("return_1m")
        body += (f'<div style="display:flex;justify-content:space-between;font-size:12px;'
                 f'padding:3px 0"><span style="color:{GREY}">{name}</span>'
                 f'<span style="color:{pct_color(v)};font-family:JetBrains Mono,monospace">'
                 f'{fmt_pct(v)}</span></div>')
    return body


def _quadrant_commodities(m) -> str:
    rows = ""
    for tk, name in (("CL=F", "WTI Oil"), ("GC=F", "Gold"), ("HG=F", "Copper")):
        r = m.get(tk, {})
        px, d1m = r.get("close"), r.get("return_1m")
        rows += (f'<div style="display:flex;justify-content:space-between;padding:6px 0;'
                 f'border-bottom:1px solid #1e1e1e"><span style="color:{WHITE};font-weight:600">{name}</span>'
                 f'<span style="font-family:JetBrains Mono,monospace">'
                 f'<span style="color:{WHITE}">${fmt_num(px, 2) if px else "—"}</span> '
                 f'<span style="color:{pct_color(d1m)}">{fmt_pct(d1m)}</span> {trend_arrow(d1m)}</span></div>')
    return rows


def _quad_card(title, inner) -> str:
    return (f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
            f'padding:16px 20px;height:100%">'
            f'<div style="font-size:12px;color:{GOLD};font-weight:600;text-transform:uppercase;'
            f'letter-spacing:1px;margin-bottom:10px">{title}</div>{inner}</div>')


def _ticker_tape(m) -> str:
    items = []
    tape = [("^GSPTSE", "TSX"), ("^GSPC", "S&P500"), ("^IXIC", "NASDAQ"),
            ("^RUT", "RUSSELL"), ("^VIX", "VIX"), ("CL=F", "OIL"),
            ("GC=F", "GOLD"), ("HG=F", "COPPER"), ("CADUSD=X", "CADUSD"),
            ("^TNX", "US10Y")]
    for tk, lbl in tape:
        r = m.get(tk, {})
        px, d = r.get("close"), r.get("return_1d")
        if px is None:
            continue
        col = pct_color(d)
        items.append(
            f'<span style="margin-right:26px;font-family:JetBrains Mono,monospace;font-size:12px">'
            f'<b style="color:{GOLD}">{lbl}</b> '
            f'<span style="color:{WHITE}">{fmt_num(px, 2)}</span> '
            f'<span style="color:{col}">{fmt_pct(d)}</span></span>')
    inner = "".join(items)
    return (
        '<div style="overflow:hidden;white-space:nowrap;border:1px solid #1e1e1e;'
        'border-radius:8px;background:#0f0f0f;padding:8px 0;margin:8px 0">'
        '<div style="display:inline-block;animation:tape 38s linear infinite;padding-left:100%">'
        f'{inner}</div></div>'
        '<style>@keyframes tape{0%{transform:translateX(0)}100%{transform:translateX(-100%)}}</style>')


def render(ctx: dict) -> None:
    m = load_metrics()
    sig = load_signals()
    pctx = load_context_percentiles()

    # ── Polaris ask bar ────────────────────────────────────────────────────
    render_polaris_bar(ctx or {})

    # ── Risk gauge + drivers + regime ──────────────────────────────────────
    st.markdown(section_header("MARKET CONDITIONS — RISK STATE", "risk", "forecasts next-month vol, not returns"),
                unsafe_allow_html=True)
    g1, g2 = st.columns([1, 1.3])
    with g1:
        st.plotly_chart(risk_gauge(sig["risk_score"]), width='stretch',
                        config={"displayModeBar": False})
        rp = pctx.get("risk_pct")
        rp_txt = (f' · {rp:.0f}th %ile of past year' if rp is not None else '')
        st.markdown(f'<div style="text-align:center;color:{GREY};font-size:12px;margin-top:-12px">'
                    f'Risk-On / Risk-Off composite{rp_txt}<br>High = calmer markets ahead, not higher returns</div>', unsafe_allow_html=True)
    with g2:
        st.markdown(regime_badge(sig["regime"], sig["regime_desc"]), unsafe_allow_html=True)
        drivers = sig.get("risk_drivers", [])
        bullets = "".join(f'<li style="margin-bottom:4px;color:{WHITE}">{d}</li>' for d in drivers)
        st.markdown(
            f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
            f'padding:12px 18px;margin-top:8px"><div style="color:{GOLD};font-size:11px;'
            f'font-weight:600;text-transform:uppercase;letter-spacing:1px;margin-bottom:6px">'
            f'Biggest drivers</div><ul style="margin:0;padding-left:18px;font-size:13px;'
            f'line-height:1.5">{bullets}</ul></div>', unsafe_allow_html=True)

    # MacroCompass score chip row
    summ = sig["summary"]
    cs = sig["compass_score"]
    cs_col = GREEN if cs >= 60 else (AMBER if cs >= 40 else RED)
    breadth_txt = fmt_pct(summ.get("breadth"), 0).replace("+", "")
    cp = pctx.get("compass_pct")
    compass_sub = "risk state · high = calmer next month"
    if cp is not None:
        compass_sub += f" · {cp:.0f}th %ile"
    bp = pctx.get("breadth_pct")
    breadth_sub = "ETFs above 200d MA" + (f' · {bp:.0f}th %ile' if bp is not None else "")
    vp = pctx.get("vix_pct")
    vix_sub = f'20d avg {fmt_num(summ.get("vix_20d_avg"), 1)}'
    if vp is not None:
        vix_sub += f' · {vp:.0f}th %ile'
    regime_sub = (sig["macro_regime_desc"][:42] + "…") if sig["macro_regime_desc"] else ""
    st.markdown(
        f'<div style="display:flex;gap:12px;margin:14px 0">'
        f'{stat_card("MacroCompass · Risk State", f"{cs:.0f}/100", compass_sub, cs_col)}'
        f'{stat_card("Market Breadth", breadth_txt, breadth_sub, WHITE)}'
        f'{stat_card("VIX", fmt_num(summ.get("vix_level"), 1), vix_sub, WHITE)}'
        f'{stat_card("Macro Regime", sig["macro_regime"], regime_sub, GOLD)}'
        f'</div>', unsafe_allow_html=True)

    # ── Auto macro brief ───────────────────────────────────────────────────
    brief = load_narrative()
    if brief:
        st.markdown(
            f'<div style="background:{CARD};border:1px solid {GOLD};border-radius:8px;'
            f'padding:14px 20px;margin:6px 0 14px 0"><div style="color:{GOLD};font-size:11px;'
            f'font-weight:600;text-transform:uppercase;letter-spacing:1px;margin-bottom:6px">'
            f'The read</div><div style="color:{WHITE};font-size:14px;line-height:1.7">{brief}</div></div>',
            unsafe_allow_html=True)

    # ── 2x2 quadrants ──────────────────────────────────────────────────────
    st.markdown(section_header("MARKET DASHBOARD"), unsafe_allow_html=True)
    r1c1, r1c2 = st.columns(2)
    with r1c1:
        st.markdown(_quad_card("Equities", _quadrant_equities(m)), unsafe_allow_html=True)
    with r1c2:
        st.markdown(_quad_card("Macro", _quadrant_macro(sig)), unsafe_allow_html=True)
    r2c1, r2c2 = st.columns(2)
    with r2c1:
        st.markdown(_quad_card("Style", _quadrant_style(m)), unsafe_allow_html=True)
    with r2c2:
        st.markdown(_quad_card("Commodities", _quadrant_commodities(m)), unsafe_allow_html=True)

    _outlook_grid()

    # ── Regime playbook (historical forward returns) ───────────────────────
    bt = load_backtest("regime")
    if bt and bt.get("_order"):
        st.markdown(section_header("REGIME PLAYBOOK — HISTORICAL FORWARD RETURNS", "context"),
                    unsafe_allow_html=True)
        st.markdown(_backtest_table(bt, sig["regime"]), unsafe_allow_html=True)
        st.caption("Average forward return and hit rate (% positive) of each index following days "
                   "in each market regime, from the dashboard's signal history. Current regime "
                   "highlighted. Overlapping daily windows — descriptive context, not an iid backtest.")

    # ── Signal track record (self-grading) ─────────────────────────────────
    tr = load_track_record()
    rows_tr = {k: v for k, v in tr.items() if not k.startswith("_")}
    if rows_tr:
        st.markdown(section_header("SIGNAL TRACK RECORD — DO OUR SIGNALS PREDICT RETURNS?", "context", "short sample"),
                    unsafe_allow_html=True)
        head = ("<tr><th>Signal</th><th style='text-align:right'>Info Coef.</th>"
                "<th style='text-align:right'>High-reading fwd</th>"
                "<th style='text-align:right'>Low-reading fwd</th>"
                "<th style='text-align:right'>Spread</th><th style='text-align:right'>n</th></tr>")
        body = ""
        for name, v in rows_tr.items():
            ic = v["ic"]
            iccol = GREEN if ic > 0.1 else RED if ic < -0.1 else GREY
            spcol = GREEN if v["spread"] > 0 else RED
            body += (f'<tr><td style="font-weight:600">{name}</td>'
                     f'<td style="text-align:right;color:{iccol}" class="mono">{ic:+.2f}</td>'
                     f'<td style="text-align:right;color:{pct_color(v["high_mean"])}" class="mono">{fmt_pct(v["high_mean"])} <span style="color:{GREY};font-size:10px">{v["high_hit"]:.0f}%</span></td>'
                     f'<td style="text-align:right;color:{pct_color(v["low_mean"])}" class="mono">{fmt_pct(v["low_mean"])} <span style="color:{GREY};font-size:10px">{v["low_hit"]:.0f}%</span></td>'
                     f'<td style="text-align:right;color:{spcol}" class="mono">{fmt_pct(v["spread"])}</td>'
                     f'<td style="text-align:right;color:{GREY}" class="mono">{v["n"]}</td></tr>')
        st.markdown(f'<table class="data-grid" style="width:100%"><thead>{head}</thead>'
                    f'<tbody>{body}</tbody></table>', unsafe_allow_html=True)
        st.caption(f"Information coefficient = rank correlation of each signal with the S&P's next "
                   f"{tr.get('_horizon',21)}-day return; 'High/Low-reading fwd' = average forward return "
                   f"(+ hit rate) after top- vs bottom-tercile readings. Point-in-time, but a ~15-month "
                   f"overlapping-window sample — read as an honest self-check, not a verdict. A negative "
                   f"IC means the signal has been contrarian over this window.")
    _long_validation_table()

    # ── Historical analogues ───────────────────────────────────────────────
    an = load_analogues()
    if an.get("analogues"):
        st.markdown(section_header("HISTORICAL ANALOGUES — WHEN DID NOW LOOK LIKE THIS?", "context"),
                    unsafe_allow_html=True)
        head = ("<tr><th>Analogue date</th><th style='text-align:right'>Similarity</th>"
                "<th>Regime then</th><th style='text-align:right'>S&P next month</th></tr>")
        def an_rows(items, col):
            body = ""
            for a in items:
                fwd = a.get("spy_fwd")
                body += (f'<tr><td class="mono" style="color:{col}">{a["date"]}</td>'
                         f'<td style="text-align:right" class="mono">{a.get("similarity",0):.0f}%</td>'
                         f'<td style="color:{WHITE}">{a.get("regime","—")}</td>'
                         f'<td style="text-align:right;color:{pct_color(fwd)}" class="mono">{fmt_pct(fwd)}</td></tr>')
            return body
        body = an_rows(an["analogues"], GOLD)
        if an.get("anti"):
            body += (f'<tr><td colspan="4" style="color:{GREY};font-size:10px;letter-spacing:1px;'
                     f'padding-top:8px">ANTI-ANALOGUES — LEAST LIKE TODAY</td></tr>' + an_rows(an["anti"], GREY))
        st.markdown(f'<table class="data-grid" style="width:100%"><thead>{head}</thead>'
                    f'<tbody>{body}</tbody></table>', unsafe_allow_html=True)
        avg, anti = an.get("avg_fwd"), an.get("anti_avg_fwd")
        st.caption(f"Nearest neighbours to today's standardized macro state (growth/inflation scores, "
                   f"risk, breadth, VIX, curve, credit, stock–bond correlation) over the signal history, "
                   f"excluding the last quarter. Similar states saw the S&P {fmt_pct(avg)} on average over "
                   f"the next month; the least-similar states saw {fmt_pct(anti)} (Man AHL / Harvey 2025 "
                   f"regime & anti-regime approach) — an analogue read, not a forecast.")

    # ── Strategic valuation (long-run expected return) ─────────────────────
    val = load_valuation()
    if val.get("exp_annual_return") is not None:
        pa = val["pct_from_trend"]
        pcol = RED if pa > 15 else GREEN if pa < -15 else AMBER
        er = val["exp_annual_return"]
        ercol = GREEN if er >= 7 else AMBER if er >= 4 else RED
        st.markdown(section_header("STRATEGIC VALUATION — LONG-RUN EXPECTED RETURN", "lit", "multi-year horizon"),
                    unsafe_allow_html=True)
        st.markdown(
            f'<div style="display:flex;gap:12px;margin:6px 0">'
            f'{stat_card("S&P vs 16y Trend", f"{pa:+.1f}%", val.get("read",""), pcol)}'
            f'{stat_card(f"Implied {val.get("horizon_years",5)}y Annual Return", f"{er:+.1f}%", "valuation mean-reversion", ercol)}'
            f'</div>', unsafe_allow_html=True)
        st.caption("Grantham/GMO-style mean-reversion: log-linear trend on ~16 years of the S&P, today's "
                   "deviation mapped to the forward annualized return via its own history. A strategic "
                   "anchor beneath the tactical regime call — not a market-timing signal.")

    # ── Ticker tape ────────────────────────────────────────────────────────
    st.markdown(_ticker_tape(m), unsafe_allow_html=True)

    # ── PM journal — auditable regime log ──────────────────────────────────
    _render_journal(sig)


def _render_journal(sig: dict) -> None:
    from data.db import add_journal_note, journal_notes
    st.markdown(section_header("PM JOURNAL — REGIME LOG"), unsafe_allow_html=True)
    c1, c2 = st.columns([4, 1])
    with c1:
        note = st.text_input("journal", key="journal_note",
                             placeholder=f"Log a view or rationale (tagged {sig['date']} · {sig['regime']})…",
                             label_visibility="collapsed")
    with c2:
        save = st.button("Save note", width='stretch')
    if save and note.strip():
        add_journal_note(sig["date"], sig["regime"], note.strip())
        st.rerun()
    notes = journal_notes(12)
    if notes:
        rows = ""
        for n in notes:
            ts = (n.get("ts") or "")[:16].replace("T", " ")
            auto = n["note"].startswith("Auto:")
            ncol = AMBER if auto else WHITE
            rows += (
                f'<div style="padding:8px 0;border-bottom:1px solid #1e1e1e">'
                f'<span style="color:{GOLD};font-family:JetBrains Mono,monospace;font-size:11px">'
                f'{n.get("date","")}</span> '
                f'<span style="background:#1a1a1a;color:{GREY};font-size:10px;padding:1px 6px;'
                f'border-radius:8px;margin-left:6px">{n.get("regime","")}</span>'
                f'<div style="color:{ncol};font-size:13px;margin-top:3px">{n["note"]}</div>'
                f'<div style="color:#555;font-size:10px">{ts}</div></div>')
        st.markdown(f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
                    f'padding:6px 16px">{rows}</div>', unsafe_allow_html=True)
    else:
        st.caption("No journal entries yet. Notes are timestamped and tagged with the prevailing "
                   "regime; regime changes are logged automatically.")


def _bt_cell(d: dict) -> str:
    mean, hit, n = d.get("mean"), d.get("hit"), d.get("n")
    if mean is None:
        return f'<span style="color:{GREY}">n/a</span>'
    col = GREEN if mean >= 0 else RED
    return (f'<span style="color:{col}">{mean:+.1f}%</span>'
            f'<span style="color:{GREY};font-size:11px"> {hit:.0f}%</span>')


def _backtest_table(bt: dict, current: str) -> str:
    head = ("<tr><th>Regime</th><th style='text-align:right'>Days</th>"
            "<th style='text-align:right'>SPY 1M</th><th style='text-align:right'>SPY 3M</th>"
            "<th style='text-align:right'>TSX 1M</th><th style='text-align:right'>TSX 3M</th></tr>")
    body = ""
    for rg in bt["_order"]:
        cur = rg == current
        spy, tsx = bt[rg]["S&P 500"], bt[rg]["S&P/TSX"]
        name = (f'<b style="color:{GOLD}">▸ {rg}</b>' if cur else
                f'<span style="color:{WHITE}">{rg}</span>')
        rowbg = "background:rgba(201,162,39,0.10)" if cur else ""
        body += (
            f'<tr style="{rowbg}"><td>{name}</td>'
            f'<td style="text-align:right;color:{GREY}" class="mono">{bt["_days"][rg]}</td>'
            f'<td style="text-align:right" class="mono">{_bt_cell(spy["1M"])}</td>'
            f'<td style="text-align:right" class="mono">{_bt_cell(spy["3M"])}</td>'
            f'<td style="text-align:right" class="mono">{_bt_cell(tsx["1M"])}</td>'
            f'<td style="text-align:right" class="mono">{_bt_cell(tsx["3M"])}</td></tr>')
    return (f'<table class="data-grid" style="width:100%"><thead>{head}</thead>'
            f'<tbody>{body}</tbody></table>'
            f'<div style="color:{GREY};font-size:10px;margin-top:4px">'
            f'Each cell: average forward return · hit rate.</div>')
