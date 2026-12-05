"""
Business-cycle phase backtest — what each bucket did next, by cycle phase.

Joins the cycle clock from data/cycle.py (OECD method on the leading composite)
to max-length yfinance history for sectors, styles, regions and asset classes,
and scores non-overlapping next-month returns (and excess vs SPY) by the phase
known at the time (1-month publication lag). ETF histories start 1993–2018, so
read n before trusting a cell. The clock is rebuilt from first-release (ALFRED)
data wherever a vintage exists — see cycle_board(realtime=True).

Writes data/phase_returns.json (small, committed); the Macro page reads it.
Re-run occasionally:  python scripts/phase_backtest.py
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data.backtest import REGIME_UNIVERSES  # noqa: E402
from data.cycle import PHASES, cycle_board, phase_returns  # noqa: E402
from data.outlook import asset_class_value, load_value_inputs, outlook, ts_z, vol_panels  # noqa: E402
from data.tickers import SECTOR_US  # noqa: E402

UNIVERSE = {
    "Asset classes": [("SPY", "US equities"), ("TLT", "Long Treasuries"), ("IEF", "7-10y Treasuries"),
                      ("SHY", "1-3y Treasuries"), ("LQD", "IG credit"), ("HYG", "High yield"),
                      ("TIP", "TIPS"), ("GLD", "Gold"), ("DJP", "Broad commodities")],
    "US sectors": [(t, n) for t, n, _ in SECTOR_US],
    **REGIME_UNIVERSES,
}
OUT = ROOT / "data" / "phase_returns.json"
OUTLOOK = ROOT / "data" / "outlook.json"   # same download: trend/value/cycle grid (data/outlook.py)


def main() -> int:
    import yfinance as yf
    board = cycle_board(realtime=True)        # first-release (ALFRED) signals where vintages exist
    if not board:
        print("cycle board empty — run run_macro.py first")
        return 1
    tickers = sorted({t for rows in UNIVERSE.values() for t, _ in rows})
    raw = yf.download(tickers, period="max", interval="1d", auto_adjust=True, progress=False, threads=True)
    px = raw["Close"]
    px.index = pd.to_datetime(px.index).tz_localize(None)
    monthly = px.resample("ME").last()
    stats = phase_returns(monthly, board["clock"]["phase"])
    rev = cycle_board()["clock"]["phase"]
    both = rev.to_frame("rev").join(board["clock"]["phase"].rename("rt"), how="inner").loc["1999":]
    res = {"as_of": datetime.now().strftime("%Y-%m-%d"), "phases": list(PHASES),
           "current": board.get("phase", {}).get("phase"),
           "realtime_from": board.get("realtime_from", {}),
           "clock_agreement_pct": round(float((both["rev"] == both["rt"]).mean() * 100)) if len(both) else None,
           "groups": {g: [{"ticker": t, "label": n, "since": str(monthly[t].first_valid_index().year)
                           if t in monthly and monthly[t].notna().any() else None,
                           "by_phase": stats.get(t, {})} for t, n in rows]
                      for g, rows in UNIVERSE.items()}}
    OUT.write_text(json.dumps(res, indent=1))
    f, cape, spx = load_value_inputs()
    vz = ts_z(asset_class_value(monthly.index, f, cape, spx, monthly))
    ol = outlook(monthly, UNIVERSE, board["clock"]["phase"], value_z={"Asset classes": vz},
                 vol=vol_panels(px))
    OUTLOOK.write_text(json.dumps({"as_of": res["as_of"], "phase": res["current"], "groups": ol,
                                   "cape_through": cape.dropna().index.max().strftime("%Y-%m")
                                   if not cape.empty else None}, indent=1))
    for g, v in ol.items():
        print(f"{g:<18}", "  ".join(f"{k} {x['ic']:+.3f} (t {x['t']:+.1f})" if x else f"{k} —"
                                     for k, x in v["grades"].items() if k != "vol"))
    for g, rows in res["groups"].items():
        print(f"\n{g}")
        for r in rows:
            cells = "  ".join(f"{p[:4]} {str((r['by_phase'].get(p) or {}).get('excess', '—')):>6}"
                              for p in PHASES)
            print(f"  {r['label']:<20} {r['since']}  {cells}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
