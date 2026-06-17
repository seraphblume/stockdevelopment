"""
Runnable verification harness - no API key required.

  python demo.py            synthetic random-walk candles (works fully offline)
  python demo.py --live     pulls real 15m candles via the configured provider

Prints every indicator reading so you can eyeball that the logic matches your
intent before we wire signals + alerts on top.
"""
import sys
import numpy as np
import pandas as pd
import config
import indicators as ind


def synthetic(n=400, seed=7, start=2000.0):
    """Random walk with a mid-series regime flip so swings/FVGs/structures appear."""
    rng = np.random.default_rng(seed)
    drift = np.concatenate([np.full(n // 2, 0.15), np.full(n - n // 2, -0.20)])
    close = start + np.cumsum(rng.normal(0, 1.2, n) + drift)
    high = close + rng.uniform(0.2, 1.5, n)
    low  = close - rng.uniform(0.2, 1.5, n)
    open_ = np.r_[close[0], close[:-1]]
    t = pd.date_range("2026-06-01", periods=n, freq="15min", tz="UTC")
    return pd.DataFrame({"time": t, "open": open_, "high": high, "low": low,
                         "close": close, "volume": rng.integers(100, 1000, n)})


def show(label, df):
    df, r = ind.compute_all(df)
    print(f"\n===== {label}  ({len(df)} candles) =====")
    print(f"last close    : {r['last_close']:.5f}")
    print(f"EMA 11/35/200 : {r['ema_fast']:.5f} / {r['ema_slow']:.5f} / {r['ema_macro']:.5f}")
    print(f"ATR(14)       : {r['atr']:.5f}")
    print(f"trend         : macro={r['trend_macro']}   fast/slow={r['trend_fast']}")

    f = r["fvg"]
    print(f"FVG / IFVG    : {f['n_unfilled']} unfilled, {f['n_inverse']} inverse (filled)")
    if f["unfilled_bullish"]:
        g = f["unfilled_bullish"]; print(f"   nearest bull : {g['bottom']:.5f} - {g['top']:.5f}")
    if f["unfilled_bearish"]:
        g = f["unfilled_bearish"]; print(f"   nearest bear : {g['bottom']:.5f} - {g['top']:.5f}")

    fib = r["fib"]
    if fib.get("ok"):
        print(f"Fib OTE       : {fib['direction']}  in_ote={fib['in_ote']}  zone={fib['ote_zone']}")
    else:
        print(f"Fib OTE       : n/a ({fib.get('reason')})")

    b = r["breaker"]
    print(f"Breaker       : bull_retest={b['bullish_retest']}  bear_retest={b['bearish_retest']}  "
          f"({len(b['zones'])} active zones)")

    rev = r["reversals"]
    hits = [k for k, v in rev.items() if v]
    print(f"M/W/V (MAAWVVW): {hits if hits else 'none detected'}")


def main():
    if "--live" in sys.argv:
        from providers import get_provider
        prov = get_provider()
        print(f"Provider: {prov.name}")
        for key in ["gold", "eur"]:
            try:
                show(config.ASSETS[key]["label"], prov.get_candles(key))
            except Exception as e:
                print(f"\n[{key}] fetch failed: {e}")
    else:
        print("Synthetic mode (no API key needed). Pass --live for real candles.")
        show("SYNTHETIC - seed 7", synthetic(seed=7))
        show("SYNTHETIC - seed 21", synthetic(seed=21))


if __name__ == "__main__":
    main()
