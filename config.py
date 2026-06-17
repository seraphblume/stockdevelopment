"""
Stock Development - Quant Engine (Python rebuild)
Marlene Panopticon architecture

Configuration: asset registry, indicator parameters, and credentials.
Credentials load from a local .env file (never commit it). See .env.example.
"""
import os
import json
from dotenv import load_dotenv

# Load .env from THIS file's directory, so `sd` works when aliased and run from
# any working directory (load_dotenv() alone only searches the current dir).
load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))

# ------------------------------------------------------------------ creds
DATA_PROVIDER      = os.getenv("DATA_PROVIDER", "yfinance").lower()
TWELVEDATA_API_KEY = os.getenv("TWELVEDATA_API_KEY", "")
OANDA_API_TOKEN    = os.getenv("OANDA_API_TOKEN", "")
OANDA_ACCOUNT_ID   = os.getenv("OANDA_ACCOUNT_ID", "")
OANDA_ENV          = os.getenv("OANDA_ENV", "practice")
FRED_API_KEY       = os.getenv("FRED_API_KEY", "")
TELEGRAM_TOKEN     = os.getenv("TELEGRAM_TOKEN", "")
BLUME_CHAT_ID      = os.getenv("BLUME_CHAT_ID", "")

# ------------------------------------------------------------------ assets
# Canonical key -> per-provider symbol + macro class.
#
# FX note: the requested USD/GBP and USD/NZD are inverted quotes. Every feed
# quotes them GBP/USD (Cable) and NZD/USD (Kiwi) - same data, correct convention.
# They are tracked in standard form so signal direction and macro mapping stay
# coherent. These are USD majors (all contain USD), not true crosses; true
# crosses (EUR/JPY, GBP/JPY, ...) can be added here later with one line each.
ASSETS = {
    "gold": {"label": "Gold (XAU/USD)",  "klass": "metals",
             "twelvedata": "XAU/USD", "oanda": "XAU_USD",   "yfinance": "GC=F"},
    "oil":  {"label": "Oil (WTI Crude)", "klass": "energy", "provider": "yfinance",
             "twelvedata": "WTI/USD", "oanda": "WTICO_USD", "yfinance": "CL=F"},
    # ^ provider override: WTI is paid-tier on Twelve Data, so oil pulls via yfinance (CL=F).
    "eur":  {"label": "Euro (EUR/USD)",  "klass": "anti_usd",
             "twelvedata": "EUR/USD", "oanda": "EUR_USD",   "yfinance": "EURUSD=X"},
    "gbp":  {"label": "Pound (GBP/USD)", "klass": "anti_usd",
             "twelvedata": "GBP/USD", "oanda": "GBP_USD",   "yfinance": "GBPUSD=X"},
    "jpy":  {"label": "Yen (USD/JPY)",   "klass": "pro_usd",
             "twelvedata": "USD/JPY", "oanda": "USD_JPY",   "yfinance": "JPY=X"},
    "nzd":  {"label": "Kiwi (NZD/USD)",  "klass": "risk_on",
             "twelvedata": "NZD/USD", "oanda": "NZD_USD",   "yfinance": "NZDUSD=X"},
    "chf":  {"label": "Swiss (USD/CHF)", "klass": "pro_usd",
             "twelvedata": "USD/CHF", "oanda": "USD_CHF",   "yfinance": "CHF=X"},
}

# ------------------------------------------------------------------ params
# Everything here is a knob. The definition-sensitive ones (swing_n, the
# double-top/bottom tolerance, and the V/A steepness) are the first things to
# tune against your own reading of the charts.
PARAMS = {
    "ema_fast":   11,
    "ema_slow":   35,
    "ema_macro":  200,
    "atr_period": 14,
    "swing_n":    5,                          # fractal pivot half-width
    "fib_levels": [0.382, 0.5, 0.618, 0.705, 0.786],
    "ote_low":    0.618,                       # OTE zone bounds (of the leg)
    "ote_high":   0.786,
    "dt_db_tol":  0.0015,                      # double top/bottom price tolerance
    "v_atr_mult": 1.5,                         # V/A move steepness, in ATRs...
    "v_max_bars": 4,                           # ...within this many bars each side
    "fetch_count": 500,
}

GRANULARITY = "15min"   # 15-minute candles

# Maintenance schedule (local wall-clock, mirroring the old Apps Script triggers).
# The daemon runs these itself - no extra cron/launchd jobs needed.
SCHEDULE = {
    "macro_weekday": 0,    # Monday (Mon=0 ... Sun=6) -> weekly FRED refresh ~00:00
    "trim_weekday":  5,    # Saturday -> trim the candle archive
    "trim_hour":     9,    # 09:00 local
    "keep_bars":     5000, # candles retained per symbol (~52 days of 15m); archive only
}


# --- user overrides for the tunable PARAMS (settings.json; gitignored) ---
_SETTINGS_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "settings.json")


def get_overrides():
    try:
        with open(_SETTINGS_PATH) as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def set_override(key, value):
    o = get_overrides(); o[key] = value
    with open(_SETTINGS_PATH, "w") as f:
        json.dump(o, f, indent=2)


def clear_override(key=None):
    o = {} if key is None else {k: v for k, v in get_overrides().items() if k != key}
    with open(_SETTINGS_PATH, "w") as f:
        json.dump(o, f, indent=2)


# merge any saved overrides over the defaults (known keys only)
PARAMS.update({k: v for k, v in get_overrides().items() if k in PARAMS})
