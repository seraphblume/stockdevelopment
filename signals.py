"""
Signal layer - "core + confidence tag" confluence.

FIRE rule (the core must align):
  bias = bullish if (close > EMA200 AND EMA_fast > EMA_slow)
         bearish if (close < EMA200 AND EMA_fast < EMA_slow)
         else mixed -> WAIT
  ...and at least ONE structural trigger must agree with the bias:
     OTE zone | breaker retest | reversal structure | price inside a directional FVG

Confidence tag (does NOT gate firing, just annotates conviction):
  score = 20 * (# aligned structural factors)   [max 80]
          + macro nudge (+20 aligned / -20 conflicting)
  label: >70 High | 40-70 Medium | <40 Low
"""
import config

P = config.PARAMS


def _structural(readings, direction):
    """Which structural factors agree with `direction` ('long'|'short')."""
    fvg, fib = readings["fvg"], readings["fib"]
    brk, rev = readings["breaker"], readings["reversals"]
    price = readings["last_close"]

    aligned = {
        "ote": bool(fib.get("ok") and fib["in_ote"] and fib["direction"] == direction),
        "breaker": bool(brk["bullish_retest"] if direction == "long" else brk["bearish_retest"]),
        "reversal": bool((rev["double_bottom"] or rev["v_bottom"]) if direction == "long"
                         else (rev["double_top"] or rev["a_peak"])),
    }
    g = fvg["unfilled_bullish"] if direction == "long" else fvg["unfilled_bearish"]
    aligned["fvg"] = bool(g and g["bottom"] <= price <= g["top"])
    return aligned


def _label(score):
    return "High" if score > 70 else "Medium" if score >= 40 else "Low"


def evaluate(readings):
    """Signal dict for the latest bar."""
    bull = readings["trend_macro"] == "up"   and readings["trend_fast"] == "up"
    bear = readings["trend_macro"] == "down" and readings["trend_fast"] == "down"

    if not (bull or bear):
        return {"action": "WAIT", "direction": "mixed", "reason": "no clean trend bias",
                "triggers": [], "confidence": 0, "confidence_label": "-"}

    direction = "long" if bull else "short"
    aligned = _structural(readings, direction)
    triggers = [k for k, v in aligned.items() if v]

    if not triggers:
        return {"action": "WAIT", "direction": direction, "reason": "bias but no trigger",
                "triggers": [], "confidence": 0, "confidence_label": "-", "aligned": aligned}

    score = min(20 * len(triggers), 100)
    return {"action": "BUY" if bull else "SELL", "direction": direction,
            "triggers": triggers, "aligned": aligned,
            "confidence": score, "confidence_label": _label(score)}


def apply_macro(signal, macro_verdict):
    """Nudge confidence by the FRED regime verdict and attach it for the alert."""
    signal["macro"] = macro_verdict
    if signal["action"] == "WAIT":
        return signal
    if macro_verdict.startswith("\u2705"):        # aligned
        signal["confidence"] = min(100, signal["confidence"] + 20)
    elif macro_verdict.startswith("\u26a0"):      # conflicting
        signal["confidence"] = max(0, signal["confidence"] - 20)
    signal["confidence_label"] = _label(signal["confidence"])
    return signal


def trade_levels(close, atr, action):
    """ATR-based TP1/2/3 + SL, matching the original engine's geometry."""
    d = 1 if action == "BUY" else -1
    dec = 4 if close < 10 else 2
    f = lambda x: round(x, dec)
    return {"price": f(close),
            "tp1": f(close + d * atr * 1.0),
            "tp2": f(close + d * atr * 1.5),
            "tp3": f(close + d * atr * 2.0),
            "sl":  f(close - d * atr * 1.0),
            "decimals": dec}
