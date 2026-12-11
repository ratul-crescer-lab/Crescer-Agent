"""Notifications: console, an outbox folder, and (if the C-suite has connected them) Slack / Telegram / WhatsApp."""
from datetime import datetime
from pathlib import Path


def send(message: str, outbox: Path, level: str = "staff", event: str = "ingest") -> None:
    print("[notify] " + message.replace("\n", "\n         "))
    outbox.mkdir(parents=True, exist_ok=True)
    (outbox / f"{datetime.now():%Y%m%d-%H%M%S-%f}.txt").write_text(message, encoding="utf-8")
    try:
        from . import channels
        channels.deliver(message, level, event)
    except Exception:  # noqa: BLE001 - a broken channel must never break ingestion or the scheduler
        pass
