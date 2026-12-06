"""Page V — MACRO & FIXED INCOME."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.styles import GOLD, WHITE, GREY, GREEN, RED, AMBER, CARD, BORDER, section_header, evidence_badge
from dashboard.components import (
    line_chart, trend_arrow, regime_badge, stat_card, pct_color, fmt_pct, fmt_num,
)
from dashboard.page_data import (
    load_metrics, load_signals, load_calendar, load_financial_stress,
    load_treasury_curve, load_rates_extras, load_boc, load_regime_probs, load_gs_fci,
    load_correlation, load_regime_transitions, load_allocation, load_rate_paths,
    load_ensemble, load_wk_history, load_recession_risk, load_growth_at_risk,
    load_term_premium, load_net_liquidity, load_inflation_nowcast, load_macro_momentum,
    load_fragility, load_carry, load_trend, load_cycle_board, load_phase_returns,
    load_outlook, load_long_validation,
)
from data import store, fixed_income as fi

_IMPACT_COL = {"high": RED, "medium": AMBER, "low": GREY}


def _event_strip(events: list) -> str:
    chips = ""
    for e in events[:8]:
        col = _IMPACT_COL.get(e["impact"], GREY)
        du = e["days_until"]
        when = "today" if du == 0 else ("tomorrow" if du == 1 else f"{du}d")
        last = f' · {e["last"]}' if e.get("last") else ""
        chips += (
            f'<span style="display:inline-block;background:#121212;border:1px solid {col};'
            f'border-left:4px solid {col};border-radius:6px;padding:6px 12px;margin:0 8px 8px 0;'
            f'font-size:12px"><b style="color:{col}">{when}</b> '
            f'<span style="color:{WHITE}">{e["label"]}</span>'
            f'<span style="color:{GREY};font-size:11px">{last}</span></span>')
    return f'<div style="margin:4px 0 6px 0">{chips}</div>'


def render(ctx: dict) -> None:
    m = load_metrics()
    sig = load_signals()

    _glance_section(sig)

    # ── Economic event calendar ─────────────────────────────────────────────
    events = load_calendar(21)
    if events:
        st.markdown(section_header("ECONOMIC CALENDAR — NEXT 3 WEEKS"), unsafe_allow_html=True)
        st.markdown(_event_strip(events), unsafe_allow_html=True)
        st.caption("Scheduled US macro releases (FRED). Red = high-impact (FOMC, CPI, jobs, PCE). "
                   "Position size into known event risk.")

    # ── Yield curve ────────────────────────────────────────────────────────
    st.markdown(section_header("US YIELD CURVE — NOW vs 3 MONTHS AGO", "context"), unsafe_allow_html=True)
    curve = fi.current_curve()
    c1, c2 = st.columns([1.4, 1])
    with c1:
        if not curve.empty:
            traces = [{"x": curve["label"].tolist(), "y": curve["yield_now"].tolist(),
                       "name": "Current", "color": GOLD}]
            if curve["yield_3m_ago"].notna().any():
                traces.append({"x": curve["label"].tolist(),
                               "y": curve["yield_3m_ago"].tolist(),
                               "name": "3 months ago", "color": GREY, "dash": "dash"})
            fig = line_chart(traces, height=300)
            fig.update_traces(mode="lines+markers")
            st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
    with c2:
        spread = sig["summary"].get("yield_curve_spread")
        if spread is None: shape, col = "—", GREY
        elif spread < 0:   shape, col = "INVERTED", RED
        elif spread < 0.5: shape, col = "FLAT", AMBER
        else:              shape, col = "NORMAL", GREEN
        st.markdown(stat_card("10Y − 3M Spread", fmt_num(spread, 2), shape, col),
                    unsafe_allow_html=True)
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        st.markdown(stat_card("US 10Y Yield", fmt_num(m.get("^TNX", {}).get("close"), 2) + "%",
                              "", WHITE), unsafe_allow_html=True)
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        st.markdown(stat_card("US 3M Yield", fmt_num(m.get("^IRX", {}).get("close"), 2) + "%",
                              "", WHITE), unsafe_allow_html=True)

    # ── Curve spread history ───────────────────────────────────────────────
    st.markdown(section_header("YIELD CURVE HISTORY — 10Y−3M SPREAD (2Y)", "context"), unsafe_allow_html=True)
    hist = fi.curve_spread_history(days=504)
    if not hist.empty:
        fig = line_chart([{"x": hist.index, "y": hist.values, "name": "10Y−3M", "color": GOLD}],
                         height=280, showlegend=False,
                         shade=[{"y0": hist.min() - 0.3, "y1": 0, "color": "rgba(239,68,68,0.12)"}],
                         hlines=[{"y": 0, "label": "Inversion", "color": RED}])
        st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
        st.caption("Red zone = inverted curve (10Y below 3M) — historically a recession lead indicator.")

    # ── Full US Treasury curve + slopes (FMP) ──────────────────────────────
    _treasury_curve_section()

    # ── Real yields & inflation expectations, funding (FRED) ───────────────
    _rates_conditions_section()

    # ── Credit curve by rating (FRED) ──────────────────────────────────────
    _credit_curve_section()

    # ── Canada — BoC, GoC curve, CAD ───────────────────────────────────────
    _canada_section(m)

    # ── VIX + Credit ───────────────────────────────────────────────────────
    v1, v2 = st.columns(2)
    with v1:
        st.markdown(section_header("VIX — 6 MONTHS"), unsafe_allow_html=True)
        vs = store.series("^VIX", days=126)
        if not vs.empty:
            fig = line_chart([{"x": vs["date"], "y": vs["close"], "name": "VIX", "color": GOLD}],
                             height=280, showlegend=False,
                             hlines=[{"y": 15, "label": "Low", "color": GREEN},
                                     {"y": 20, "label": "Elevated", "color": AMBER},
                                     {"y": 25, "label": "High", "color": "#fb923c"},
                                     {"y": 35, "label": "Extreme", "color": RED}])
            st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
    with v2:
        st.markdown(section_header("CREDIT — HYG vs TLT"), unsafe_allow_html=True)
        rr = store.ratio("HYG", "TLT", days=252).dropna()
        if not rr.empty:
            rr = rr / rr.iloc[0] * 100
            fig = line_chart([{"x": rr.index, "y": rr.values, "name": "HYG/TLT", "color": GREEN}],
                             height=280, showlegend=False)
            st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
            ce = fi.credit_environment(m)
            st.caption(f"Credit spreads: {ce['direction']}. When HYG underperforms TLT, "
                       f"spreads are widening (risk-off).")

    # ── Real vs nominal / breakeven proxies ────────────────────────────────
    r1, r2 = st.columns(2)
    with r1:
        st.markdown(section_header("REAL vs NOMINAL — TIP / TLT"), unsafe_allow_html=True)
        rr = store.ratio("TIP", "TLT", days=252).dropna()
        if not rr.empty:
            rr = rr / rr.iloc[0] * 100
            fig = line_chart([{"x": rr.index, "y": rr.values, "name": "TIP/TLT", "color": GOLD}],
                             height=240, showlegend=False)
            st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
            st.caption("TIP/TLT rising ≈ rising inflation expectations; falling ≈ rising real yields "
                       "(a historical headwind for growth stocks).")
    with r2:
        st.markdown(section_header("BoC vs FED"), unsafe_allow_html=True)
        us10 = m.get("^TNX", {}).get("close")
        ca_bond_1m = m.get("ZAG.TO", {}).get("return_1m")
        us_bond_1m = m.get("IEF", {}).get("return_1m")
        diverge = "—"
        if ca_bond_1m is not None and us_bond_1m is not None:
            diverge = ("Canada easing faster (CA bonds outperforming)" if ca_bond_1m > us_bond_1m
                       else "US rates leading (US bonds outperforming)")
        st.markdown(
            f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
            f'padding:14px 18px;font-size:13px;line-height:1.7">'
            f'<div style="color:{GREY}">US 10Y proxy: <span style="color:{WHITE};'
            f'font-family:JetBrains Mono,monospace">{fmt_num(us10,2)}%</span></div>'
            f'<div style="color:{GREY}">CA agg bond 1M: <span style="color:{pct_color(ca_bond_1m)};'
            f'font-family:JetBrains Mono,monospace">{fmt_pct(ca_bond_1m)}</span></div>'
            f'<div style="color:{GREY}">US 7-10Y bond 1M: <span style="color:{pct_color(us_bond_1m)};'
            f'font-family:JetBrains Mono,monospace">{fmt_pct(us_bond_1m)}</span></div>'
            f'<div style="margin-top:8px;color:{GOLD};font-size:12px">{diverge}</div>'
            f'<div style="color:{GREY};font-size:11px;margin-top:4px">A wider BoC–Fed policy gap '
            f'typically pressures CAD/USD.</div></div>', unsafe_allow_html=True)

    # ── Financial conditions (FRED NFCI) ───────────────────────────────────
    fci = sig.get("financial_conditions") or {}
    nc = sig.get("macro_nowcast") or {}
    if fci.get("nfci") is not None:
        st.markdown(section_header("FINANCIAL CONDITIONS", "risk", "drives the Growth-at-Risk tail"), unsafe_allow_html=True)
        nfci = fci["nfci"]
        nfci_col = GREEN if nfci < 0 else RED          # negative NFCI = loose/calm
        ddir = fci.get("nfci_dir")
        dlabel = ("tightening" if (ddir or 0) > 0.02 else
                  "easing" if (ddir or 0) < -0.02 else "stable")
        hy, ig = fci.get("hy_oas"), fci.get("ig_oas")
        be = nc.get("breakeven_10y")
        np_, hp = fci.get("nfci_pct"), fci.get("hy_oas_pct")
        nfci_sub = f"{fci.get('label','')} · {dlabel}"
        if np_ is not None:
            nfci_sub += f" · {np_:.0f}th %ile"
        hy_sub = "credit spread" + (f" · {hp:.0f}th %ile" if hp is not None else "")
        st.markdown(
            f'<div style="display:flex;gap:12px;margin:6px 0">'
            f'{stat_card("Financial Conditions (NFCI)", fmt_num(nfci, 2), nfci_sub, nfci_col)}'
            f'{stat_card("US High-Yield OAS", (fmt_num(hy, 2) + "%") if hy is not None else "—", hy_sub, WHITE)}'
            f'{stat_card("US Inv-Grade OAS", (fmt_num(ig, 2) + "%") if ig is not None else "—", "credit spread", WHITE)}'
            f'{stat_card("10Y Breakeven", (fmt_num(be, 2) + "%") if be is not None else "—", "mkt inflation exp.", GOLD)}'
            f'</div>', unsafe_allow_html=True)
        st.caption(f"Chicago Fed National Financial Conditions Index (FRED, as of {fci.get('as_of','—')}). "
                   f"Negative = looser/calmer than average; positive = tighter/stressed.")

        # GDP-weighted (GS-style) FCI — a daily, market-based complement to NFCI.
        gsf = load_gs_fci()
        if gsf.get("composite") is not None:
            comp = gsf["composite"]
            gcol = RED if comp > 0.1 else GREEN if comp < -0.1 else AMBER
            parts = " · ".join(f"{k} {v:+.2f}" for k, v in gsf.get("contributions", {}).items())
            st.markdown(
                f'<div style="display:flex;gap:12px;margin:4px 0">'
                f'{stat_card("GDP-weighted FCI (GS-style)", f"{comp:+.2f}", gsf.get("tone", ""), gcol)}'
                f'{stat_card("Implied growth impulse", f"{gsf.get("growth_impulse"):+.2f}", "≈ pp growth over 1y", gcol)}'
                f'</div>', unsafe_allow_html=True)
            st.caption(f"Daily market-based FCI: z-scored short rate, 10Y real yield, HY credit, equity "
                       f"trend and broad USD, weighted by growth contribution (positive = tighter). "
                       f"Contributions: {parts}.")

        # Cross-asset correlation regime.
        cr = load_correlation()
        if cr.get("avg_pairwise") is not None:
            sb = cr.get("stock_bond")
            sbcol = RED if (sb or 0) > 0.1 else GREEN
            acol = RED if cr.get("rising") else GREY
            st.markdown(
                f'<div style="display:flex;gap:12px;margin:4px 0">'
                f'{stat_card("Stock–Bond Correlation", fmt_num(sb, 2), "bonds hedging equities?" , sbcol)}'
                f'{stat_card("Avg Cross-Asset Corr", fmt_num(cr.get("avg_pairwise"), 2), f"prior {fmt_num(cr.get("avg_prior"),2)}", acol)}'
                f'</div>', unsafe_allow_html=True)
            st.caption(cr.get("read", ""))

        # Stress decomposition: composite + subindices + components
        fs = load_financial_stress()
        if fs.get("composite") is not None:
            d1, d2 = st.columns([1, 1.4])
            comp = fs["composite"]
            comp_col = GREEN if comp < 35 else AMBER if comp < 65 else RED
            with d1:
                sub_chips = ""
                for nm, val in fs.get("subindices", {}).items():
                    if val is None:
                        continue
                    sc = RED if val > 0 else GREEN
                    sub_chips += (f'<div style="display:flex;justify-content:space-between;'
                                  f'padding:3px 0"><span style="color:{GREY};font-size:12px">{nm}</span>'
                                  f'<span style="font-family:JetBrains Mono,monospace;color:{sc}">'
                                  f'{val:+.2f}</span></div>')
                st.markdown(
                    f'<div style="background:{CARD};border:1px solid {comp_col};border-radius:8px;'
                    f'padding:14px 18px"><div style="color:{GREY};font-size:11px;text-transform:uppercase;'
                    f'letter-spacing:0.8px">Composite Stress</div>'
                    f'<div style="font-size:34px;font-weight:700;color:{comp_col};'
                    f'font-family:JetBrains Mono,monospace;line-height:1.1">{comp:.0f}'
                    f'<span style="font-size:14px;color:{GREY}">/100</span></div>'
                    f'<div style="color:{comp_col};font-size:12px;margin-bottom:8px">'
                    f'{fs.get("composite_label","")}</div>'
                    f'<div style="border-top:1px solid #1e1e1e;padding-top:6px">'
                    f'<div style="color:{GOLD};font-size:10px;text-transform:uppercase;'
                    f'letter-spacing:1px;margin-bottom:4px">NFCI subindices</div>{sub_chips}</div></div>',
                    unsafe_allow_html=True)
            with d2:
                bars = ""
                for nm, val in fs.get("components", {}).items():
                    bc = GREEN if val < 35 else AMBER if val < 65 else RED
                    bars += (
                        f'<div style="margin-bottom:8px"><div style="display:flex;'
                        f'justify-content:space-between;font-size:12px;margin-bottom:2px">'
                        f'<span style="color:{WHITE}">{nm}</span>'
                        f'<span style="color:{bc};font-family:JetBrains Mono,monospace">{val:.0f}th</span></div>'
                        f'<div style="background:#0f0f0f;border-radius:4px;height:6px">'
                        f'<div style="width:{val}%;background:{bc};height:6px;border-radius:4px"></div></div></div>')
                st.markdown(
                    f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
                    f'padding:14px 18px"><div style="color:{GOLD};font-size:11px;font-weight:600;'
                    f'text-transform:uppercase;letter-spacing:1px;margin-bottom:8px">'
                    f'Stress components (percentile vs 6y history)</div>{bars}</div>',
                    unsafe_allow_html=True)
            st.caption("Composite = average percentile of NFCI, St. Louis Fed Stress Index, high-yield "
                       "credit spreads and equity volatility. Subindices: positive = above-average risk / "
                       "tighter credit / higher leverage.")

    # ── Macro regime — real growth x inflation quadrant ────────────────────
    st.markdown(section_header("MACRO REGIME — GROWTH × INFLATION", "context", "no return edge since 2007"), unsafe_allow_html=True)
    q1, q2 = st.columns([1, 1])
    with q1:
        st.markdown(regime_badge(sig["macro_regime"], sig["macro_regime_desc"]),
                    unsafe_allow_html=True)
        if sig.get("macro_source") == "FRED":
            st.markdown(_conviction_box(sig, nc), unsafe_allow_html=True)
            st.markdown(_regime_prob_bars(), unsafe_allow_html=True)
            st.markdown(_quadrant_grid(sig["macro_regime"]), unsafe_allow_html=True)
    with q2:
        if nc:
            st.markdown(_nowcast_detail(nc), unsafe_allow_html=True)
        st.markdown(_ensemble_box(), unsafe_allow_html=True)
    if sig.get("macro_source") == "FRED":
        st.caption("Growth axis = Chicago Fed National Activity Index (CFNAI, 0 = trend growth) with "
                   "industrial production and jobless-claims confirmation; inflation axis = core CPI "
                   "year-over-year level and acceleration. All from FRED — point-in-time economic data, "
                   "not price proxies.")
    else:
        st.caption("FRED macro data unavailable — showing the ETF-momentum proxy regime. "
                   "Set FRED_API_KEY to enable the real growth × inflation nowcast.")

    # ── Business cycle: leading / coincident / lagging ─────────────────────
    _cycle_section()

    # ── Nowcasts: inflation before the print + macro momentum ──────────────
    _nowcast_section()

    # ── Market state — WK-means stress intensity ───────────────────────────
    _wk_section()

    # ── Systemic fragility: absorption ratio + turbulence ──────────────────
    _fragility_section()

    # ── Downside risk: recession probability + growth-at-risk ──────────────
    _recession_gar_section()

    # ── Rates plumbing: term premium + net liquidity ───────────────────────
    _plumbing_section()

    # ── Regime → positioning (transitions, All-Weather tilts, vol target) ───
    if sig.get("macro_source") == "FRED":
        _regime_positioning_section()

    # ── Cross-asset carry & trend ──────────────────────────────────────────
    _carry_trend_section()


def _tile(label: str, value: str, sub: str, color: str, evidence: str, note: str = "") -> str:
    return stat_card(label, value, f"{sub}<div style='margin:6px 0 0 -8px'>{evidence_badge(evidence, note)}</div>",
                     color)


def _glance_section(sig: dict) -> None:
    """The handful of readings with a tested edge (or a published track record), first."""
    st.markdown(section_header("MACRO AT A GLANCE — THE NUMBERS THAT MATTER"), unsafe_allow_html=True)
    b, rr, fs = load_cycle_board(), load_recession_risk(), load_financial_stress()
    ol = (load_outlook().get("groups") or {}).get("Asset classes") or {}
    rows, gr = ol.get("rows") or [], ol.get("grades") or {}
    lv = (load_long_validation().get("signals") or {}).get("compass") or {}
    t1, t2 = [], []

    ph = (b or {}).get("phase")
    cyc = gr.get("cycle")
    t1.append(_tile("Cycle phase", ph["phase"], f"{ph['months_in']}m in phase · leading {ph['level']:+.2f}σ, "
                    f"3m {ph['mom']:+.2f}", _PHASE_COL[ph["phase"]], "edge",
                    f"asset-class t {cyc['t']:+.1f}" if cyc else "")
              if ph else stat_card("Cycle phase", "—"))
    p = rr.get("curve_ebp_prob") if rr else None
    t1.append(_tile("Recession odds · 12m", f"{p:.0f}%" if p is not None else "—",
                    "curve + excess bond premium probit" + (" · Sahm TRIGGERED" if rr.get("sahm_triggered") else ""),
                    _prob_col(p), "lit", "Fed Board 2019"))
    c = fs.get("composite") if fs else None
    t1.append(_tile("Financial stress", f"{c:.0f}/100" if c is not None else "—",
                    fs.get("composite_label", "") if fs else "",
                    GREEN if (c or 0) < 35 else AMBER if (c or 0) < 65 else RED, "risk", "GaR tail driver"))
    cs = sig.get("compass_score")
    t1.append(_tile("MacroCompass (risk state)", f"{cs:.0f}/100" if cs is not None else "—",
                    "high = calmer next month, not higher returns",
                    GREEN if (cs or 0) >= 60 else AMBER if (cs or 0) >= 40 else RED, "risk",
                    f"vol IC {lv['vol_ic']:+.2f}, t {lv['vol_t']:+.1f}" if lv else ""))

    spy = next((r for r in rows if r["ticker"] == "SPY"), None)
    vg = gr.get("vol")
    t2.append(_tile("S&P vol forecast · next month", f"{spy['vol']:.0f}%" if spy and spy.get("vol") else "—",
                    "EWMA λ 0.94, annualised", WHITE, "risk", f"R² {vg['r2']:.2f}" if vg else ""))
    ranked = sorted((r for r in rows if r.get("tilt") is not None), key=lambda r: r["tilt"], reverse=True)
    comp = gr.get("composite")
    note = f"t {comp['t']:+.1f}" if comp else ""
    for lbl, pick, col in (("Top asset-class tilt", ranked[:2], GREEN), ("Bottom asset-class tilt", ranked[-2:][::-1], RED)):
        t2.append(_tile(lbl, " · ".join(r["ticker"] for r in pick) or "—",
                        " · ".join(f"{r['label']} {r['tilt']:+.2f}" for r in pick), col, "edge", note))
    t2.append(_tile("Growth × inflation regime", sig.get("macro_regime", "—"),
                    (sig.get("macro_regime_desc") or "")[:48], GOLD, "context"))
    for row in (t1, t2):
        st.markdown(f'<div style="display:flex;gap:12px;margin:6px 0">{"".join(row)}</div>',
                    unsafe_allow_html=True)
    st.caption("Badges say how far each number has been tested. **Return edge** = forecasts next-month relative "
               "returns out-of-sample (|t| ≥ 2). **Risk / vol signal** = forecasts volatility or tail risk, not "
               "direction. **Published model** = an academic or Fed method, not re-graded here. **Context** = "
               "descriptive only. Tilts come from the Outlook grid on Overview (score × 10% ÷ vol). The phase here "
               "uses revised data; its t-stat comes from the first-release version, which agrees about 90% of the "
               "time. Everything below is the full detail.")


def _carry_trend_section() -> None:
    carry, trend = load_carry(), load_trend()
    if not carry and not trend:
        return
    st.markdown(section_header("CROSS-ASSET CARRY & TREND", "lit"), unsafe_allow_html=True)
    a, b = st.columns([1, 1.3])
    with a:
        if carry:
            body = "".join(
                f'<tr><td style="font-weight:600">{r["asset"]}<div style="color:{GREY};font-size:10px">'
                f'{r["detail"]}</div></td>'
                f'<td style="text-align:right;color:{pct_color(r["carry"])}" class="mono">{r["carry"]:+.2f}</td>'
                f'<td style="text-align:right;color:{pct_color(r["roll"])}" class="mono">{r["roll"]:+.2f}</td>'
                f'<td style="text-align:right;color:{pct_color(r["total"])};font-weight:600" class="mono">'
                f'{r["total"]:+.2f}%</td></tr>' for r in carry)
            st.markdown(f'<table class="data-grid" style="width:100%"><thead><tr><th>Carry (ann.)</th>'
                        f'<th style="text-align:right">Carry</th><th style="text-align:right">Roll</th>'
                        f'<th style="text-align:right">Total</th></tr></thead><tbody>{body}</tbody></table>',
                        unsafe_allow_html=True)
            st.caption("Carry = what the position earns if prices don't move (Koijen, Moskowitz, Pedersen & Vrugt, "
                       "JFE 2018 — predicts returns in every asset class, distinct from value/momentum; carry trades "
                       "crash together in recessions). Bond roll-down is a duration × curve-slope estimate. "
                       "Commodity carry needs futures-curve data (not available).")
    with b:
        if trend:
            body = ""
            for r in trend:
                p = r["position"]
                bar = (f'<div style="background:#1e1e1e;height:6px;border-radius:3px;position:relative">'
                       f'<div style="position:absolute;{"left:50%" if p >= 0 else f"right:50%"};'
                       f'width:{min(abs(p), 2) / 2 * 50:.0f}%;height:6px;border-radius:3px;'
                       f'background:{GREEN if p >= 0 else RED}"></div></div>')
                body += (f'<tr><td>{r["asset"]}</td>'
                         f'<td style="text-align:right;color:{pct_color(r["r12_1"])}" class="mono">{r["r12_1"]:+.1f}%</td>'
                         f'<td style="text-align:right" class="mono">{r["blend"]:+.2f}</td>'
                         f'<td style="text-align:right;color:{GREY}" class="mono">{r["vol"]:.0f}%</td>'
                         f'<td style="width:28%">{bar}</td>'
                         f'<td style="text-align:right" class="mono">{p:+.2f}×</td></tr>')
            st.markdown(f'<table class="data-grid" style="width:100%"><thead><tr><th>Trend</th>'
                        f'<th style="text-align:right">12-1m</th><th style="text-align:right">1/3/12 blend</th>'
                        f'<th style="text-align:right">Vol</th><th></th><th style="text-align:right">10%-vol pos.</th>'
                        f'</tr></thead><tbody>{body}</tbody></table>', unsafe_allow_html=True)
            st.caption("Time-series momentum (Moskowitz, Ooi & Pedersen 2012; Hurst, Ooi & Pedersen, a century of "
                       "evidence): blend = average sign of 1/3/12-month returns; position = blend × 10% target vol ÷ "
                       "63-day realized vol, capped at 2×. Caveat: much of TSMOM's historical alpha comes from the "
                       "vol scaling itself (Kim, Tse & Wald).")


_PHASE_COL = {"Expansion": GREEN, "Slowdown": AMBER, "Downturn": RED, "Recovery": "#60a5fa"}


def _cycle_section() -> None:
    b = load_cycle_board()
    if not b:
        return
    st.markdown(section_header("BUSINESS CYCLE — LEADING, COINCIDENT & LAGGING INDICATORS", "edge", "asset-class cycle edge, real-time data"),
                unsafe_allow_html=True)
    c = st.columns(4)
    ph = b.get("phase")
    if ph:
        c[0].markdown(stat_card("Cycle phase (leading)", ph["phase"],
                                f"{ph['months_in']}m in phase · level {ph['level']:+.2f} · 3m mom {ph['mom']:+.2f}",
                                _PHASE_COL[ph["phase"]]), unsafe_allow_html=True)
    for col, g in zip(c[1:], ("Leading", "Coincident", "Lagging")):
        v = b.get(g)
        if v:
            ch = v["chg_3m"]
            col.markdown(stat_card(f"{g} composite", f"{v['z']:+.2f}σ",
                                   f"{v['diffusion']:.0f}% above norm · 3m {ch:+.2f} · {v['as_of']}"
                                   if ch is not None else v["as_of"],
                                   GREEN if v["z"] > 0.25 else RED if v["z"] < -0.25 else WHITE),
                         unsafe_allow_html=True)
    cols = st.columns(3)
    for col, g in zip(cols, ("Leading", "Coincident", "Lagging")):
        body = ""
        for r in (r for r in b["indicators"] if r["group"] == g):
            z, z0 = r["z"], r["z_3m_ago"]
            chg = (f"{r['chg6']:+.1f}%" if r["tf"] == "pct" else
                   f"{r['raw']:.2f}" if r["tf"] == "level" else f"{r['chg6']:+.2f}")
            body += (f'<tr><td style="font-size:12px">{r["label"]}<div style="color:{GREY};font-size:10px">'
                     f'{r["as_of"]}</div></td><td style="text-align:right;color:{GREY}" class="mono">{chg}</td>'
                     f'<td style="text-align:right;color:{GREEN if z > 0.5 else RED if z < -0.5 else WHITE}" '
                     f'class="mono">{z:+.2f}σ</td>'
                     f'<td style="text-align:center">{trend_arrow(z - z0) if z0 is not None else ""}</td></tr>')
        col.markdown(f'<table class="data-grid" style="width:100%"><thead><tr><th>{g}</th>'
                     f'<th style="text-align:right">6m chg</th><th style="text-align:right">z</th>'
                     f'<th></th></tr></thead><tbody>{body}</tbody></table>', unsafe_allow_html=True)
    h = b["history"].loc["2000":]
    fig = line_chart([{"x": h.index, "y": h["Leading"], "name": "Leading", "color": GOLD},
                      {"x": h.index, "y": h["Coincident"], "name": "Coincident", "color": WHITE, "width": 1.5},
                      {"x": h.index, "y": h["Lagging"], "name": "Lagging", "color": GREY, "width": 1.2,
                       "dash": "dot"}], height=260, hlines=[{"y": 0, "label": "10y norm"}])
    st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
    nb, ld = b.get("nber_by_phase", {}), b.get("lead", {})
    nber = " · ".join(f"{k} {v:.0f}%" for k, v in nb.items())
    st.caption("Conference Board-style groups built from public FRED series (the official LEI is proprietary). "
               "Each indicator's 6-month change (curve: level), signed so up = stronger economy, as a z-score vs "
               "its trailing 10 years; arrow = z vs 3 months ago. Composite = average z; % above norm = diffusion. "
               "Phase uses the OECD cycle-clock method on the 3m-smoothed leading composite: above/below norm × "
               "rising/falling. Downturn means below trend and falling, which is not a recession call. "
               f"Share of months in an NBER recession, by phase: {nber}. "
               f"Leading composite peaks in correlation with coincident {ld.get('months', '—')}m ahead "
               f"(r = {ld.get('corr', '—')}). This chart uses revised (final-vintage) data; a "
               "rebuild from first-release (ALFRED) data agrees on the phase about 90% of the time since 1999 with "
               "the same recession mapping, and the backtest below uses that real-time version.")
    _phase_returns_table(ph["phase"] if ph else None)


def _phase_returns_table(current: str | None) -> None:
    d = load_phase_returns()
    if not d:
        return
    phases = d["phases"]
    st.markdown(section_header("WHAT WORKED NEXT — BUCKET RETURNS BY CYCLE PHASE", "risk", "sorts vol more than returns"), unsafe_allow_html=True)
    for tab, (g, rows) in zip(st.tabs(list(d["groups"])), d["groups"].items()):
        head = "".join(f'<th style="text-align:right;{"color:" + GOLD if p == current else ""}">'
                       f'{p}{" ◀" if p == current else ""}</th>' for p in phases)
        body = ""
        for r in rows:
            cells = ""
            for p in phases:
                v = r["by_phase"].get(p)
                if not v:
                    cells += f'<td style="text-align:right;color:{GREY}">—</td>'
                    continue
                x, t = (v["excess"], v["t"]) if v["excess"] is not None else (v["mean"], None)
                strong = t is not None and abs(t) >= 2
                col = (GREEN if x > 0 else RED) if strong or t is None else GREY
                tip = (f'mean {v["mean"]:+.2f}%/mo · hit {v["hit"]}% · vol {v["vol"]}% · n={v["n"]}'
                       + (f' · t {t:+.1f}' if t is not None else ""))
                bg = f"background:{CARD};" if p == current else ""
                cells += (f'<td title="{tip}" class="mono" style="text-align:right;{bg}color:{col};'
                          f'{"font-weight:700" if strong else ""}">{x:+.2f}'
                          f'<span style="color:{GREY};font-size:10px"> {v["vol"]:.0f}v</span></td>')
            body += (f'<tr><td style="font-size:12px">{r["label"]} <span style="color:{GREY};font-size:10px">'
                     f'{r["ticker"]} · {r["since"]}+</span></td>{cells}</tr>')
        tab.markdown(f'<table class="data-grid" style="width:100%"><thead><tr><th>{g}</th>{head}</tr></thead>'
                     f'<tbody>{body}</tbody></table>', unsafe_allow_html=True)
    st.caption("Average next-month return in excess of SPY (% per month; SPY row is its absolute return), grouped "
               "by the cycle phase known at the time: rebuilt from first-release (ALFRED) data wherever a vintage "
               "exists, with a one-month publication lag; small figure = annualised vol. "
               "Bold/coloured only where |t| ≥ 2; hover a cell for mean, hit rate, n and t. Non-overlapping "
               f"months from each ETF's inception (shown) through {d['as_of']}. Phase sorts risk more than "
               "return: equities still averaged positive in Downturn because markets price the phase before the "
               "data confirm it. The clearest pattern is in Expansion, where bonds, credit, TIPS and gold all "
               "lagged SPY (t −2 to −3.5). Expect a few |t| ≥ 2 cells by chance across this many, so treat "
               "isolated ones as noise and read it as a tilt, not a signal.")


def _nowcast_section() -> None:
    inf, mom = load_inflation_nowcast(), load_macro_momentum()
    if not inf and not mom:
        return
    st.markdown(section_header("NOWCASTS — INFLATION BEFORE THE PRINT & MACRO MOMENTUM", "lit"),
                unsafe_allow_html=True)
    a, b = st.columns(2)
    with a:
        if inf:
            c = st.columns(3)
            c[0].markdown(stat_card(f"Headline CPI {inf['target']}", f"{inf['headline_mm']:+.2f}% m/m",
                                    f"≈ {inf['headline_yoy']:.2f}% y/y (last {inf['last_headline_yoy']:.2f}%)"
                                    if inf.get("headline_yoy") is not None else "", WHITE), unsafe_allow_html=True)
            c[1].markdown(stat_card(f"Core CPI {inf['target']}", f"{inf['core_mm']:+.2f}% m/m",
                                    f"≈ {inf['core_yoy']:.2f}% y/y (last {inf['last_core_yoy']:.2f}%)"
                                    if inf.get("core_yoy") is not None else "", WHITE), unsafe_allow_html=True)
            c[2].markdown(stat_card("Gasoline MTD", f"{inf['gas_mm']:+.1f}%",
                                    f"{inf['gas_weeks']} weekly prints vs {inf['last_month']}",
                                    RED if inf["gas_mm"] > 0 else GREEN), unsafe_allow_html=True)
            st.caption("Cleveland Fed method (Knotek & Zaman), simplified: core and food = trailing 12-month average "
                       "monthly change; gasoline = month-to-date retail prices — the fast-moving piece. Beats lagged CPI "
                       "for headline inflation; the regime's inflation axis still uses released data.")
    with b:
        if mom:
            rows = ""
            for v in mom["indicators"].values():
                z = v["z"]
                rows += (f'<tr><td style="font-size:12px">{v["label"]}</td><td style="text-align:right;'
                         f'color:{GREEN if z > 0.5 else RED if z < -0.5 else GREY}" class="mono">{z:+.2f}σ</td></tr>')
            tilts = " · ".join(
                f'{k}: <b style="color:{GREEN if t > 0.25 else RED if t < -0.25 else GREY}">{t:+.2f}</b>'
                for k, t in mom["tilts"].items())
            st.markdown(f'<table class="data-grid" style="width:100%"><thead><tr><th>Fundamental trend</th>'
                        f'<th style="text-align:right">z</th></tr></thead><tbody>{rows}</tbody></table>'
                        f'<div style="margin-top:6px;font-size:12px;color:{GREY}">Implied tilts — {tilts}</div>',
                        unsafe_allow_html=True)
            st.caption("Macro momentum (Brooks/AQR 2017; 'Economic Trend' 2024): 3–12m trends in fundamentals, "
                       "standardised vs their own history, mapped to assets — equities like improving growth, easing "
                       "policy, a softer USD and positive risk sentiment; duration likes the opposite. GDPNow/CFNAI "
                       "revisions act as a model-based economic-surprise gauge.")


def _fragility_section() -> None:
    f = load_fragility()
    if not f:
        return
    st.markdown(section_header("SYSTEMIC FRAGILITY — ABSORPTION RATIO & TURBULENCE", "lit"), unsafe_allow_html=True)
    c = st.columns(4)
    sh = f.get("ar_shift")
    c[0].markdown(stat_card("Absorption ratio", f"{f['absorption']:.2f}",
                            f"top {f['n_pc']} of {f['n_assets']} PCs", WHITE), unsafe_allow_html=True)
    c[1].markdown(stat_card("AR shift (15d vs 1y)", f"{sh:+.2f}σ" if sh is not None else "—",
                            "≥ +1σ = coupling rising fast", RED if (sh or 0) >= 1 else AMBER if (sh or 0) >= 0.5 else GREEN),
                  unsafe_allow_html=True)
    c[2].markdown(stat_card("Turbulence (20d avg)", f"{f['turb_20d']:.1f}",
                            f"normal ≈ {f['turb_expected']} · {f['turb_20d_pct']:.0f}th pct",
                            RED if f["turb_20d_pct"] >= 80 else AMBER if f["turb_20d_pct"] >= 60 else GREEN),
                  unsafe_allow_html=True)
    c[3].markdown(stat_card("Turbulence (today)", f"{f['turbulence']:.1f}", "Mahalanobis distance", WHITE),
                  unsafe_allow_html=True)
    h = f["history"].dropna()
    fig = line_chart([{"x": h.index, "y": h["absorption"], "name": "Absorption ratio", "color": GOLD, "width": 1.5}],
                     height=220, showlegend=False)
    st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
    st.caption("State Street research. Absorption ratio (Kritzman, Li, Page & Rigobon 2011): share of cross-asset "
               "variance captured by the top fifth of principal components across 15 assets — high and rising means "
               "markets are tightly coupled and shocks spread fast (most major US drawdowns were preceded by spikes). "
               "Turbulence (Kritzman & Li 2010): how unusual today's cross-asset moves are vs the past year.")


def _prob_col(p: float | None) -> str:
    if p is None:
        return GREY
    return RED if p >= 40 else AMBER if p >= 20 else GREEN


def _fan_html(q: dict, unit: str = "%") -> str:
    """5/25/50/75/95 quantile strip as a compact horizontal fan."""
    lo, hi = q["q5"], q["q95"]
    span = (hi - lo) or 1.0
    def x(v):
        return (v - lo) / span * 100
    return (f'<div style="position:relative;height:26px;margin:6px 0 2px 0">'
            f'<div style="position:absolute;top:10px;left:0;right:0;height:6px;background:#1e1e1e;border-radius:3px"></div>'
            f'<div style="position:absolute;top:10px;left:{x(q["q25"]):.0f}%;width:{x(q["q75"]) - x(q["q25"]):.0f}%;'
            f'height:6px;background:{GOLD};opacity:.55;border-radius:3px"></div>'
            f'<div style="position:absolute;top:4px;left:calc({x(q["q50"]):.0f}% - 1px);width:2px;height:18px;background:{WHITE}"></div>'
            f'</div><div style="display:flex;justify-content:space-between;font-size:11px;color:{GREY}" class="mono">'
            f'<span style="color:{RED}">5th {q["q5"]:+.1f}{unit}</span><span>median {q["q50"]:+.1f}{unit}</span>'
            f'<span style="color:{GREEN}">95th {q["q95"]:+.1f}{unit}</span></div>')


def _recession_gar_section() -> None:
    rr, gar = load_recession_risk(), load_growth_at_risk()
    if not rr and not gar:
        return
    st.markdown(section_header("DOWNSIDE RISK — RECESSION PROBABILITY & GROWTH-AT-RISK", "lit"),
                unsafe_allow_html=True)
    if rr:
        c = st.columns(4)
        p = rr.get("curve_prob")
        c[0].markdown(stat_card("Curve probit (12m)", f"{p:.0f}%" if p is not None else "—",
                                f"10Y−3M {rr.get('curve_spread', 0):+.2f} · fit since {rr.get('curve_since')}",
                                _prob_col(p)), unsafe_allow_html=True)
        p = rr.get("curve_ebp_prob")
        c[1].markdown(stat_card("Curve + EBP probit", f"{p:.0f}%" if p is not None else "—",
                                f"EBP {rr.get('ebp', 0):+.2f} ({rr.get('ebp_month', '—')})", _prob_col(p)),
                      unsafe_allow_html=True)
        p = rr.get("fed_ebp_prob")
        c[2].markdown(stat_card("Fed Board EBP model", f"{p:.0f}%" if p is not None else "—",
                                "Favara–Gilchrist–Lewis–Zakrajšek", _prob_col(p)), unsafe_allow_html=True)
        sv = rr.get("sahm")
        c[3].markdown(stat_card("Sahm rule (real-time)", f"{sv:.2f}" if sv is not None else "—",
                                "TRIGGERED (≥0.50)" if rr.get("sahm_triggered") else "not triggered (<0.50)",
                                RED if rr.get("sahm_triggered") else GREEN), unsafe_allow_html=True)
        st.caption("Probability of an NBER recession starting within 12 months. The curve probit is the NY Fed "
                   "/ Estrella–Mishkin model re-fit on 1982+ data; adding the Excess Bond Premium (credit-market "
                   "risk appetite, Gilchrist–Zakrajšek) is the pairing a 2019 Fed Board staff study found best "
                   "out-of-sample. Sahm = 3m-avg unemployment vs its 12m low — a coincident confirmation, not a lead.")
    if gar.get("gdp") or gar.get("spx"):
        g1, g2 = st.columns(2)
        for col, key, title, unc in (
                (g1, "gdp", "Next-year real GDP growth", f'unconditional median {gar.get("gdp_median_unconditional", 0):+.1f}%'),
                (g2, "spx", "Next-12m S&P 500 return", f'unconditional 5th pct {gar.get("spx_q5_unconditional", 0):+.1f}%')):
            q = gar.get(key)
            if not q:
                continue
            col.markdown(
                f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;padding:12px 16px">'
                f'<div style="color:{GOLD};font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:1px">'
                f'Growth-at-Risk — {title}</div>{_fan_html(q)}'
                f'<div style="color:{GREY};font-size:11px;margin-top:4px">Given NFCI {gar["nfci"]:+.2f} '
                f'({gar["nfci_date"]}) · {unc} · n={q["n"]} since {q["since"]}</div></div>',
                unsafe_allow_html=True)
        st.caption("Quantile regressions (Adrian, Boyarchenko & Giannone, AER 2019): the distribution of next-year "
                   "outcomes conditional on today's Chicago Fed NFCI (GDP model also conditions on trailing growth). "
                   "Tighter conditions drag the 5th percentile down far more than the median — the bar shows the "
                   "5–95% range, gold = 25–75%, white = median.")


def _plumbing_section() -> None:
    tp, nl = load_term_premium(), load_net_liquidity()
    if not tp and not nl:
        return
    st.markdown(section_header("RATES PLUMBING — TERM PREMIUM & FED NET LIQUIDITY", "context"), unsafe_allow_html=True)
    a, b = st.columns(2)
    with a:
        if tp:
            c = st.columns(3)
            c[0].markdown(stat_card("10Y term premium", f"{tp['tp10']:.2f}%",
                                    f"{tp['pct']:.0f}th pct since {tp['since']}", WHITE), unsafe_allow_html=True)
            ch = tp.get("chg_1m")
            c[1].markdown(stat_card("1-month change", f"{ch:+.2f}" if ch is not None else "—", "pp",
                                    RED if (ch or 0) > 0 else GREEN), unsafe_allow_html=True)
            c[2].markdown(stat_card("Expected-path part", f"{tp.get('expected_path', 0):.2f}%",
                                    f"of the {tp.get('y10', 0):.2f}% 10Y", WHITE), unsafe_allow_html=True)
            h = tp["history"].loc[tp["history"].index[-1] - pd.DateOffset(years=10):]
            fig = line_chart([{"x": h.index, "y": h.values, "name": "Term premium", "color": GOLD, "width": 1.5}],
                             height=220, showlegend=False, hlines=[{"y": 0, "label": "0", "color": GREY}])
            st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
            st.caption("Kim–Wright (Fed Board) 10-year term premium: the extra yield for holding duration over rolling "
                       "short bills. Rising = bond risk premium rebuilding (a headwind for long-duration assets). "
                       "Expected path = 10Y yield − term premium.")
    with b:
        if nl:
            c = st.columns(3)
            c[0].markdown(stat_card("Net liquidity", f"${nl['net'] / 1000:.2f}T",
                                    f"as of {nl['as_of']}", WHITE), unsafe_allow_html=True)
            for i, (lbl, k) in enumerate((("4-week change", "chg_4w"), ("13-week change", "chg_13w")), start=1):
                v = nl.get(k)
                c[i].markdown(stat_card(lbl, f"{v:+,.0f}bn" if v is not None else "—", "",
                                        GREEN if (v or 0) > 0 else RED), unsafe_allow_html=True)
            h = nl["history"].loc[nl["history"].index[-1] - pd.DateOffset(years=5):] / 1000
            fig = line_chart([{"x": h.index, "y": h.values, "name": "Net liquidity ($T)", "color": GOLD,
                               "width": 1.5}], height=220, showlegend=False)
            st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
            st.caption(f"Fed total assets ${nl['fed_assets'] / 1000:.2f}T − Treasury General Account "
                       f"${nl['tga']:,.0f}bn − ON reverse repo ${nl['rrp']:,.0f}bn; bank reserves "
                       f"${(nl.get('reserves') or 0) / 1000:.2f}T. A widely watched practitioner heuristic for "
                       f"cash available to risk markets — its predictive power is debated; read alongside reserves.")


def _wk_section() -> None:
    s = (load_ensemble().get("stress") or {})
    h = load_wk_history()
    if not s.get("state") or h.empty:
        return
    st.markdown(section_header("MARKET STATE — WK-MEANS STRESS INTENSITY", "lit"), unsafe_allow_html=True)

    stressed = s["state"] == "STRESSED"
    flip = h["stressed"].to_numpy()[::-1] != stressed  # True where the state differed
    streak = max(int(flip.argmax()) if flip.any() else len(flip), 1)
    def chg(v):
        return f'{v:+.2f}', (RED if v > 0 else GREEN if v < 0 else GREY)
    c = st.columns(4)
    c[0].markdown(stat_card("Stress intensity", f'{s["intensity"]:.2f}', s["state"],
                            RED if stressed else GREEN), unsafe_allow_html=True)
    v, col = chg(s["chg_1d"])
    c[1].markdown(stat_card("1-day change", v, "vs yesterday's window", col), unsafe_allow_html=True)
    v, col = chg(s["chg_5d"])
    c[2].markdown(stat_card("5-day change", v, "vs a week ago", col), unsafe_allow_html=True)
    c[3].markdown(stat_card("Days in state", f"{streak:,}", f"{s['state'].lower()} streak", WHITE),
                  unsafe_allow_html=True)

    rng = st.radio("Range", ["1Y", "5Y", "20Y", "Max"], horizontal=True, index=1,
                   key="wk_range", label_visibility="collapsed")
    if rng != "Max":
        h = h[h["date"] >= h["date"].iloc[-1] - pd.DateOffset(years=int(rng[:-1]))]
    fig = line_chart([{"x": h["date"], "y": h["intensity"], "name": "Stress intensity",
                       "color": GOLD, "width": 1.5}],
                     height=300, showlegend=False,
                     hlines=[{"y": 0, "label": "Calm", "color": GREEN},
                             {"y": 1, "label": "Typical stress", "color": RED}])
    st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
    st.caption(f"Wasserstein k-means on rolling 20-day S&P 500 return distributions "
               f"({s.get('source')} since {s.get('since')}). 0 = calm-cluster centre, "
               f"1 = typical stressed-cluster centre; above 1 = worse than a typical stress spell "
               f"(COVID peaked ≈6, 2008 ≈5.5). Red change = moving toward stress.")


def _ensemble_box() -> str:
    e = load_ensemble()
    if not e.get("consensus"):
        return ""
    col = GREEN if e.get("unanimous") else AMBER
    def chip(lbl, reg):
        return (f'<div style="display:flex;justify-content:space-between;padding:3px 0;'
                f'border-bottom:1px solid #1e1e1e"><span style="color:{GREY};font-size:12px">{lbl}</span>'
                f'<span style="color:{WHITE};font-size:12px">{_REGIME_SHORT.get(reg, reg or "—")}</span></div>')
    status = ("economic data & market prices agree" if e.get("unanimous")
              else "data and prices split — nowcast leads" if e.get("split") else "one read available")
    mp = e.get("model_prob")
    model_lbl = f'{_REGIME_SHORT.get(e.get("model"), e.get("model") or "—")}' + (f" · {mp:.0f}%" if mp else "")
    s = e.get("stress") or {}
    stress_row = ""
    if s.get("state"):
        scol = RED if s["state"] == "STRESSED" else GREEN
        stress_row = (
            f'<div style="margin-top:6px;color:{GREY};font-size:12px">Market state (WK-means): '
            f'<b style="color:{scol}">{s["state"]}</b> · stress intensity {s["intensity"]:.2f} '
            f'<span style="font-size:11px">(0 = calm, 1 = typical stress)</span> '
            f'<span style="font-size:11px">(calm ≈{s["calm_vol"]}% vol, stressed ≈{s["stress_vol"]}% · '
            f'{s.get("source", "SPY")} since {s.get("since", "—")})'
            f'</span></div>')
    return (
        f'<div style="background:{CARD};border:1px solid {col};border-radius:8px;padding:12px 16px;'
        f'margin-top:10px"><div style="display:flex;justify-content:space-between;align-items:baseline;'
        f'margin-bottom:6px"><span style="color:{GOLD};font-size:10px;font-weight:600;'
        f'text-transform:uppercase;letter-spacing:1px">Regime ensemble</span>'
        f'<span style="color:{col};font-size:11px">{status}</span></div>'
        f'{chip("FRED nowcast", e.get("fred"))}{chip("ETF-momentum proxy", e.get("proxy"))}'
        f'<div style="display:flex;justify-content:space-between;padding:3px 0;color:{GREY};font-size:11px">'
        f'<span>Nowcast confidence (prob. model — trained on the nowcast, not a vote)</span>'
        f'<span>{model_lbl}</span></div>'
        f'<div style="margin-top:6px;color:{GOLD};font-size:12px">Consensus: '
        f'<b>{_REGIME_SHORT.get(e.get("consensus"), e.get("consensus"))}</b></div>{stress_row}</div>')


def _regime_positioning_section() -> None:
    tr = load_regime_transitions()
    al = load_allocation()
    if not tr and not al.get("tilts"):
        return
    st.markdown(section_header("REGIME → POSITIONING", "context"), unsafe_allow_html=True)
    p1, p2 = st.columns([1, 1.2])
    with p1:
        if tr:
            nxt = tr.get("next_period", {})
            order = sorted(nxt.items(), key=lambda kv: kv[1], reverse=True)
            bars = ""
            for reg, p in order:
                col = GOLD if reg == tr.get("current") else GREY
                bars += (f'<div style="margin-bottom:6px"><div style="display:flex;'
                         f'justify-content:space-between;font-size:11px;margin-bottom:2px">'
                         f'<span style="color:{WHITE}">{_REGIME_SHORT.get(reg, reg)}</span>'
                         f'<span style="font-family:JetBrains Mono,monospace;color:{col}">{p:.0f}%</span></div>'
                         f'<div style="background:#0f0f0f;border-radius:4px;height:6px">'
                         f'<div style="width:{p}%;background:{col};height:6px;border-radius:4px"></div></div></div>')
            st.markdown(
                f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;padding:12px 16px">'
                f'<div style="color:{GOLD};font-size:10px;font-weight:600;text-transform:uppercase;'
                f'letter-spacing:1px;margin-bottom:2px">Where the regime goes next (~1 month)</div>'
                f'<div style="color:{GREY};font-size:11px;margin-bottom:8px">'
                f'{tr.get("change_prob",0):.0f}% chance of a regime change · expected duration '
                f'~{tr.get("expected_duration_days","?")} trading days</div>{bars}</div>',
                unsafe_allow_html=True)
        vt = al.get("vol") or {}
        if vt.get("exposure") is not None:
            ec = GREEN if vt["exposure"] > 1.05 else RED if vt["exposure"] < 0.95 else WHITE
            st.markdown(
                f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
                f'padding:12px 16px;margin-top:10px"><div style="display:flex;justify-content:space-between;'
                f'align-items:baseline"><span style="color:{GOLD};font-size:10px;font-weight:600;'
                f'text-transform:uppercase;letter-spacing:1px">Vol-target exposure</span>'
                f'<span style="font-family:JetBrains Mono,monospace;color:{ec};font-size:20px">'
                f'{vt["exposure"]:.2f}×</span></div>'
                f'<div style="color:{GREY};font-size:11px;margin-top:4px">Realised vol {vt["current_vol"]:.0f}% '
                f'vs {vt["target_vol"]:.0f}% target — {vt.get("read","")}.</div></div>',
                unsafe_allow_html=True)
    with p2:
        tilts = (al.get("tilts") or {}).get("tilts", {})
        if tilts:
            rows = ""
            for asset, tv in tilts.items():
                pct = abs(tv) / 2 * 50  # half-width, ±2 = full
                col = GREEN if tv > 0.1 else RED if tv < -0.1 else GREY
                side = "left:50%" if tv >= 0 else "right:50%"
                rows += (
                    f'<div style="margin-bottom:7px"><div style="display:flex;justify-content:space-between;'
                    f'font-size:12px;margin-bottom:2px"><span style="color:{WHITE}">{asset}</span>'
                    f'<span style="font-family:JetBrains Mono,monospace;color:{col}">{tv:+.1f}</span></div>'
                    f'<div style="position:relative;background:#0f0f0f;border-radius:4px;height:8px">'
                    f'<div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:{BORDER}"></div>'
                    f'<div style="position:absolute;{side};top:0;height:8px;width:{pct}%;background:{col};'
                    f'border-radius:4px"></div></div></div>')
            st.markdown(
                f'<div style="background:{CARD};border:1px solid {GOLD};border-radius:8px;padding:12px 16px">'
                f'<div style="color:{GOLD};font-size:10px;font-weight:600;text-transform:uppercase;'
                f'letter-spacing:1px;margin-bottom:8px">All-Weather tilts (probability-blended)</div>'
                f'{rows}</div>', unsafe_allow_html=True)
    st.caption("Positioning read, not advice: forward regime distribution from the estimated Markov "
               "transition matrix; asset-class tilts are the All-Weather environment map blended by the "
               "live regime probabilities (−2 strong underweight … +2 strong overweight); vol-target "
               "scales gross exposure toward a ~12% risk budget.")


def _slope_tile(label: str, val, good_positive=True) -> str:
    if val is None:
        col, txt = GREY, "—"
    else:
        col = (GREEN if val > 0 else RED) if good_positive else (RED if val < 0 else GREEN)
        txt = f"{val:+.2f}"
    return (f'<div style="flex:1;background:{CARD};border:1px solid {BORDER};border-radius:8px;'
            f'padding:10px 12px;text-align:center"><div style="color:{GREY};font-size:10px;'
            f'text-transform:uppercase;letter-spacing:0.6px">{label}</div>'
            f'<div style="font-family:JetBrains Mono,monospace;font-size:20px;color:{col}">{txt}</div></div>')


def _treasury_curve_section() -> None:
    curve, an = load_treasury_curve()
    if not curve:
        return
    st.markdown(section_header("US TREASURY CURVE — FULL TERM STRUCTURE (FMP)", "context"), unsafe_allow_html=True)
    c1, c2 = st.columns([1.5, 1])
    with c1:
        xs = [p["tenor"] for p in curve]
        ys = [p["yield"] for p in curve]
        fig = line_chart([{"x": xs, "y": ys, "name": "UST yield", "color": GOLD}], height=280,
                         showlegend=False)
        fig.update_traces(mode="lines+markers")
        st.plotly_chart(fig, width='stretch', config={"displayModeBar": False})
        st.caption("Full daily Treasury curve across 12 tenors (1M→30Y). Shape reads growth/policy "
                   "expectations; a humped/kinked front end flags near-term policy tension.")
    with c2:
        st.markdown(f'<div style="display:flex;flex-direction:column;gap:8px">'
                    f'{_slope_tile("2s10s", an.get("2s10s"))}'
                    f'{_slope_tile("3M–10Y", an.get("3m10y"))}'
                    f'{_slope_tile("5s30s", an.get("5s30s"))}'
                    f'{_slope_tile("Curvature (2·5Y−2Y−10Y)", an.get("curvature"), good_positive=False)}'
                    f'</div>', unsafe_allow_html=True)
        st.caption("Positive slopes = normal/steepening (risk-on, growth). Curvature > 0 = belly "
                   "cheap (policy-tightening pricing).")
    rp = load_rate_paths()
    fed = rp.get("fed") or {}
    gdp = rp.get("gdpnow")
    if fed.get("policy") is not None:
        st.markdown(
            f'<div style="display:flex;gap:12px;margin:6px 0">'
            f'{stat_card("Fed Funds (effective)", _pct(fed.get("policy")), "current policy", WHITE)}'
            f'{stat_card("1Y Treasury", _pct(fed.get("y1")), "≈ avg rate next 12m", GOLD)}'
            f'{stat_card("Market rate path", (f"{fed.get("spread_1y_bp"):+d} bp" if fed.get("spread_1y_bp") is not None else "—"), "1Y vs policy", pct_color(-(fed.get("spread_1y_bp") or 0)))}'
            f'{stat_card("GDPNow", (_pct(gdp) if gdp is not None else "—"), f"Atlanta Fed · {rp.get("gdpnow_asof","—")}", GREEN if (gdp or 0) > 1 else AMBER)}'
            f'</div>', unsafe_allow_html=True)
        st.caption(f"Rate path is curve-implied (Treasuries embed a term premium, so this is a bias, "
                   f"not an OIS-precise cut count): {fed.get('read','')}. GDPNow = the Atlanta Fed's "
                   f"real-time GDP nowcast.")


def _rates_conditions_section() -> None:
    ex = load_rates_extras()
    inf, fund = ex["inflation"], ex["funding"]
    move = load_metrics().get("^MOVE", {}).get("close")
    st.markdown(section_header("REAL YIELDS · INFLATION EXPECTATIONS · FUNDING", "context"), unsafe_allow_html=True)
    ry10 = inf.get("real_yield_10y")
    ry_chg = inf.get("real_yield_10y_1m_chg")
    ry_sub = ("rising — growth headwind" if (ry_chg or 0) > 0.05 else
              "falling — supports gold/growth" if (ry_chg or 0) < -0.05 else "flat")
    tiles = "".join([
        stat_card("10Y Real Yield (TIPS)", _pct(ry10), ry_sub, RED if (ry_chg or 0) > 0 else GREEN),
        stat_card("5Y Breakeven", _pct(inf.get("breakeven_5y")), "market inflation exp.", GOLD),
        stat_card("10Y Breakeven", _pct(inf.get("breakeven_10y")), "market inflation exp.", GOLD),
        stat_card("5y5y Forward", _pct(inf.get("forward_5y5y")), "long-run inflation anchor", GOLD),
    ])
    st.markdown(f'<div style="display:flex;gap:12px;margin:6px 0">{tiles}</div>', unsafe_allow_html=True)
    move_col = RED if (move or 0) > 120 else AMBER if (move or 0) > 100 else GREEN
    tiles2 = "".join([
        stat_card("30-Day SOFR", _pct(fund.get("sofr_30d")), "secured funding rate", WHITE),
        stat_card("MOVE Index", fmt_num(move, 1) if move else "—", "rates volatility (bond VIX)", move_col),
        stat_card("Broad USD", fmt_num(fund.get("usd_broad"), 1), f"1M {fmt_pct(fund.get('usd_broad_1m_chg'))}",
                  pct_color(-(fund.get("usd_broad_1m_chg") or 0))),
    ])
    st.markdown(f'<div style="display:flex;gap:12px;margin:6px 0">{tiles2}</div>', unsafe_allow_html=True)
    st.caption("Real yields (nominal − TIPS) are the true driver behind gold and long-duration growth. "
               "5y5y forward is the market's long-run inflation anchor. MOVE = the bond market's VIX; "
               "rising MOVE + widening credit is the classic stress combination.")


def _credit_curve_section() -> None:
    cc = load_rates_extras()["credit"]
    rows = cc.get("curve") or []
    if not rows:
        return
    st.markdown(section_header("CREDIT CURVE — OAS BY RATING (FRED / ICE BofA)", "context"), unsafe_allow_html=True)
    head = ("<tr><th>Rating</th><th style='text-align:right'>OAS (%)</th>"
            "<th style='text-align:right'>Δ 1M</th><th style='text-align:right'>Percentile (6y)</th>"
            "<th>Positioning</th></tr>")
    body = ""
    for r in rows:
        p = r.get("pct")
        pcol = RED if (p or 50) >= 80 else GREEN if (p or 50) <= 20 else WHITE
        read = ("wide — cheap/stressed" if (p or 50) >= 80 else
                "tight — rich/complacent" if (p or 50) <= 20 else "mid-range")
        body += (f'<tr><td style="font-weight:600">{r["rating"]}</td>'
                 f'<td style="text-align:right" class="mono">{fmt_num(r["oas"],2)}</td>'
                 f'<td style="text-align:right;color:{pct_color(-(r.get("chg_1m") or 0))}" class="mono">{r.get("chg_1m"):+.2f}</td>'
                 f'<td style="text-align:right;color:{pcol}" class="mono">{fmt_num(p,0)}th</td>'
                 f'<td style="color:{pcol};font-size:12px">{read}</td></tr>')
    st.markdown(f'<table class="data-grid" style="width:100%"><thead>{head}</thead>'
                f'<tbody>{body}</tbody></table>', unsafe_allow_html=True)
    st.caption("Spread widening lowest-quality first (CCC) is the early tell of credit-cycle turns. "
               "Percentile vs 6-year history: high = spreads wide/cheap, low = tight/complacent.")


def _canada_section(m: dict) -> None:
    b = load_boc()
    if b.get("policy_rate") is None and b.get("usdcad") is None:
        return
    st.markdown(section_header("CANADA — BoC, GoC CURVE & CAD", "context"), unsafe_allow_html=True)
    spread = b.get("goc_ust_10y_spread")
    cad_read = ("GoC yields below US — a structural CAD headwind" if (spread or 0) < 0
                else "GoC yields above US — CAD-supportive")
    tiles = "".join([
        stat_card("BoC Policy Rate", _pct(b.get("policy_rate")), "target overnight", WHITE),
        stat_card("GoC 2s10s", fmt_num(b.get("goc_2s10s"), 2), "curve slope",
                  GREEN if (b.get("goc_2s10s") or 0) > 0 else RED),
        stat_card("GoC−UST 10Y", fmt_num(spread, 2), "rate differential",
                  GREEN if (spread or 0) > 0 else RED),
        stat_card("USD/CAD", fmt_num(b.get("usdcad"), 4),
                  f"1M {fmt_num(b.get('usdcad_1m_chg'), 3)}", WHITE),
    ])
    st.markdown(f'<div style="display:flex;gap:12px;margin:6px 0">{tiles}</div>', unsafe_allow_html=True)
    bp = (load_rate_paths().get("boc") or {})
    boc_read = f" BoC path: {bp.get('read','')}." if bp.get("read") and bp.get("read") != "—" else ""
    st.caption(f"Government-of-Canada curve (2/5/10Y), CORRA {fmt_num(b.get('corra'),2)}%, and CAD from "
               f"the Bank of Canada. {cad_read}.{boc_read} The BoC–Fed rate gap is the dominant CAD "
               f"driver (as of {b.get('as_of','—')}).")


def _pct(v) -> str:
    return (fmt_num(v, 2) + "%") if v is not None else "—"


_REGIME_SHORT = {"GOLDILOCKS": "Goldilocks", "REFLATION": "Reflation",
                 "STAGFLATION": "Stagflation", "DEFLATION RISK": "Deflation"}


def _regime_prob_bars() -> str:
    rp = load_regime_probs()
    probs = rp.get("probabilities")
    if not probs:
        return ""
    order = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    bars = ""
    for reg, p in order:
        col = GOLD if p == order[0][1] else GREY
        bars += (
            f'<div style="margin-bottom:6px"><div style="display:flex;justify-content:space-between;'
            f'font-size:11px;margin-bottom:2px"><span style="color:{WHITE}">{_REGIME_SHORT.get(reg, reg)}</span>'
            f'<span style="font-family:JetBrains Mono,monospace;color:{col}">{p:.0f}%</span></div>'
            f'<div style="background:#0f0f0f;border-radius:4px;height:6px">'
            f'<div style="width:{p}%;background:{col};height:6px;border-radius:4px"></div></div></div>')
    return (
        f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
        f'padding:12px 16px;margin-top:10px">'
        f'<div style="color:{GOLD};font-size:10px;font-weight:600;text-transform:uppercase;'
        f'letter-spacing:1px;margin-bottom:6px">Regime probabilities '
        f'<span style="color:{GREY};font-weight:400;text-transform:none">'
        f'(Gaussian-Bayes + persistence, n={rp.get("n_train","?")})</span></div>{bars}</div>')


def _axis_bar(label: str, score: float | None, pos_word: str, neg_word: str) -> str:
    """Bipolar -1..+1 axis bar centred at zero."""
    s = 0.0 if score is None else max(-1.0, min(1.0, score))
    pct = abs(s) * 50  # half-width
    col = GREEN if s > 0 else RED if s < 0 else GREY
    side = "left:50%" if s >= 0 else f"right:50%"
    val = "—" if score is None else f"{score:+.2f}"
    return (
        f'<div style="margin:6px 0"><div style="display:flex;justify-content:space-between;'
        f'font-size:11px;margin-bottom:2px"><span style="color:{GREY}">{label}</span>'
        f'<span style="font-family:JetBrains Mono,monospace;color:{col}">{val}</span></div>'
        f'<div style="position:relative;background:#0f0f0f;border-radius:4px;height:8px">'
        f'<div style="position:absolute;left:50%;top:0;bottom:0;width:1px;background:{BORDER}"></div>'
        f'<div style="position:absolute;{side};top:0;height:8px;width:{pct}%;background:{col};'
        f'border-radius:4px"></div></div>'
        f'<div style="display:flex;justify-content:space-between;color:#555;font-size:9px;'
        f'margin-top:1px"><span>{neg_word}</span><span>{pos_word}</span></div></div>')


def _conviction_box(sig: dict, nc: dict) -> str:
    conv = sig.get("macro_conviction")
    conv_lbl = sig.get("macro_conviction_label") or "—"
    sec = sig.get("macro_regime_secondary")
    pivot = nc.get("pivot_axis", "")
    conv_col = GREEN if (conv or 0) >= 66 else AMBER if (conv or 0) >= 33 else RED
    bar_w = 0 if conv is None else conv
    g = _axis_bar("Growth", nc.get("growth_score"), "above trend", "below trend")
    i = _axis_bar("Inflation", nc.get("inflation_score"), "rising", "easing")
    # Secondary call — surface prominently when the pivotal axis is near its line.
    sec_html = ""
    if sec and sec != sig.get("macro_regime") and (conv or 100) < 66:
        sec_html = (
            f'<div style="margin-top:8px;padding-top:8px;border-top:1px solid #1e1e1e;'
            f'font-size:11px;color:{GREY}">Borderline on the <b style="color:{AMBER}">{pivot}</b> '
            f'axis — if it turns, regime flips to '
            f'<b style="color:{AMBER}">{sec}</b>.</div>')
    return (
        f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
        f'padding:12px 16px;margin-top:10px">'
        f'<div style="display:flex;justify-content:space-between;align-items:baseline;margin-bottom:4px">'
        f'<span style="color:{GOLD};font-size:10px;font-weight:600;text-transform:uppercase;'
        f'letter-spacing:1px">Conviction</span>'
        f'<span style="font-family:JetBrains Mono,monospace;color:{conv_col};font-size:13px">'
        f'{"—" if conv is None else f"{conv:.0f}/100"} · {conv_lbl}</span></div>'
        f'<div style="background:#0f0f0f;border-radius:4px;height:6px;margin-bottom:4px">'
        f'<div style="width:{bar_w}%;background:{conv_col};height:6px;border-radius:4px"></div></div>'
        f'{g}{i}{sec_html}</div>')


_QUAD_CELLS = [  # display order: top-left, top-right, bottom-left, bottom-right
    "GOLDILOCKS", "REFLATION", "DEFLATION RISK", "STAGFLATION",
]


def _quadrant_grid(active: str) -> str:
    cells = ""
    for label in _QUAD_CELLS:
        on = label == active
        bg = "rgba(201,162,39,0.18)" if on else "#121212"
        bd = GOLD if on else BORDER
        txt = GOLD if on else GREY
        cells += (f'<div style="border:1px solid {bd};background:{bg};border-radius:6px;'
                  f'padding:10px 8px;text-align:center;font-size:11px;font-weight:700;'
                  f'color:{txt}">{label}{"  ◀" if on else ""}</div>')
    return (f'<div style="margin-top:10px">'
            f'<div style="display:flex;justify-content:space-between;color:{GREY};'
            f'font-size:10px;margin-bottom:3px"><span>◀ inflation easing</span>'
            f'<span>inflation rising ▶</span></div>'
            f'<div style="display:grid;grid-template-columns:1fr 1fr;gap:6px">{cells}</div>'
            f'<div style="color:{GREY};font-size:10px;margin-top:3px">top row = growth above trend</div>'
            f'</div>')


def _nowcast_detail(nc: dict) -> str:
    def row(lbl, val, col=WHITE):
        return (f'<div style="display:flex;justify-content:space-between;padding:5px 0;'
                f'border-bottom:1px solid #1e1e1e"><span style="color:{GREY};font-size:12px">{lbl}</span>'
                f'<span style="font-family:JetBrains Mono,monospace;color:{col}">{val}</span></div>')
    cfnai = nc.get("cfnai_ma3")
    g_col = GREEN if nc.get("growth_up") else RED
    core, core6 = nc.get("core_cpi_yoy"), nc.get("core_cpi_yoy_6m_ago")
    i_col = RED if nc.get("inflation_up") else GREEN
    accel = ("accelerating" if (core is not None and core6 is not None and core > core6)
             else "decelerating" if (core is not None and core6 is not None) else "—")
    body = (
        f'<div style="color:{GOLD};font-size:11px;font-weight:600;text-transform:uppercase;'
        f'letter-spacing:1px;margin-bottom:6px">Underlying data (FRED)</div>'
        + row("Growth (CFNAI 3m avg)", f"{fmt_num(cfnai,2)} ({'above' if nc.get('growth_up') else 'below'} trend)", g_col)
        + row("Industrial prod. YoY", fmt_pct(nc.get("indpro_yoy")))
        + row("Core CPI YoY", f"{fmt_num(core,2)}% ({accel})", i_col)
        + row("Headline CPI YoY", f"{fmt_num(nc.get('headline_cpi_yoy'),2)}%")
        + row("10Y breakeven", f"{fmt_num(nc.get('breakeven_10y'),2)}%")
        + row("Unemployment", f"{fmt_num(nc.get('unemployment'),1)}%")
    )
    return (f'<div style="background:{CARD};border:1px solid {BORDER};border-radius:8px;'
            f'padding:14px 18px">{body}<div style="color:{GREY};font-size:10px;margin-top:8px">'
            f'As of {nc.get("as_of","—")}</div></div>')
