"""Market-session utilities, ported from the Apps Script engine (UTC-based)."""
from datetime import datetime, timezone


def current_session(now=None):
    h = (now or datetime.now(timezone.utc)).hour
    s = []
    if h >= 22 or h < 7:  s.append("Sydney")
    if 0 <= h < 9:        s.append("Tokyo")
    if 8 <= h < 17:       s.append("London")
    if 13 <= h < 22:      s.append("New York")
    return " / ".join(s) if s else "Off-Hours"


def market_likely_open(now=None):
    n = now or datetime.now(timezone.utc)
    d, h = n.weekday(), n.hour          # weekday(): Mon=0 ... Sun=6
    # FX week opens ~Sun 22:00 UTC, closes ~Fri 22:00 UTC
    if d == 5:              return False    # Saturday
    if d == 6 and h < 22:   return False    # Sunday, pre-open
    if d == 4 and h >= 22:  return False    # Friday, post-close
    return True
