"""
Telegram dispatch - single recipient (Blume), Marlene Panopticon voice.
The old engine's channel routing and admin broadcast list are gone.

build_* return the message text (testable without a network call); the
public functions send it.
"""
import requests
import config
import sessions

API = f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/sendMessage"


def _send(text):
    if not config.TELEGRAM_TOKEN or not config.BLUME_CHAT_ID:
        print("[notify] Telegram not configured - message suppressed:\n" + text)
        return False
    try:
        r = requests.post(API, json={"chat_id": config.BLUME_CHAT_ID, "text": text,
                                     "parse_mode": "HTML"}, timeout=20)
        if r.status_code != 200:
            print(f"[notify] Telegram error {r.status_code}: {r.text}")
            return False
        return True
    except Exception as e:
        print(f"[notify] Telegram send failed: {e}")
        return False


def build_alert(asset_label, signal, levels, time_str):
    icon = "\U0001F7E2" if signal["action"] == "BUY" else "\U0001F534"
    trig = ", ".join(signal["triggers"]) if signal.get("triggers") else "-"
    return (
        f"<b>{icon} {asset_label} - {signal['action']}</b>\n"
        f"Execution: {levels['price']}\n"
        f"Confidence: <b>{signal['confidence_label']}</b> ({signal['confidence']}/100)\n"
        f"Confluence: <i>{trig}</i>\n"
        f"Session: {sessions.current_session()}\n"
        f"Macro: <i>{signal.get('macro', 'n/a')}</i>\n\n"
        f"\U0001F3AF TP1 {levels['tp1']}  (1.0x ATR)\n"
        f"\U0001F3AF TP2 {levels['tp2']}  (1.5x ATR)\n"
        f"\U0001F3AF TP3 {levels['tp3']}  (2.0x ATR)\n"
        f"\U0001F6D1 SL  {levels['sl']}  (1.0x ATR)\n\n"
        f"{time_str}\n"
        f"<i>Target locked by Marlene Panopticon</i>"
    )


def build_ping(provider_name, regime):
    return (
        "\U0001F441 <b>Marlene Panopticon - Status</b>\n"
        "Engine: <b>ONLINE (Stock Development, Python)</b>\n"
        f"Feed: <b>{provider_name}</b>\n"
        f"Macro regime: <b>{regime or 'syncing'}</b>\n"
        "<i>Continuous surveillance engaged. Awaiting structural anomalies.</i>"
    )


def alert(asset_label, signal, levels, time_str):
    return _send(build_alert(asset_label, signal, levels, time_str))


def ping(provider_name, regime):
    return _send(build_ping(provider_name, regime))


def error(text):
    return _send(f"\u26a0 <b>Marlene Panopticon - Alert</b>\n{text}")
