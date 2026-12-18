"""Read meeting notes from inbox/ (Gemini exports, plain notes, pasted notes) and turn them into meetings, tasks and decision drafts.
Workflow: workflows/meeting-to-board/"""
import hashlib
from datetime import datetime
from pathlib import Path

from . import core
from .extract import is_note, parse_note
from . import llm_extract
from .notify import send
from .pipeline import load_people, process_note
from .store import load_json, save_json, write_atomic

SKIP = {"readme.md", "index.md"}


def hold(floors: dict, meta=None) -> None:
    """The meeting-notes bot is off: the notes wait in inbox/ unread. Remember each one's level now, so that when the bot is
    switched back on a note from a restricted folder is still filed at that level, never below it."""
    with core.LOCK:
        path = core.data_dir() / "state.json"
        state = load_json(path, {"files": {}, "runs": []})
        for name, level in floors.items():
            rec = state["files"].setdefault(name, {"hash": "", "status": "waiting", "failures": 0})
            rec["floor"] = level
            if meta:
                rec["meta"] = meta
            if rec.get("status") in ("done", "skipped"):
                rec["hash"] = ""                                 # an edited note is read again when the bot comes back
        save_json(path, state)


def run_once(force=False, floors=None, only=None, meta=None) -> dict:
    """floors: {file name: level}. A note from a restricted folder never becomes visible below that level.
    only: read just these inbox files (a note a person pasted or uploaded), leaving any others for the meeting-notes bot."""
    cfg, vault = core.config(), core.vault()
    state_path = core.data_dir() / "state.json"
    state = load_json(state_path, {"files": {}, "runs": []})
    pending = []
    for p in sorted([*(vault / "inbox").glob("*.txt"), *(vault / "inbox").glob("*.md")]):
        if p.name.lower() in SKIP or (only is not None and p.name not in only):
            continue
        data = p.read_bytes()
        fp = hashlib.sha256(data).hexdigest()[:16]
        rec = state["files"].get(p.name)
        if floors and p.name in floors:
            rec = state["files"].setdefault(p.name, {"hash": fp, "status": "new", "failures": 0})
            rec["floor"] = floors[p.name]
            if meta:
                rec["meta"] = meta                                 # the meeting folder it came from
        if rec and rec["hash"] == fp and (rec["status"] in ("done", "skipped") or rec.get("failures", 0) >= cfg["failure_limit"]):
            continue
        # WHY: "only" means a person handed this one over as a note; files the app finds by itself must pass the strict test
        if not (only and p.name in only) and not is_note(data.decode("utf-8", "replace"), p.name):
            state["files"][p.name] = {"first": datetime.now().isoformat()[:10], **(rec or {}), "hash": fp, "status": "skipped", "failures": 0}     # not a meeting note: left alone
            continue
        pending.append((p, fp))
    now = datetime.now().isoformat(timespec="seconds")
    if not pending:
        return {"quiet": True, "detail": "No new meeting notes", "meetings": [], "failed": []}

    def order(x):
        try:
            return (parse_note(x[0].read_text(encoding="utf-8"), x[0].stem)["date"] or "9999", x[0].name)
        except Exception:  # noqa: BLE001 - unreadable notes sort last and fail one at a time
            return ("9999", x[0].name)
    pending.sort(key=order)
    people = load_people()
    results, failed, how = [], [], {}
    pre = {}
    for p, fp in pending:                      # slow model calls happen outside the lock
        try:
            pre[p.name], how[p.name] = llm_extract.extract(p.read_text(encoding="utf-8"), p.stem)
        except Exception:  # noqa: BLE001 - bad file: let the per-note handler below record the failure
            pass
    with core.LOCK:
        for p, fp in pending:
            rec = state["files"].setdefault(p.name, {"hash": fp, "status": "new", "failures": 0})
            if rec["hash"] != fp:
                rec.update(hash=fp, status="new", failures=0)
            try:
                results.append(process_note(p, vault, people, cfg, pre.get(p.name), rec.get("floor", "staff"), rec.get("meta")))
                rec.update(status="done", failures=0)
                rec.setdefault("first", now[:10])
            except Exception as e:  # noqa: BLE001
                rec["failures"] += 1
                rec["status"] = "failed"
                rec["error"] = repr(e)[:200]
                failed.append((p.name, repr(e)[:120]))
            save_json(state_path, state)
    for r in results:
        core.log("ingest", f"{r['meeting']} filed. Tasks: {' '.join(r['created'] + r['updated'])[:120] or 'none'}. Decision drafts: {' '.join(r['decisions'])[:60] or 'none'}", "meeting-notes")
    decided = sum(len(r["decisions"]) for r in results)
    created = sum(len(r["created"]) for r in results)
    updated = sum(len(r["updated"]) for r in results)
    unresolved = sorted({n for r in results for n in r["unresolved_names"]})
    lines = [f"Ingest: {len(results)} new meeting note(s), {created} new task(s), {updated} updated, {decided} decision draft(s) waiting for confirmation."]
    needs = sum(len(r["review"]) for r in results)
    if needs:
        lines.append(f"{needs} task(s) are in Needs review (owner or topic unclear).")
    if any(r["restricted"] for r in results):
        lines.append("Some notes look confidential and were set to C-suite only; please review.")
    if unresolved:
        lines.append("Names not on the team list: " + ", ".join(unresolved))
    if how:
        lines.append("Extraction: " + ", ".join(f"{k} via {v}" for k, v in how.items()))
    lines += [f"Could not process {n}: {e}" for n, e in failed]
    from . import history, indexes
    indexes.rebuild_all()
    history.rebuild()
    send("\n".join(lines), core.data_dir() / "outbox")
    return {"quiet": False, "detail": f"{len(results)} meeting(s), {created} new task(s), {updated} updated, {decided} decision draft(s)", "failed": [f[0] for f in failed],
            "created": created, "updated": updated, "unresolved": unresolved, "meetings": results}


def add_pasted_note(title: str, text: str) -> str:
    """Save a pasted/uploaded note into inbox/, then ingest immediately."""
    name = f"{datetime.now():%Y%m%d-%H%M%S}-{core.slug(title)}.txt"
    gem = "Notes by Gemini" in text or "### **Next steps**" in text
    name = name.replace(".txt", ".md") if gem else name
    body = text if gem or text.lower().lstrip().startswith("title:") else f"Title: {title}\n{text}"
    write_atomic(core.vault() / "inbox" / name, body)
    return name
