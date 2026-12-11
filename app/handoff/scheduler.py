"""Background scheduler. Hermes-style guarantees: next run is advanced BEFORE dispatch (at-most-once), missed runs collapse into one,
one run per bot at a time, and a schedule that fails `failure_limit` times in a row is paused and reported."""
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from . import bots, core, schedule as sch, sources
from .notify import send

_running, _guard = set(), threading.Lock()
POOL = ThreadPoolExecutor(max_workers=3)


def _finish(bid, sid, rec):
    limit = core.config().get("failure_limit", 2)
    with core.LOCK:
        b = bots.get(bid)
        if b:
            for s in b["schedules"]:
                if s["id"] == sid:
                    s["last_status"] = rec["status"]
                    s["failures"] = 0 if rec["status"] == "ok" else s.get("failures", 0) + 1
                    if s["failures"] >= limit:
                        s["enabled"] = False
                        send(f"Schedule '{s['name']}' on {b['name']} was paused after {limit} failures: {rec.get('error', '')}", core.data_dir() / "outbox", "leads", "alert")
            bots.save(b)
    with _guard:
        _running.discard(bid)


def _go(b, s):
    rec = bots.run(b, s.get("task", ""), trigger="schedule")
    _finish(b["id"], s["id"], rec)


def tick(now=None):
    now = now or datetime.now()
    fired = []
    for b in bots.load_all():
        if not b.get("enabled"):
            continue
        for s in b["schedules"]:
            if not s.get("enabled") or not s.get("next_run") or datetime.fromisoformat(s["next_run"]) > now:
                continue
            with _guard:
                if b["id"] in _running:
                    continue
                _running.add(b["id"])
            with core.LOCK:                                 # advance first, then run
                fresh = bots.get(b["id"])
                for fs in fresh["schedules"]:
                    if fs["id"] == s["id"]:
                        nxt = sch.next_run(fs["spec"], now)
                        fs["next_run"] = nxt.isoformat(timespec="seconds") if nxt else None
                        if fs["next_run"] is None:
                            fs["enabled"] = False           # one-shot done
                        fs["last_run"] = now.isoformat(timespec="seconds")
                bots.save(fresh)
            POOL.submit(_go, fresh, s)
            fired.append((b["id"], s["id"]))
    return fired


_looking = threading.Lock()


def _look_again():
    if _looking.acquire(blocking=False):                    # a large folder can take a while: never two looks at once
        try:
            sources.refresh_due()
        finally:
            _looking.release()


def start(interval=20):
    def loop():
        while True:
            try:
                tick()
                POOL.submit(_look_again)
            except Exception as e:  # noqa: BLE001 - the loop must survive anything
                print("scheduler error:", repr(e), flush=True)
            time.sleep(interval)
    t = threading.Thread(target=loop, daemon=True, name="scheduler")
    t.start()
    return t
