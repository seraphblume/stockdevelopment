#!/usr/bin/env python3
"""
ZepheniaLabs - Stock Development CLI.

A styled front-end over the signal engine. Run `sd` (or `python cli.py`) with no
arguments for the command menu.
"""
import os
import sys
import argparse

import banner

# --- set your PayPal.me handle (or full URL) here -------------------------
PAYPAL_URL = "https://paypal.me/mos7chan"
# --------------------------------------------------------------------------


def _supports_color():
    return (sys.stdout.isatty()
            and os.environ.get("NO_COLOR") is None
            and os.environ.get("TERM") not in (None, "", "dumb"))

COLOR = _supports_color()

def paint(s, code):
    return f"\033[{code}m{s}\033[0m" if COLOR else s

# Resize the terminal window on launch so the banner fits. Terminal.app and
# iTerm2 honor the CSI 8;rows;cols t sequence; terminals that don't just ignore
# it. Set SD_NO_RESIZE=1 to disable, or change these dimensions.
TERM_COLS, TERM_ROWS = 113, 50

def _resize_terminal():
    if sys.stdout.isatty() and not os.environ.get("SD_NO_RESIZE"):
        sys.stdout.write(f"\033[8;{TERM_ROWS};{TERM_COLS}t")
        sys.stdout.flush()

HEAD  = "38;5;43"      # section headers (teal)
TITLE = "38;5;141"     # ZL lavender
NAME  = "1;37"         # command names (bold white)
OK    = "38;5;43"
DIM   = "2"
ERR   = "1;31"

COMMANDS = [
    ("run",      "Start the always-on surveillance daemon"),
    ("once",     "Run a single signal cycle now"),
    ("backfill", "Seed candle history into the local store"),
    ("status",   "Show engine state: feed, regime, last signals"),
    ("ping",     "Send a status card to Telegram"),
    ("macro",    "Refresh the FRED macro regime now"),
    ("trim",     "Trim the candle archive (--keep N)"),
    ("assets",   "List tracked instruments and their feeds"),
]

CONFIG_CMDS = [
    ("config", "View or set credentials (tokens, API keys)"),
    ("tune",   "View or set indicator params (EMA, Fib, ...)"),
    ("donate", "Support development via PayPal"),
]

FEEDS = [
    ("twelvedata", "Twelve Data free tier - gold + FX majors (default)"),
    ("yfinance",   "Yahoo Finance - WTI crude / backfill"),
    ("oanda",      "OANDA v20 practice - all instruments (region-locked)"),
]

EXAMPLES = ["sd run", "sd status", "sd config set TELEGRAM_TOKEN", "sd tune set ema_fast 9"]

# ----------------------------------------------------------------- .env helpers
ENV_KEYS = ["DATA_PROVIDER", "TWELVEDATA_API_KEY", "OANDA_API_TOKEN",
            "OANDA_ACCOUNT_ID", "OANDA_ENV", "FRED_API_KEY",
            "TELEGRAM_TOKEN", "BLUME_CHAT_ID"]
SECRET_KEYS = {"TWELVEDATA_API_KEY", "OANDA_API_TOKEN", "FRED_API_KEY",
               "TELEGRAM_TOKEN", "BLUME_CHAT_ID"}

def _env_path():
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env")

def _mask(v):
    if not v:
        return paint("(unset)", DIM)
    return ("\u2022" * max(len(v) - 4, 0)) + v[-4:] if len(v) > 4 else "\u2022\u2022\u2022\u2022"

def _set_env(key, value):
    path = _env_path()
    lines = open(path).read().splitlines() if os.path.exists(path) else []
    for i, ln in enumerate(lines):
        if ln.strip().startswith(key + "="):
            lines[i] = f"{key}={value}"
            break
    else:
        lines.append(f"{key}={value}")
    with open(path, "w") as f:
        f.write("\n".join(lines) + "\n")

# ----------------------------------------------------------------- tunables
TUNABLES = {
    "ema_fast":   (int,   "Fast EMA period"),
    "ema_slow":   (int,   "Slow EMA period"),
    "ema_macro":  (int,   "Macro / trend EMA period"),
    "atr_period": (int,   "ATR period (TP/SL sizing)"),
    "swing_n":    (int,   "Fractal swing half-width"),
    "ote_low":    (float, "Fib OTE lower bound"),
    "ote_high":   (float, "Fib OTE upper bound"),
    "dt_db_tol":  (float, "Double top/bottom tolerance"),
    "v_atr_mult": (float, "V/A reversal steepness (ATRs)"),
    "v_max_bars": (int,   "V/A reversal window (bars)"),
    "fetch_count":(int,   "Candles fetched per cycle"),
}


def render_help():
    print()
    print(banner.render(COLOR))
    print()
    print(paint("  ZepheniaLabs \u00b7 Stock Development", TITLE))
    print(paint("  Marlene Panopticon \u2014 manual-trading signal engine", DIM))
    print()
    print(paint("USAGE", HEAD))
    print(f"  {paint('sd', '1')} <command> [options]\n")
    print(paint("COMMANDS", HEAD))
    for name, desc in COMMANDS:
        print(f"  {paint(name.ljust(10), NAME)} {paint(desc, DIM)}")
    print()
    print(paint("CONFIG", HEAD))
    for name, desc in CONFIG_CMDS:
        print(f"  {paint(name.ljust(10), NAME)} {paint(desc, DIM)}")
    print()
    print(paint("FEEDS", HEAD))
    for name, desc in FEEDS:
        print(f"  {paint(name.ljust(10), NAME)} {paint(desc, DIM)}")
    print()
    print(paint("EXAMPLES", HEAD))
    for ex in EXAMPLES:
        print(f"  {paint('%', DIM)} {ex}")
    print()
    print(paint("  Run 'sd <command> --help' for details.", DIM))
    print()


# ----------------------------------------------------------------- handlers
def cmd_run(argv):
    import engine
    engine.run_daemon()

def cmd_once(argv):
    import engine
    _, regime = engine.setup()
    engine.run_once(regime)

def cmd_backfill(argv):
    import engine
    engine.backfill_history()

def cmd_ping(argv):
    import engine, notify
    primary, regime = engine.setup()
    notify.ping(primary.name, regime.get("regime"))

def cmd_macro(argv):
    import config, macro
    print(macro.refresh() if config.FRED_API_KEY else "FRED key missing")

def cmd_trim(argv):
    import config, storage
    ap = argparse.ArgumentParser(prog="sd trim")
    ap.add_argument("--keep", type=int, default=config.SCHEDULE["keep_bars"],
                    help="candles to retain per symbol")
    a = ap.parse_args(argv)
    storage.init_db()
    print("trimmed:", storage.trim_all(a.keep, list(config.ASSETS)))

def cmd_assets(argv):
    import config
    print()
    print(paint("  Tracked instruments", HEAD))
    for k, m in config.ASSETS.items():
        feed = m.get("provider") or config.DATA_PROVIDER
        print(f"  {paint(k.ljust(5), NAME)} {m['label'].ljust(20)} "
              f"{paint(feed.ljust(11), DIM)} [{m['klass']}]")
    print()

def cmd_status(argv):
    import config, storage, sessions
    storage.init_db()
    reg = storage.load_regime() or {}
    print()
    print(paint("  Stock Development \u2014 status", TITLE))
    print(f"  Feed (default) : {paint(config.DATA_PROVIDER, NAME)}")
    print(f"  Session        : {sessions.current_session()}   "
          f"market_open={sessions.market_likely_open()}")
    print(f"  Macro regime   : {paint(str(reg.get('regime')), NAME)}   "
          f"(YoY {reg.get('yoy')}  jobs {reg.get('jobs_delta')})")
    print()
    print(paint("  asset    feed         last signal   candles", DIM))
    for k, m in config.ASSETS.items():
        action, _ = storage.last_state(k)
        feed = m.get("provider") or config.DATA_PROVIDER
        print(f"  {k.ljust(8)} {feed.ljust(12)} {str(action or '-').ljust(13)} "
              f"{storage.candle_count(k)}")
    print()

def cmd_config(argv):
    import config
    if argv and argv[0] == "set":
        if len(argv) < 2:
            print(paint("  usage: sd config set <KEY> [VALUE]", DIM)); return
        key = argv[1].upper()
        if key not in ENV_KEYS:
            print(paint(f"  unknown key '{key}'", ERR))
            print(paint("  options: " + ", ".join(ENV_KEYS), DIM)); return
        if len(argv) >= 3:
            value = argv[2]
        elif key in SECRET_KEYS:
            import getpass
            value = getpass.getpass(f"  {key} (hidden): ")
        else:
            value = input(f"  {key}: ")
        _set_env(key, value)
        shown = _mask(value) if key in SECRET_KEYS else value
        print(paint(f"  {key} updated \u2192 {shown}", OK))
        print(paint("  (re-run any command to pick it up; restart the daemon if running)", DIM))
        return
    print()
    print(paint("  Configuration  (.env)", TITLE))
    for k in ENV_KEYS:
        v = getattr(config, k, "") or os.environ.get(k, "")
        disp = _mask(v) if k in SECRET_KEYS else (v or paint("(unset)", DIM))
        print(f"  {k.ljust(20)} {disp}")
    print()
    print(paint("  set with:  sd config set <KEY> [VALUE]   (omit VALUE for a hidden prompt)", DIM))
    print()

def cmd_tune(argv):
    import config
    if argv and argv[0] == "set":
        if len(argv) < 3:
            print(paint("  usage: sd tune set <param> <value>", DIM)); return
        p, raw = argv[1], argv[2]
        if p == "fib_levels":
            try:
                value = [float(x) for x in raw.split(",")]
            except ValueError:
                print(paint("  fib_levels: comma-separated numbers, e.g. 0.382,0.5,0.618,0.705,0.786", ERR)); return
        elif p in TUNABLES:
            typ = TUNABLES[p][0]
            try:
                value = typ(raw)
            except ValueError:
                print(paint(f"  {p} expects {typ.__name__}", ERR)); return
        else:
            print(paint(f"  unknown param '{p}'", ERR)); return
        config.set_override(p, value)
        print(paint(f"  {p} = {value}   (restart the daemon to apply)", OK))
        return
    if argv and argv[0] == "reset":
        target = argv[1] if len(argv) > 1 else None
        config.clear_override(target)
        print(paint(f"  reset {'all params' if target is None else target} to defaults", OK))
        return
    ov = config.get_overrides()
    print()
    print(paint("  Indicator parameters", TITLE))
    print(paint("  (* = overridden;  edit with: sd tune set <param> <value>)", DIM))
    print()
    for p, (typ, desc) in TUNABLES.items():
        mark = paint("*", OK) if p in ov else " "
        print(f"  {mark} {p.ljust(12)} {str(config.PARAMS[p]).ljust(8)} {paint(desc, DIM)}")
    mark = paint("*", OK) if "fib_levels" in ov else " "
    print(f"  {mark} {'fib_levels'.ljust(12)} {paint(str(config.PARAMS['fib_levels']), DIM)}")
    print()
    print(paint("  reset with:  sd tune reset [param]", DIM))
    print()

def cmd_donate(argv):
    print()
    print(banner.render(COLOR))
    print()
    print(paint("  Support Stock Development", TITLE))
    print("  Free and open-source, built solo at ZepheniaLabs. If it earns you")
    print("  an edge, a tip keeps development going.")
    print()
    print(f"  {paint('PayPal:', NAME)}  {PAYPAL_URL}")
    print()
    print(paint("  \u2014 Blume", DIM))
    print()
    try:
        import webbrowser
        webbrowser.open(PAYPAL_URL)
    except Exception:
        pass


DISPATCH = {
    "run": cmd_run, "once": cmd_once, "backfill": cmd_backfill, "status": cmd_status,
    "ping": cmd_ping, "macro": cmd_macro, "trim": cmd_trim, "assets": cmd_assets,
    "config": cmd_config, "tune": cmd_tune, "donate": cmd_donate,
}


def main():
    _resize_terminal()
    argv = sys.argv[1:]
    if not argv or argv[0] in ("-h", "--help", "help"):
        render_help()
        return
    cmd = argv[0]
    if cmd not in DISPATCH:
        print(paint(f"  Unknown command: {cmd}", ERR))
        render_help()
        return
    DISPATCH[cmd](argv[1:])


if __name__ == "__main__":
    main()
