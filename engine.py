"""
Stock Development - signal engine core.

Preferred front-end is cli.py (`sd <command>`). This module keeps a thin legacy
flag interface (engine.py --once / --backfill / --ping / --refresh-macro / --trim,
no args = daemon) and exposes the functions the CLI calls: setup(), run_once(),
backfill_history(), run_daemon().

Synchronous scheduler, not asyncio (no concurrency to exploit at ~7 fetches/15min).
Each asset resolves its own provider (providers.get_provider_for), so a mixed feed
works transparently - oil on yfinance, the rest on Twelve Data.

Alerts are edge-triggered: fire only when the latest bar's action differs from the
previous one for that asset. State lives in SQLite.

Maintenance (local wall-clock): FRED refresh Monday ~00:00; archive trim Sat >=09:00.
"""
import sys
import time
from datetime import datetime, timezone, timedelta

import config
import storage
import sessions
import indicators as ind
import signals as sig
import macro as macro_mod
import notify
from providers import get_provider, get_provider_for

ASSET_SLEEP = 1.0   # politeness gap between provider calls (sec)
SCH = config.SCHEDULE


def run_once(regime):
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
    if not sessions.market_likely_open():
        print(f"[{ts}] market closed - skipping cycle")
        return

    for key, meta in config.ASSETS.items():
        try:
            df = get_provider_for(key).get_candles(key)
            if df is None or len(df) < config.PARAMS["ema_slow"] + 5:
                print(f"[{ts}] {key}: insufficient data")
                continue

            storage.upsert_candles(key, df)
            _, readings = ind.compute_all(df)
            signal = sig.evaluate(readings)
            action = signal["action"]
            bar_time = df["time"].iloc[-1].isoformat()
            prev = storage.get_state(key)

            if action in ("BUY", "SELL"):
                verdict = macro_mod.confluence(meta["klass"], action, regime.get("regime"))
                signal = sig.apply_macro(signal, verdict)
                fire = action != prev and not storage.signal_exists(key, bar_time, action)
                if fire:
                    levels = sig.trade_levels(readings["last_close"], readings["atr"], action)
                    notify.alert(meta["label"], signal, levels, ts)
                    storage.record_signal(key, bar_time, action, readings["last_close"])
                    print(f"[{ts}] {key}: FIRED {action} [{signal['confidence_label']} "
                          f"{signal['confidence']}] triggers={signal['triggers']}")
                else:
                    print(f"[{ts}] {key}: {action} (no state change)")
            else:
                print(f"[{ts}] {key}: WAIT")

            storage.set_state(key, action, bar_time)
        except Exception as e:
            print(f"[{ts}] {key}: error - {e}")
            notify.error(f"Fetch/compute failure on {meta['label']}: {e}")
        time.sleep(ASSET_SLEEP)


def _sleep_to_next_bar(minutes=15, buffer_sec=20):
    now = datetime.now(timezone.utc)
    step = (now.minute // minutes + 1) * minutes
    nxt = now.replace(second=0, microsecond=0, minute=0) + timedelta(minutes=step)
    return max((nxt - now).total_seconds() + buffer_sec, 5)


def _startup_regime():
    """Read persisted regime; refresh from FRED only if missing/empty."""
    regime = storage.load_regime()
    if (regime is None or regime.get("regime") is None) and config.FRED_API_KEY:
        regime = macro_mod.refresh()
    return regime or {"regime": None}


def setup():
    """Init DB + resolve the default provider + load/refresh the regime."""
    storage.init_db()
    primary = get_provider()
    regime = _startup_regime()
    return primary, regime


def backfill_history():
    primary, _ = setup()
    print(f"Provider: {primary.name}")
    for key in config.ASSETS:
        try:
            n = storage.upsert_candles(key, get_provider_for(key).get_candles(key))
            print(f"backfilled {key}: {n} candles")
        except Exception as e:
            print(f"{key}: error - {e}")
        time.sleep(ASSET_SLEEP)


def run_daemon():
    primary, regime = setup()
    print(f"Provider: {primary.name} | Macro regime: {regime.get('regime')}")
    print("Daemon armed. Ctrl-C to stop.")
    notify.ping(primary.name, regime.get("regime"))
    last_macro_week = datetime.now().isocalendar()[:2]
    last_trim_date  = datetime.now().date()
    while True:
        time.sleep(_sleep_to_next_bar())
        nowl = datetime.now()
        wk = nowl.isocalendar()[:2]
        if config.FRED_API_KEY and nowl.weekday() == SCH["macro_weekday"] and wk != last_macro_week:
            regime = macro_mod.refresh()
            last_macro_week = wk
            print(f"[macro] weekly refresh -> {regime.get('regime')}")
        if (nowl.weekday() == SCH["trim_weekday"] and nowl.hour >= SCH["trim_hour"]
                and nowl.date() != last_trim_date):
            trimmed = storage.trim_all(SCH["keep_bars"], list(config.ASSETS))
            last_trim_date = nowl.date()
            print(f"[trim] removed {sum(trimmed.values())} old candles")
        run_once(regime)


def main():
    """Legacy flag interface; cli.py is the preferred front-end."""
    if "--ping" in sys.argv:
        primary, regime = setup(); notify.ping(primary.name, regime.get("regime")); return
    if "--refresh-macro" in sys.argv:
        print(macro_mod.refresh() if config.FRED_API_KEY else "FRED key missing"); return
    if "--trim" in sys.argv:
        setup(); print("trimmed:", storage.trim_all(SCH["keep_bars"], list(config.ASSETS))); return
    if "--backfill" in sys.argv:
        backfill_history(); return
    if "--once" in sys.argv:
        _, regime = setup(); run_once(regime); return
    run_daemon()


if __name__ == "__main__":
    main()
