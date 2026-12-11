"""Messages out: Slack, Telegram, WhatsApp. Send only. Nothing is ever read from these services, so a message there cannot instruct the agent.
Each has a ceiling on how sensitive a message may be, and a limit of 30 messages an hour. Tokens are stored owner-only and never shown again."""
import time

from . import core, people as pp
from .net import NetError, redact, request

EVENTS = {"digest": "The daily brief", "ingest": "New meeting notes", "task": "Tasks given to someone"}
MAX_PER_HOUR = 30
_sent = {}


def _slack(c, sec, text):
    r = request("https://slack.com/api/chat.postMessage", {"channel": c["channel"], "text": text}, {"Authorization": "Bearer " + sec["token"]}, hosts={"slack.com"})
    if not r.get("ok"):
        raise NetError("Slack says: " + str(r.get("error")).replace("_", " "))


def _telegram(c, sec, text):
    r = request(f"https://api.telegram.org/bot{sec['token']}/sendMessage", {"chat_id": c["chat"], "text": text}, hosts={"api.telegram.org"})
    if not r.get("ok"):
        raise NetError("Telegram says: " + str(r.get("description")))


def _telegram_find(c, sec):
    """Nobody should have to look up a chat number: the person messages the bot once, and we read which chat that was."""
    if c.get("chat"):
        return c
    r = request(f"https://api.telegram.org/bot{sec['token']}/getUpdates", hosts={"api.telegram.org"})
    chats = [u.get("message", u.get("my_chat_member", {})).get("chat", {}) for u in r.get("result", [])]
    chats = [x for x in chats if x.get("id")]
    if not chats:
        raise NetError("the bot has not been messaged yet. Open it in Telegram, send it any message, then press Connect again")
    return c | {"chat": str(chats[-1]["id"]), "chat_name": chats[-1].get("title") or chats[-1].get("first_name") or "your chat"}


def _whatsapp(c, sec, text):
    for n in [x.strip().lstrip("+") for x in c["to"].split(",") if x.strip()]:
        request(f"https://graph.facebook.com/v20.0/{c['phone_id']}/messages", {"messaging_product": "whatsapp", "to": n, "type": "text", "text": {"body": text}},
                {"Authorization": "Bearer " + sec["token"]}, hosts={"graph.facebook.com"})


CHANNELS = {
    "slack": {"label": "Slack", "send": _slack, "fields": [{"key": "token", "label": "Bot token", "secret": True, "hint": "starts with xoxb-"}, {"key": "channel", "label": "Channel", "hint": "for example #general"}],
              "steps": ["Open api.slack.com/apps, choose Create New App, then From scratch.", "Under OAuth & Permissions, add the bot scope chat:write and press Install to Workspace.",
                        "Copy the Bot User OAuth Token, and in Slack type /invite @your-app in the channel."], "link": "https://api.slack.com/apps"},
    "telegram": {"label": "Telegram", "send": _telegram, "find": _telegram_find, "fields": [{"key": "token", "label": "Bot token", "secret": True, "hint": "looks like 123456:ABC..."}],
                 "steps": ["In Telegram, message @BotFather, send /newbot and follow it.", "Copy the token it gives you.", "Open your new bot and send it any message, so it knows where to write."], "link": "https://t.me/BotFather"},
    "whatsapp": {"label": "WhatsApp", "send": _whatsapp, "fields": [{"key": "token", "label": "Access token", "secret": True, "hint": "from the Meta app dashboard"}, {"key": "phone_id", "label": "Phone number ID", "hint": "digits"},
                                                                    {"key": "to", "label": "Send to", "hint": "numbers with country code, comma separated"}],
                 "steps": ["Open developers.facebook.com, create an app and add WhatsApp.", "Copy the access token and the phone number ID from its API Setup page.",
                           "Each person must message that number first. WhatsApp only allows free text within 24 hours of their last message."], "link": "https://developers.facebook.com/apps"},
}


def _need(by):
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can manage messaging")


def _state(name) -> dict:
    return core.settings().get("channels", {}).get(name, {})


def status(name) -> dict:
    ch, st = CHANNELS[name], _state(name)
    return {"id": name, "label": ch["label"], "fields": ch["fields"], "steps": ch["steps"], "link": ch["link"], "on": bool(st.get("on")), "config": st.get("config", {}), "events": st.get("events", ["digest"]),
            "max_access": st.get("max_access", "staff")}


def all_status(by) -> list:
    _need(by)
    return [status(n) for n in CHANNELS]


def connect(by, name, d) -> dict:
    """Save and prove it in one step: a test message is sent, and nothing is kept if that fails."""
    _need(by)
    ch = CHANNELS[name]
    old, sec = _state(name), core.read_secret("channel-" + name)
    conf = {f["key"]: str(d.get(f["key"]) or old.get("config", {}).get(f["key"], "")).strip() for f in ch["fields"] if not f.get("secret")}
    for f in ch["fields"]:
        if f.get("secret") and (d.get(f["key"]) or "").strip():
            sec[f["key"]] = d[f["key"]].strip()
        if not (sec if f.get("secret") else conf).get(f["key"]):
            raise ValueError("fill in: " + f["label"])
    level = d.get("max_access", old.get("max_access", "staff"))
    events = [e for e in d.get("events", old.get("events", ["digest"])) if e in EVENTS]
    if level not in core.LEVELS:
        raise ValueError("choose who reads this channel")
    try:
        conf = ch["find"](conf, sec) if ch.get("find") else conf
        ch["send"](conf, sec, "The Crescer agent is connected here.")
    except NetError as e:
        raise ValueError(redact(str(e), sec))
    core.write_secret("channel-" + name, sec)
    core.update_settings(lambda s: s.setdefault("channels", {}).__setitem__(name, {"on": True, "config": conf, "events": events, "max_access": level, "by": by["id"], "when": core.now_iso()}))
    core.audit(by["id"], "channel.connect", name)
    return status(name)


def disconnect(by, name) -> dict:
    _need(by)
    CHANNELS[name]
    core.delete_secret("channel-" + name)
    core.update_settings(lambda s: s.get("channels", {}).pop(name, None))
    core.audit(by["id"], "channel.disconnect", name)
    return status(name)


def ready(level="staff") -> list:
    """Names of the services that may carry a message of this level."""
    return [CHANNELS[n]["label"] for n in CHANNELS if _state(n).get("on") and core.level_of(level) <= core.level_of(_state(n).get("max_access", "staff"))]


def deliver(text, level="staff", event="ingest") -> list:
    """Send to every connected service that wants this event and may carry this level. event None means someone confirmed this exact message. Never raises.
    text may be a function: it is then called with each service's own level, so one brief reaches each place with only what that place may see."""
    sent = []
    for name, ch in CHANNELS.items():
        st = _state(name)
        if not st.get("on") or (event is not None and event not in st.get("events", [])) or (not callable(text) and core.level_of(level) > core.level_of(st.get("max_access", "staff"))):
            continue
        now = time.time()
        recent = [t for t in _sent.get(name, []) if now - t < 3600]
        if len(recent) >= MAX_PER_HOUR:
            core.audit("system", "channel.rate-limited", name)
            continue
        _sent[name] = recent + [now]
        sec = core.read_secret("channel-" + name)
        try:
            ch["send"](st["config"], sec, (text(core.level_of(st.get("max_access", "staff"))) if callable(text) else text)[:3000])
            sent.append(ch["label"])
        except Exception as e:  # noqa: BLE001
            core.audit("system", "channel.failed", f"{name}: {redact(str(e), sec)[:150]}")
    return sent
