"""Notifications: console, an outbox folder, and (if the C-suite has connected them) Slack / Telegram / WhatsApp."""
from datetime import datetime
from pathlib import Path


def send(message: str, outbox: Path, level: str = "staff", event: str = "ingest") -> None:
    print("[notify] " + message.replace("\n", "\n         "))
    from .store import write_atomic                              # GUARD: same rule as every other write, only inside the agent's own folders
    write_atomic(outbox / f"{datetime.now():%Y%m%d-%H%M%S-%f}.txt", message)
    try:
        from . import channels
        channels.deliver(message, level, event)
    except Exception:  # noqa: BLE001 - a broken channel must never break ingestion or the scheduler
        pass
