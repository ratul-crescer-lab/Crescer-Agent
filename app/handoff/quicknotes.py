"""Notes (quick notes and running notes): what a person writes down for the record, by hand. One file each in notes/, always readable by the whole team.
Every note has a project (from the approved list) and may have a sub-project the writer types, topic tags and the meeting it is about.
(Meeting notes that get turned into tasks are a different thing: see ingest.py.)"""
from . import catalog, core, indexes, people as pp, tags
from .store import dump_md, load_md, next_id

LIMIT = 5000
ACCESS = "staff"          # WHY: notes are for the whole team. Anything more sensitive belongs in a meeting note or a decision, which have levels


def _dir():
    d = core.vault() / "notes"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_for(p) -> list:
    """Newest first. Labellers see their own tasks and nothing else, so no notes."""
    if p["tier"] == "labeller" or pp.clearance(p) < core.level_of(ACCESS):
        return []
    out = []
    for f in _dir().glob("note-*.md"):
        fm, body = load_md(f)
        if fm.get("id") and core.level_of(fm.get("access", ACCESS)) <= pp.clearance(p):
            out.append(fm | {"text": body, "mine": may_change(p, fm)})
    return sorted(out, key=lambda n: (str(n.get("date") or ""), n["id"]), reverse=True)


def may_change(by, fm) -> bool:
    return by["tier"] == "c-suite" or fm.get("author") == by["id"]


def meeting_names(p) -> list:
    """Names a note or a brief can point to: the meeting folders and every series found in filed meetings."""
    from . import meeting_folders
    names = [f["name"] for f in meeting_folders.load().values() if core.level_of(f["access"]) <= pp.clearance(p)]
    names += [m["series"] for m in catalog.meetings(p) if m.get("series")]
    return sorted(dict.fromkeys(names), key=str.lower)


def subprojects(p) -> dict:
    """The sub-projects already used, per project, so people pick the same spelling instead of making a new one."""
    out = {}
    for n in list_for(p):
        if n.get("subproject"):
            out.setdefault(n["project"], set()).add(n["subproject"])
    return {k: sorted(v, key=str.lower) for k, v in out.items()}


def _fields(by, d, old=None) -> dict:
    old = old or {}
    text = str(d.get("text", old.get("text", "")) or "").strip()
    if not text:
        raise ValueError("write the note first")
    if len(text) > LIMIT:
        raise ValueError(f"a quick note is at most {LIMIT:,} characters")
    title = " ".join(str(d.get("title", old.get("title", "")) or "").split())[:90] or " ".join(text.splitlines()[0].split())[:90]
    project = str(d.get("project", old.get("project", "")) or "")
    if not project:
        raise ValueError("choose the project this note belongs to")
    project = tags.check_project(project)
    sub = " ".join(str(d.get("subproject", old.get("subproject", "")) or "").split())[:60]
    sub = next((s for s in subprojects(by).get(project, []) if s.lower() == sub.lower()), sub)      # one spelling per sub-project
    chosen = d.get("topics", old.get("topics")) or tags.suggest_topics(f"{title} {text}")
    topics = tags.check_topics(list(dict.fromkeys(chosen)))[:3]                                      # may be empty: the project is the tag that matters
    meeting, series = str(d.get("meeting", old.get("meeting", "")) or ""), str(d.get("series", old.get("series", "")) or "")
    if meeting:
        m = next((m for m in catalog.meetings(by) if m["id"] == meeting), None)
        if not m or core.level_of(m.get("access", ACCESS)) > core.level_of(ACCESS):
            # GUARD: the whole team reads notes, so a note cannot point at a meeting only some of them may open
            raise ValueError("choose a meeting the whole team can see")
        series = m.get("series", "")
    elif series and series != old.get("series") and series not in meeting_names(by):
        raise ValueError("unknown meeting name")
    return {"title": title, "project": project, "subproject": sub, "topics": topics, "meeting": meeting, "series": series, "text": text}


def _write(fm, text):
    dump_md(_dir() / f"{fm['id']}.md", fm, text)
    indexes.rebuild("notes")
    indexes.rebuild("topics")


def add(by, d) -> dict:
    if not pp.can(by, "add_note"):
        raise PermissionError("you cannot add notes")
    f = _fields(by, d)
    text = f.pop("text")
    with core.LOCK:
        fm = {"id": next_id("note", _dir()), **f, "date": core.now_iso()[:10], "author": by["id"], "access": ACCESS}
        _write(fm, text)
    core.audit(by["id"], "note.add", fm["id"])
    return fm


def _mine(by, nid):
    if not any(n["id"] == nid for n in list_for(by)):
        raise KeyError(nid)
    f = _dir() / f"{nid}.md"
    fm, body = load_md(f)
    if not may_change(by, fm):
        raise PermissionError("only the person who wrote a note, or the C-suite, can change it")
    return f, fm, body


def update(by, nid, d) -> dict:
    with core.LOCK:
        _, fm, body = _mine(by, nid)
        new = _fields(by, d, fm | {"text": body})
        text = new.pop("text")
        fm.update(new)
        _write(fm, text)
    core.audit(by["id"], "note.change", nid)
    return fm


def delete(by, nid) -> None:
    with core.LOCK:
        f, _, _ = _mine(by, nid)
        f.unlink()
        indexes.rebuild("notes")
        indexes.rebuild("topics")
    core.audit(by["id"], "note.delete", nid)
