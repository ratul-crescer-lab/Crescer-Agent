"""The Ingest button runs the whole flow, as the Work Engine ingests a raw file: read new notes into meetings and tasks, check names,
look for new projects, update the wiki from every source not yet checked, then the indexes and the record in knowledge/ingested.md.
One run at a time."""
import threading

from . import core, history, indexes, ingest, names, projects, sources

_busy = threading.Lock()
_state = {"running": False, "step": "", "result": "", "at": "", "by": ""}


def status() -> dict:
    return dict(_state)


def run(by) -> None:
    said = []
    try:
        _state["step"] = "Looking for new notes"
        for sid, s in sources.load().items():
            if s["kind"] in ("drive", "host", "ssh"):
                try:
                    sources.refresh(sid)
                except Exception as e:  # noqa: BLE001 - one bad folder must not stop the rest
                    said.append(f"One folder could not be read: {str(e)[:80]}.")
        r = ingest.run_once()
        said.insert(0, "No new notes waiting." if r.get("quiet") else r["detail"] + ".")
        _state["step"] = "Checking names with the company model"
        got = names.judge()
        changed = names.apply()
        if got.get("problem"):
            said.append("Name check: " + got["problem"] + ".")
        if got["checked"] or changed:
            said.append(f"{got['checked']} name(s) checked, {changed} item(s) corrected.")
        _state["step"] = "Looking for new projects"
        found = projects.detect()
        if found:
            said.append(f"New project suggested: {', '.join(found)}.")
        said.append(_wiki())
        indexes.rebuild_all()
        history.rebuild()
    except Exception as e:  # noqa: BLE001 - the button must always finish with an answer
        said.append("Stopped: " + str(e)[:160])
    finally:
        _state.update(running=False, step="", result=" ".join(said), at=core.now_iso())
        core.audit(by["id"], "ingest.manual", _state["result"][:200])
        _busy.release()


def _wiki() -> str:
    """Every source not yet checked, not three as the Librarian's own timer does. Uses the Librarian's switch, rules and level."""
    from . import bots, librarian
    b = bots.get("librarian")
    if not b or not b.get("enabled") or "library.propose" not in (b.get("may") or []):
        return "Wiki: skipped, the Librarian is switched off (Bots)."
    lvl = min(core.level_of(b.get("max_access", "staff")), core.TIERS["c-suite"])

    def step(n, total):
        _state["step"] = f"Updating the wiki: source {n} of {total}"
    _state["step"] = "Updating the wiki"
    try:
        r = librarian.run(b, bots._pseudo(lvl), "", limit=None, progress=step)
    except PermissionError as e:
        return f"Wiki: {e}."
    return "Wiki: " + r["output"]


def start(by) -> dict:
    if core.TIERS[by["tier"]] < core.TIERS["member"]:
        raise PermissionError("only team members can start this")
    if _busy.acquire(blocking=False):
        _state.update(running=True, step="Starting", result="", by=by["name"])
        threading.Thread(target=run, args=(by,), daemon=True).start()
    return status()
