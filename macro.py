"""
Macro regime engine (FRED) - ported from the Apps Script confluence model.

Fetches CPI / NFP, derives YoY inflation and the monthly jobs delta, classifies
the regime (Hawkish / Stagflation / Goldilocks / Dovish), and maps
(asset class, signal) -> a plain-language confluence verdict.
"""
import requests
import config
import storage

INFLATION_THRESHOLD = 3.0
JOBS_DELTA_THRESHOLD = 150
BASE = "https://api.stlouisfed.org/fred/series/observations"


def _fetch(series_id, count):
    params = {"series_id": series_id, "api_key": config.FRED_API_KEY,
              "file_type": "json", "sort_order": "desc", "limit": count}
    r = requests.get(BASE, params=params, timeout=20).json()
    if "observations" not in r:                      # surface FRED errors (bad key, etc.)
        print(f"[macro] FRED error for {series_id}: {r.get('error_message', r)}")
        return []
    # newest first: (date 'YYYY-MM-DD', value), skipping unreleased ('.') months
    return [(o["date"], float(o["value"])) for o in r["observations"]
            if o["value"] not in (".", "")]


def _yoy(series):
    """True 12-month % change matched by DATE, robust to a missing month in the
    series (positional indexing would overshoot a gap and span 13 months)."""
    if len(series) < 2:
        return None
    latest_date, latest_val = series[0]
    y, m = int(latest_date[:4]), int(latest_date[5:7])
    target = f"{y - 1:04d}-{m:02d}-01"               # same month, one year back
    for d, v in series:
        if d == target and v:
            return (latest_val / v - 1) * 100
    return None                                      # year-ago month not in the data


def classify(yoy_inflation, jobs_delta):
    if yoy_inflation is None or jobs_delta is None:
        return {"regime": None, "yoy": yoy_inflation, "jobs_delta": jobs_delta}
    hot, strong = yoy_inflation > INFLATION_THRESHOLD, jobs_delta > JOBS_DELTA_THRESHOLD
    regime = ("Hawkish" if hot and strong else
              "Stagflation" if hot and not strong else
              "Goldilocks" if not hot and strong else "Dovish")
    return {"regime": regime, "yoy": round(yoy_inflation, 2), "jobs_delta": round(jobs_delta, 1)}


def refresh():
    """Pull latest macro values from FRED, persist + return the regime dict."""
    storage.init_db()
    cpi = _fetch("CPIAUCSL", 16)
    nfp = _fetch("PAYEMS", 3)
    yoy  = _yoy(cpi)
    jobs = (nfp[0][1] - nfp[1][1]) if len(nfp) >= 2 else None
    result = classify(yoy, jobs)
    storage.save_regime(result)
    ref = f"{cpi[0][0]}" if cpi else "n/a"
    print(f"[macro] CPI {ref} vs 1yr | obs={len(cpi)} NFP={len(nfp)} -> "
          f"YoY={result['yoy']} jobs={result['jobs_delta']} regime={result['regime']}")
    return result


# (asset class, action) -> regime -> verdict   [ported from the Apps Script matrix]
MATRIX = {
  "metals": {
    "BUY":  {"Dovish": "\u2705 Highly Aligned (weak USD + easing favors metals)",
             "Stagflation": "\u2705 Aligned (inflation hedge + fear bid)",
             "Goldilocks": "\u26a0 Mild Headwind (risk-on calm cuts haven demand)",
             "Hawkish": "\u26a0 Conflicting (strong USD headwinds)"},
    "SELL": {"Hawkish": "\u2705 Highly Aligned (strong USD pressures metals)",
             "Goldilocks": "\u2705 Aligned (risk-on reduces haven flows)",
             "Stagflation": "\u26a0 Conflicting (inflation fear supports metals)",
             "Dovish": "\u26a0 Conflicting (weak USD supports metals)"}},
  "risk_on": {
    "BUY":  {"Goldilocks": "\u2705 Highly Aligned (growth + low inflation = peak risk-on)",
             "Dovish": "\u2705 Aligned (easing supports risk)",
             "Stagflation": "\u26a0 High Risk (weakness + inflation toxic for risk)",
             "Hawkish": "\u26a0 High Risk (fighting hawkish macro)"},
    "SELL": {"Hawkish": "\u2705 Highly Aligned (hawkish macro crushing risk)",
             "Stagflation": "\u2705 Aligned (stagflation is risk-off)",
             "Goldilocks": "\u26a0 Conflicting (risk-on resists selloff)",
             "Dovish": "\u26a0 Conflicting (dovish supports risk)"}},
  "anti_usd": {
    "BUY":  {"Dovish": "\u2705 Highly Aligned (weak USD lifts these pairs)",
             "Goldilocks": "\u2705 Aligned (risk-on + stable rates = soft USD)",
             "Stagflation": "\u26a0 Mixed (USD weak but risk-off caps upside)",
             "Hawkish": "\u26a0 Conflicting (dollar strength caps upside)"},
    "SELL": {"Hawkish": "\u2705 Highly Aligned (strong USD presses these pairs)",
             "Stagflation": "\u2705 Aligned (risk aversion favors USD)",
             "Goldilocks": "\u26a0 Conflicting (calm resists USD strength)",
             "Dovish": "\u26a0 Conflicting (weak USD resists selloff)"}},
  "pro_usd": {
    "BUY":  {"Hawkish": "\u2705 Highly Aligned (riding USD/haven strength)",
             "Goldilocks": "\u2705 Aligned (strong economy supports USD)",
             "Stagflation": "\u26a0 Mixed (USD bid but weakness complicates)",
             "Dovish": "\u26a0 Conflicting (weak USD resists bids)"},
    "SELL": {"Dovish": "\u2705 Highly Aligned (weak USD pushes USD/XXX lower)",
             "Stagflation": "\u26a0 Mixed (weak economy but USD haven bid)",
             "Goldilocks": "\u26a0 Conflicting (strong economy supports USD)",
             "Hawkish": "\u26a0 Conflicting (fighting strong USD)"}},
  "energy": {
    "BUY":  {"Goldilocks": "\u2705 Highly Aligned (strong demand + manageable inflation)",
             "Dovish": "\u2705 Aligned (weak USD supports commodities)",
             "Hawkish": "\u26a0 Mixed (demand intact but strong USD headwind)",
             "Stagflation": "\u26a0 Conflicting (demand destruction risk)"},
    "SELL": {"Stagflation": "\u2705 Highly Aligned (demand destruction + recession fear)",
             "Hawkish": "\u2705 Aligned (strong USD + tightening = demand risk)",
             "Dovish": "\u26a0 Conflicting (weak USD supports prices)",
             "Goldilocks": "\u26a0 Conflicting (strong demand resists selloff)"}},
}


def confluence(asset_class, action, regime):
    if not regime:
        return "\u26aa Macro offline"
    return (MATRIX.get(asset_class, {}).get(action, {})
            .get(regime, f"\u26aa Neutral (no opinion - regime: {regime})"))
