"""
Indicator engine - vectorized over a normalized OHLC DataFrame
(columns: time, open, high, low, close, volume).

Agreed set:
  - Fast / Slow / Macro EMA      (11 / 35 / 200)
  - ATR                          (Wilder, for TP/SL sizing later)
  - Fractal swing structure      (shared pivot engine)
  - FVG + IFVG                   (3-candle gaps with fill-state tracking)
  - Fib OTE retracement          (0.618-0.786 zone off the latest swing leg)
  - Breaker Block                (failed order block, break-of-structure + retest)
  - M / W / V reversal structures (the codifiable decomposition of MAAWVVW)

Definition-sensitive pieces (Breaker, M/W/V) are deliberately first-pass
structural heuristics. Tune the tolerances in config.PARAMS against your own
reading - that's the knob, not a rewrite.
"""
import numpy as np
import pandas as pd
import config

P = config.PARAMS


# ----------------------------------------------------- moving averages / vol
def add_emas(df):
    df["ema_fast"]  = df["close"].ewm(span=P["ema_fast"],  adjust=False).mean()
    df["ema_slow"]  = df["close"].ewm(span=P["ema_slow"],  adjust=False).mean()
    df["ema_macro"] = df["close"].ewm(span=P["ema_macro"], adjust=False).mean()
    return df


def add_atr(df, period=None):
    period = period or P["atr_period"]
    pc = df["close"].shift(1)
    tr = pd.concat([df["high"] - df["low"],
                    (df["high"] - pc).abs(),
                    (df["low"]  - pc).abs()], axis=1).max(axis=1)
    df["atr"] = tr.ewm(alpha=1 / period, adjust=False).mean()   # Wilder RMA
    return df


# ----------------------------------------------------- fractal swing structure
def add_swings(df, n=None):
    """A swing high/low is a bar whose high/low beats the n bars on each side.
    The last n bars are necessarily unconfirmed (NaN compares -> False)."""
    n = n or P["swing_n"]
    hi, lo = df["high"], df["low"]
    is_sh = pd.Series(True, index=df.index)
    is_sl = pd.Series(True, index=df.index)
    for k in range(1, n + 1):
        is_sh &= (hi > hi.shift(k)) & (hi > hi.shift(-k))
        is_sl &= (lo < lo.shift(k)) & (lo < lo.shift(-k))
    df["swing_high"] = is_sh.fillna(False)
    df["swing_low"]  = is_sl.fillna(False)
    return df


def _swing_points(df):
    """Chronological pivots: list of (idx, price, 'H'|'L')."""
    pts = []
    for i in df.index:
        if df.at[i, "swing_high"]:
            pts.append((i, df.at[i, "high"], "H"))
        elif df.at[i, "swing_low"]:
            pts.append((i, df.at[i, "low"], "L"))
    return pts


# ----------------------------------------------------- Fair Value Gaps / IFVG
def detect_fvgs(df):
    """
    3-candle FVGs with fill tracking in a single forward pass.
      Bullish: high[i-1] < low[i+1]   -> zone (high[i-1] .. low[i+1])
      Bearish: low[i-1]  > high[i+1]  -> zone (high[i+1] .. low[i-1])
    A gap is 'filled' once a later candle trades back into its zone (mitigation);
    a filled gap is the inverse FVG (IFVG) and can act as opposite S/R.
    Returns list of {type, top, bottom, created_idx, filled, filled_idx}.
    """
    gaps, active = [], []
    h, l = df["high"].values, df["low"].values
    n = len(df)
    for i in range(1, n - 1):
        for g in active:                       # mitigate older gaps with candle i
            if i > g["created_idx"] and l[i] <= g["top"] and h[i] >= g["bottom"]:
                g["filled"], g["filled_idx"] = True, i
        active = [g for g in active if not g["filled"]]

        if l[i + 1] > h[i - 1]:                # new bullish gap, created at i+1
            g = {"type": "bullish", "bottom": h[i - 1], "top": l[i + 1],
                 "created_idx": i + 1, "filled": False, "filled_idx": None}
            gaps.append(g); active.append(g)
        elif h[i + 1] < l[i - 1]:              # new bearish gap
            g = {"type": "bearish", "bottom": h[i + 1], "top": l[i - 1],
                 "created_idx": i + 1, "filled": False, "filled_idx": None}
            gaps.append(g); active.append(g)
    return gaps


def fvg_reading(df, gaps=None):
    """Nearest unfilled bullish/bearish gap vs the latest close, plus counts."""
    gaps = gaps if gaps is not None else detect_fvgs(df)
    price = df["close"].iloc[-1]
    unfilled = [g for g in gaps if not g["filled"]]
    mid = lambda g: (g["top"] + g["bottom"]) / 2
    bulls = [g for g in unfilled if g["type"] == "bullish"]
    bears = [g for g in unfilled if g["type"] == "bearish"]
    return {
        "price": price,
        "unfilled_bullish": min(bulls, key=lambda g: abs(price - mid(g)), default=None),
        "unfilled_bearish": min(bears, key=lambda g: abs(price - mid(g)), default=None),
        "n_unfilled": len(unfilled),
        "n_inverse":  sum(1 for g in gaps if g["filled"]),
    }


# ----------------------------------------------------- Fibonacci OTE
def fib_ote(df):
    """
    Anchor the most recent confirmed swing leg (last swing high vs last swing low),
    infer impulse direction, and report fib levels + whether price sits inside the
    0.618-0.786 OTE zone aligned with that leg.
    """
    pts = _swing_points(df)
    sh = next((p for p in reversed(pts) if p[2] == "H"), None)
    sl = next((p for p in reversed(pts) if p[2] == "L"), None)
    if not sh or not sl:
        return {"ok": False, "reason": "insufficient swings"}

    hi_idx, hi_px, _ = sh
    lo_idx, lo_px, _ = sl
    rng = hi_px - lo_px
    if rng <= 0:
        return {"ok": False, "reason": "degenerate leg"}

    price = df["close"].iloc[-1]
    up = hi_idx > lo_idx                       # low then high -> up leg -> long bias
    levels = {r: (hi_px - r * rng) if up else (lo_px + r * rng) for r in P["fib_levels"]}

    z_lo, z_hi = sorted((levels[P["ote_high"]], levels[P["ote_low"]]))
    return {
        "ok": True,
        "direction": "long" if up else "short",
        "in_ote": bool(z_lo <= price <= z_hi),
        "ote_zone": (round(float(z_lo), 5), round(float(z_hi), 5)),
        "leg": {"high": round(float(hi_px), 5), "low": round(float(lo_px), 5), "up": bool(up)},
        "levels": {k: round(float(v), 5) for k, v in levels.items()},
    }


# ----------------------------------------------------- Breaker Block
def breaker_blocks(df):
    """
    First-pass structural breaker detection.
      Bullish: a bullish leg L->H whose high is later broken to the upside
               (break of structure) leaves a bullish breaker zone at the origin
               low's candle; price re-entering that zone is a bullish retest.
      Bearish: mirror.
    Returns active zones plus whether the latest price is retesting one.
    """
    pts = _swing_points(df)
    if len(pts) < 2:
        return {"bullish_retest": False, "bearish_retest": False, "zones": []}

    price = df["close"].iloc[-1]
    close = df["close"]
    zones = []
    for j in range(1, len(pts)):
        idx, px, kind = pts[j]
        pidx, _, pkind = pts[j - 1]
        after = close.iloc[idx + 1:]
        if kind == "H" and pkind == "L" and (after > px).any():
            zones.append({"type": "bullish",
                          "bottom": df["low"].iloc[pidx], "top": df["high"].iloc[pidx]})
        elif kind == "L" and pkind == "H" and (after < px).any():
            zones.append({"type": "bearish",
                          "bottom": df["low"].iloc[pidx], "top": df["high"].iloc[pidx]})

    bull = any(z["type"] == "bullish" and z["bottom"] <= price <= z["top"] for z in zones)
    bear = any(z["type"] == "bearish" and z["bottom"] <= price <= z["top"] for z in zones)
    return {"bullish_retest": bull, "bearish_retest": bear, "zones": zones[-5:]}


# ----------------------------------------------------- M / W / V structures
def reversal_structures(df):
    """
    Codifiable decomposition of the MAAWVVW idea, off the shared swing engine:
      W = double bottom (two ~equal swing lows)            -> bullish
      M = double top    (two ~equal swing highs)           -> bearish
      V = sharp swing low  (steep down-then-up)            -> bullish
      A = sharp swing high (steep up-then-down, inverted V)-> bearish
    Returns the most recent detectable instance of each (or None).
    """
    pts = _swing_points(df)
    out = {"double_top": None, "double_bottom": None, "v_bottom": None, "a_peak": None}
    tol = P["dt_db_tol"]

    highs = [p for p in pts if p[2] == "H"]
    lows  = [p for p in pts if p[2] == "L"]
    for a, b in zip(lows, lows[1:]):
        if abs(a[1] - b[1]) / max(a[1], 1e-9) <= tol:
            out["double_bottom"] = {"idx": b[0], "price": round((a[1] + b[1]) / 2, 5)}
    for a, b in zip(highs, highs[1:]):
        if abs(a[1] - b[1]) / max(a[1], 1e-9) <= tol:
            out["double_top"] = {"idx": b[0], "price": round((a[1] + b[1]) / 2, 5)}

    if "atr" not in df:
        add_atr(df)
    atr = df["atr"]
    m = P["v_max_bars"]
    for idx, px, kind in pts:
        if idx - m < 0 or idx + m >= len(df):
            continue
        a = atr.iloc[idx]
        if not a or np.isnan(a):
            continue
        if kind == "L":
            drop  = df["high"].iloc[idx - m] - px
            rally = df["high"].iloc[idx + m] - px
            if drop >= P["v_atr_mult"] * a and rally >= P["v_atr_mult"] * a:
                out["v_bottom"] = {"idx": idx, "price": round(px, 5)}
        else:
            rise = px - df["low"].iloc[idx - m]
            fall = px - df["low"].iloc[idx + m]
            if rise >= P["v_atr_mult"] * a and fall >= P["v_atr_mult"] * a:
                out["a_peak"] = {"idx": idx, "price": round(px, 5)}
    return out


# ----------------------------------------------------- full stack
def compute_all(df):
    """Run the full stack on a candle frame -> (df_with_columns, readings dict)."""
    df = df.copy().reset_index(drop=True)
    add_emas(df); add_atr(df); add_swings(df)
    gaps = detect_fvgs(df)
    c = df["close"].iloc[-1]
    readings = {
        "last_close":  c,
        "ema_fast":    df["ema_fast"].iloc[-1],
        "ema_slow":    df["ema_slow"].iloc[-1],
        "ema_macro":   df["ema_macro"].iloc[-1],
        "atr":         df["atr"].iloc[-1],
        "trend_macro": "up" if c > df["ema_macro"].iloc[-1] else "down",
        "trend_fast":  "up" if df["ema_fast"].iloc[-1] > df["ema_slow"].iloc[-1] else "down",
        "fvg":         fvg_reading(df, gaps),
        "fib":         fib_ote(df),
        "breaker":     breaker_blocks(df),
        "reversals":   reversal_structures(df),
    }
    return df, readings
