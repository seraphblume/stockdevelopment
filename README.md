# Stock Development — Quant Engine (Python)

[![License: MIT](https://img.shields.io/badge/License-MIT-6f5ba6?style=flat-square)](LICENSE)
![Python](https://img.shields.io/badge/Python-3.11+-6f5ba6?style=flat-square)
![Signals](https://img.shields.io/badge/signals-not%20financial%20advice-6f5ba6?style=flat-square)

*Marlene Panopticon architecture — Python rebuild of the Apps Script V12.x engine.*

![Stock Development — the sd command-line interface](preview/SD_Preview_1.png)

A local, zero-cost **manual-trading signal engine** for Gold, WTI Crude, and the
USD majors. It surveils 15-minute candles, computes structure, gates signals
through the FRED macro regime, and pings a single Telegram recipient on a regime
change. It does **not** trade — you read the alert and pull the trigger.

---

## Status — complete (full engine + CLI)

Run offline (no keys) to sanity-check the indicators:
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python demo.py
```

The live engine is driven through `cli.py` (run `python cli.py` for the banner):
```bash
python cli.py status         # regime, feed, and recent signals at a glance
python cli.py ping           # test the Telegram link
python cli.py backfill       # seed candle history into SQLite
python cli.py once           # one full cycle now
python cli.py run            # always-on daemon, one cycle per closed 15m bar
python cli.py refresh-macro  # pull the FRED regime now
python cli.py trim           # trim the candle archive
```
(The legacy `python engine.py --once / --ping / ...` flags still work.)

---

## CLI

A styled front-end (`cli.py`) wraps everything — run `./sd` for the menu:

```
./sd run        # always-on daemon
./sd once       # single signal cycle
./sd status     # feed, regime, last signal + candle count per asset
./sd backfill   # seed candle history
./sd ping       # Telegram status card
./sd macro      # refresh the FRED regime
./sd trim --keep N
./sd assets     # tracked instruments + their feeds

./sd config                          # show credentials (secrets masked)
./sd config set TELEGRAM_TOKEN       # hidden prompt; or pass the value inline
./sd tune                            # list indicator params + current values
./sd tune set ema_fast 9             # override a param (persists in settings.json)
./sd tune reset [param]              # revert to code defaults
./sd donate                          # support development
```

First run: `chmod +x sd`. For a global command, alias it:
`echo "alias sd=\"$PWD/sd\"" >> ~/.zshrc`. The legacy flags
(`python engine.py --once`, etc.) still work. The banner is the ZepheniaLabs
emblem; color auto-disables when output isn't a terminal (e.g. under launchd).

## Publishing

Before pushing to GitHub:
- `.env` (your real keys) is gitignored — confirm it isn't staged: `git status`.
- `.env.example` and `settings.json` carry no secrets; `settings.json` is gitignored.
- `PAYPAL_URL` (top of `cli.py`) is the author's donation link behind `./sd donate` — leave it as-is so users can support development.
- Users configure their own copy with `./sd config set <KEY>` — no code edits.

## Architecture

```
config.py      Asset registry (Gold, WTI, EUR/GBP/JPY/NZD/CHF) + all tunable params
providers.py   DataProvider interface -> TwelveData | OANDA | yfinance (one-line swap)
storage.py     SQLite: candle history, signal log, per-asset edge state
sessions.py    FX session detection + market-open guard
indicators.py  EMAs, ATR, swings, FVG/IFVG, Fib OTE, Breaker, M/W/V
signals.py     Confluence rule + confidence score + ATR TP/SL
macro.py       FRED regime engine + asset-class confluence matrix
notify.py      Single-recipient Telegram dispatch (Marlene voice)
engine.py      The signal engine core + always-on daemon (legacy flag interface)
cli.py         Styled `sd` front-end — status, config, tune, donate, run, ...
banner.py      ZepheniaLabs emblem (terminal banner art)
sd             Thin launcher: `./sd <command>` -> cli.py
demo.py        Offline verification harness
com.zephenialabs.stockdev.plist   launchd template (keep it always-on)
```

---

## The signal rule — "core + confidence tag"

A signal **fires** only when the core aligns:

1. **Trend bias** — bullish if `close > EMA200` *and* `EMA11 > EMA35`; bearish if
   both point down; otherwise **WAIT**.
2. **At least one structural trigger** in that direction: OTE zone, breaker retest,
   M/W/V reversal, or price inside a directional FVG.

The remaining structural factors plus the FRED regime set a **confidence tag**
(score /100 → Low / Medium / High) that rides along in the alert — it annotates
conviction, it doesn't gate the fire. Macro alignment nudges it ±20.

Alerts are **edge-triggered**: one ping per BUY↔SELL↔WAIT transition, not one
every bar. State lives in SQLite, so it survives restarts.

### Tuning (all in `config.PARAMS`)
The definition-sensitive heuristics are the knobs:
`swing_n` (pivot sensitivity), `dt_db_tol` (double top/bottom tightness),
`v_atr_mult` / `v_max_bars` (V/A steepness). Confidence weighting lives in
`signals.py`.

---

## Data provider

`DATA_PROVIDER` in `.env` picks the source; all three sit behind one interface.

| Provider | Notes |
|---|---|
| **oanda** | Best fit (Gold/WTI/FX as one instrument list, free demo). Catch: Mexico routes to OANDA Global Markets, the one division the v20 API excludes — test whether a token issues first. |
| **twelvedata** | Region-safe fallback. Free key works anywhere; your narrow set fits the free daily budget at 15-min. |
| **yfinance** | No key, but unofficial/throttled — backfill & tinkering only. Gold/oil via futures proxies. |

Settle it: open a free OANDA demo → *Manage API Access* → try to generate a v20
token. Issues → `DATA_PROVIDER=oanda`; blocked → free Twelve Data key →
`DATA_PROVIDER=twelvedata`. Nothing else changes.

**Mixed feed:** WTI is a paid-tier symbol on Twelve Data, so `oil` carries a
per-asset `provider: yfinance` override in `config.py` — it pulls WTI via `CL=F`
while gold + the FX majors stay on Twelve Data (≈576 calls/day for those six,
well under the 800 free cap). Any asset can override its provider the same way.

---

## Keep it always-on (macOS)

Edit `com.zephenialabs.stockdev.plist` (replace the paths), then:
```bash
cp com.zephenialabs.stockdev.plist ~/Library/LaunchAgents/
launchctl load ~/Library/LaunchAgents/com.zephenialabs.stockdev.plist
```
launchd restarts it on reboot/crash; logs land in `data/engine.log`.

### Maintenance (automatic, inside the daemon)
Mirroring the old Apps Script triggers, the running daemon handles its own upkeep
on local wall-clock — no extra jobs to schedule:
- **Monday ~00:00** — weekly FRED macro refresh (CPI/NFP are monthly data; no need
  to poll more often). The regime persists to SQLite and survives restarts.
- **Saturday ≥ 09:00** — trims each symbol's candle archive to the last
  `keep_bars` (default 5000, ~52 days). Archive-only: signals always recompute
  from a fresh provider pull, so this never touches calculations.

You can also run either on demand: `python engine.py --refresh-macro` /
`python engine.py --trim`.

---

## Setup notes

`cp .env.example .env`, then fill in your provider key, FRED key, and Telegram
token (or set them with `./sd config set <KEY>`). `.env` is gitignored — keep
it that way. A signal alert repaints if evaluated mid-bar; the daemon runs ~20s
after each close to avoid that.

## License

MIT — see [`LICENSE`](LICENSE). Free to use, modify, and distribute; the only
condition is keeping the copyright notice. It ships **as-is, without warranty** —
it's a signal tool, not financial advice; you place your own trades.
