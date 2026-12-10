"""Cached data loaders shared by the dashboard pages."""

from __future__ import annotations

import streamlit as st


@st.cache_data(ttl=900, show_spinner=False)
def load_metrics() -> dict:
    from data.store import latest_metrics
    return latest_metrics()


@st.cache_data(ttl=900, show_spinner=False)
def load_signals() -> dict:
    from data.signals import compute_signals
    return compute_signals(load_metrics())


@st.cache_data(ttl=900, show_spinner=False)
def load_sentiment() -> dict:
    from data.sentiment import fear_greed
    return fear_greed(load_metrics())


@st.cache_data(ttl=3600, show_spinner=False)
def load_calendar(days: int = 21) -> list:
    from data.calendar import upcoming_events
    return upcoming_events(days=days)


@st.cache_data(ttl=900, show_spinner=False)
def load_context_percentiles() -> dict:
    from data.signals import signal_context
    return signal_context()


@st.cache_data(ttl=900, show_spinner=False)
def load_backtest(regime_col: str = "regime") -> dict:
    from data.backtest import regime_backtest
    return regime_backtest(regime_col)


@st.cache_data(ttl=900, show_spinner=False)
def load_regime_performance(universe_key: str, horizon: int = 21) -> dict:
    from data.backtest import regime_performance, REGIME_UNIVERSES
    return regime_performance(REGIME_UNIVERSES[universe_key], horizon=horizon)


@st.cache_data(ttl=3600, show_spinner=False)
def load_financial_stress() -> dict:
    from data.fred import financial_stress
    return financial_stress()


@st.cache_data(ttl=1800, show_spinner=False)
def load_treasury_curve() -> tuple:
    from data.fmp import treasury_curve, curve_analytics
    return treasury_curve(), curve_analytics()


@st.cache_data(ttl=1800, show_spinner=False)
def load_rates_extras() -> dict:
    from data.fred import inflation_curve, credit_curve, funding_conditions
    return {"inflation": inflation_curve(), "credit": credit_curve(),
            "funding": funding_conditions()}


@st.cache_data(ttl=1800, show_spinner=False)
def load_boc() -> dict:
    from data.boc import boc_snapshot
    return boc_snapshot()


@st.cache_data(ttl=900, show_spinner=False)
def load_regime_probs() -> dict:
    from data.regime_model import regime_probabilities
    return regime_probabilities()


@st.cache_data(ttl=1800, show_spinner=False)
def load_gs_fci() -> dict:
    from data.conditions import gs_style_fci
    return gs_style_fci()


@st.cache_data(ttl=1800, show_spinner=False)
def load_crowding() -> dict:
    from data.crowding import crowding_score
    return crowding_score()


@st.cache_data(ttl=1800, show_spinner=False)
def load_analogues() -> dict:
    from data.analogues import find_analogues
    return find_analogues()


@st.cache_data(ttl=1800, show_spinner=False)
def load_regime_risk(horizon: int = 21) -> dict:
    from data.backtest import regime_risk_profile
    return regime_risk_profile(horizon=horizon)


@st.cache_data(ttl=900, show_spinner=False)
def load_narrative() -> str:
    from data.narrative import macro_brief
    return macro_brief(load_signals())


@st.cache_data(ttl=1800, show_spinner=False)
def load_correlation() -> dict:
    from data.correlations import correlation_state
    return correlation_state()


class _Empty(Exception):
    """Raised inside a cached loader so st.cache_data doesn't store a blank result."""


_last_good: dict[tuple, dict] = {}   # process-wide; lost on a container restart


def _uncached_if_empty(loader, *args) -> dict:
    # Live Yahoo option chains fail transiently (rate limits, shared cloud IPs);
    # caching that {} would blank the card for the whole TTL, so retry on the next
    # rerun and meanwhile show the last good read, flagged stale.
    key = (loader.__name__, *args)
    try:
        val = loader(*args)
        _last_good[key] = val
        return val
    except _Empty:
        hit = _last_good.get(key)
        return {**hit, "stale": True} if hit else {}


def _stamp(d: dict) -> dict:
    if not d:
        raise _Empty
    import time
    return {**d, "asof": time.strftime("%H:%M UTC", time.gmtime())}


@st.cache_data(ttl=1800, show_spinner=False)
def _iv_skew_cached(ticker: str) -> dict:
    from data.options import iv_skew
    return _stamp(iv_skew(ticker))


def load_iv_skew(ticker: str = "SPY") -> dict:
    return _uncached_if_empty(_iv_skew_cached, ticker)


@st.cache_data(ttl=1800, show_spinner=False)
def _gamma_cached(ticker: str) -> dict:
    from data.options import dealer_gamma
    return _stamp(dealer_gamma(ticker))


def load_dealer_gamma(ticker: str = "SPY") -> dict:
    return _uncached_if_empty(_gamma_cached, ticker)


@st.cache_data(ttl=3600, show_spinner=False)
def load_carry() -> list:
    from data.carry import carry_panel
    return carry_panel()


@st.cache_data(ttl=1800, show_spinner=False)
def load_trend() -> list:
    from data.carry import trend_panel
    return trend_panel()


@st.cache_data(ttl=900, show_spinner=False)
def load_regime_transitions() -> dict:
    from data.regime_model import regime_transitions
    return regime_transitions()


@st.cache_data(ttl=900, show_spinner=False)
def load_allocation() -> dict:
    from data.allocation import suggested_tilts, vol_target
    return {"tilts": suggested_tilts(), "vol": vol_target()}


@st.cache_data(ttl=21600, show_spinner=False)
def load_analyst_breadth() -> dict:
    from data.analyst import analyst_breadth
    return analyst_breadth()


@st.cache_data(ttl=3600, show_spinner=False)
def load_track_record() -> dict:
    from data.validation import signal_track_record
    return signal_track_record()


@st.cache_data(ttl=3600, show_spinner=False)
def load_long_validation() -> dict:
    """19-year out-of-sample grading written by scripts/long_backtest.py."""
    import json
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "data" / "long_validation.json"
    try:
        return json.loads(p.read_text())
    except Exception:
        return {}


@st.cache_data(ttl=3600, show_spinner=False)
def load_recession_risk() -> dict:
    from data.macro_risk import recession_risk
    return recession_risk()


@st.cache_data(ttl=3600, show_spinner=False)
def load_growth_at_risk() -> dict:
    from data.macro_risk import growth_at_risk
    return growth_at_risk()


@st.cache_data(ttl=3600, show_spinner=False)
def load_term_premium() -> dict:
    from data.macro_risk import term_premium
    return term_premium()


@st.cache_data(ttl=3600, show_spinner=False)
def load_net_liquidity() -> dict:
    from data.macro_risk import net_liquidity
    return net_liquidity()


@st.cache_data(ttl=3600, show_spinner=False)
def load_uncertainty() -> dict:
    from data.macro_risk import uncertainty
    return uncertainty()


@st.cache_data(ttl=3600, show_spinner=False)
def load_cycle_board() -> dict:
    from data.cycle import cycle_board
    return cycle_board()


def _data_json(name: str) -> dict:
    import json
    from pathlib import Path
    try:
        return json.loads((Path(__file__).resolve().parents[1] / "data" / name).read_text())
    except Exception:
        return {}


@st.cache_data(ttl=3600, show_spinner=False)
def load_phase_returns() -> dict:
    """Bucket returns by cycle phase, written by scripts/phase_backtest.py."""
    return _data_json("phase_returns.json")


@st.cache_data(ttl=3600, show_spinner=False)
def load_outlook() -> dict:
    """Trend/value/cycle outlook grid, written by scripts/phase_backtest.py."""
    return _data_json("outlook.json")


@st.cache_data(ttl=3600, show_spinner=False)
def load_inflation_nowcast() -> dict:
    from data.nowcasts import inflation_nowcast
    return inflation_nowcast()


@st.cache_data(ttl=3600, show_spinner=False)
def load_macro_momentum() -> dict:
    from data.nowcasts import macro_momentum
    return macro_momentum()


@st.cache_data(ttl=1800, show_spinner=False)
def load_fragility() -> dict:
    from data.fragility import fragility
    return fragility()


@st.cache_data(ttl=900, show_spinner=False)
def load_ensemble() -> dict:
    from data.ensemble import ensemble_regime
    return ensemble_regime()


@st.cache_data(ttl=1800, show_spinner=False)
def load_wk_history():
    from data.wk_regime import wk_history
    return wk_history()


@st.cache_data(ttl=21600, show_spinner=False)
def load_valuation() -> dict:
    from data.valuation import valuation_outlook
    return valuation_outlook()


@st.cache_data(ttl=1800, show_spinner=False)
def load_rate_paths() -> dict:
    from data.rates_path import fed_path, boc_path
    from data import fred
    gdp = fred.series("GDPNOW")
    return {"fed": fed_path(), "boc": boc_path(),
            "gdpnow": (round(float(gdp.iloc[-1]), 2) if not gdp.empty else None),
            "gdpnow_asof": (gdp.index[-1].strftime("%Y-%m-%d") if not gdp.empty else None)}


@st.cache_data(ttl=1800, show_spinner=False)
def _put_call_cached(ticker: str) -> dict:
    from data.options import put_call
    return _stamp(put_call(ticker))


def load_put_call(ticker: str = "SPY") -> dict:
    return _uncached_if_empty(_put_call_cached, ticker)
