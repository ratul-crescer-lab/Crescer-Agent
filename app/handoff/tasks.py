"""Tasks as markdown files, with per-tier permissions."""
from . import core, indexes, people as pp, tags
from .store import dump_md, load_md, next_id

STATUSES = ["unassigned", "open", "in-progress", "blocked", "done", "dropped"]


def _dir():
    return core.vault() / "tasks"


def load_all():
    out = []
    for f in sorted(_dir().glob("task-*.md")):
        fm, body = load_md(f)
        out.append(fm | {"quote": body})
    return out


def visible(p, t):
    if core.level_of(t.get("access", "staff")) > pp.clearance(p):
        return False
    if p["tier"] == "labeller":
        return t.get("owner") == p["id"]
    return True


def list_for(p):
    return [t for t in load_all() if visible(p, t)]


def _tier(pid):
    q = pp.get(pid)
    return core.TIERS[q["tier"]] if q else -1


def create(by, d):
    owner = d.get("owner") or "unassigned"
    title = (d.get("title") or "").strip()
    if not title:
        raise ValueError("a task needs a title")
    if owner != "unassigned" and not pp.get(owner):
        raise ValueError("unknown person " + owner)
    if pp.can(by, "create_task_any"):
        pass
    elif pp.can(by, "create_task_down") and (owner == by["id"] or (owner != "unassigned" and _tier(owner) < core.TIERS[by["tier"]])):
        pass
    elif pp.can(by, "create_task_self") and owner == by["id"]:
        pass
    else:
        raise PermissionError("you cannot assign a task to that person")
    access = d.get("access") or ("all" if owner != "unassigned" and pp.get(owner)["tier"] == "labeller" else "staff")
    if core.level_of(access) > pp.clearance(by):
        raise PermissionError("you cannot create material above your own level")
    if owner != "unassigned" and core.level_of(access) > core.TIERS[pp.get(owner)["tier"]]:
        raise ValueError("that person is not cleared to see this level")
    tid = next_id("task", _dir())
    status = d.get("status") or ("open" if owner != "unassigned" else "unassigned")
    front = {"id": tid, "title": title, "status": status, "status_confidence": "stated", "owner": owner,
             "stakeholders": d.get("stakeholders", []), "due": d.get("due") or None, "topics": tags.check_topics(d.get("topics", [])),
             "project": tags.check_project(d.get("project", "")), "source": {"manual": True, "by": by["id"]},
             "history": [{"date": core.now_iso()[:10], "by": by["id"], "from": None, "to": status, "note": "created by " + by["name"]}],
             "review": d.get("review") or "reviewed", "access": access, "created_by": by["id"]}
    if d.get("review_reason"):
        front["review_reason"] = str(d["review_reason"])[:200]
    with core.LOCK:
        dump_md(_dir() / f"{tid}.md", front, d.get("notes", ""))
    indexes.rebuild("tasks")
    if owner not in ("unassigned", by["id"]):
        from .notify import send
        send(f"{by['name']} assigned a task to {pp.get(owner)['name']}: {title}" + (f" (due {front['due']})" if front["due"] else ""), core.data_dir() / "outbox", access, "task")
    return front


def update(by, tid, d):
    f = _dir() / f"{tid}.md"
    if not f.exists():
        raise KeyError(tid)
    fm, body = load_md(f)
    if not visible(by, fm):
        raise KeyError(tid)
    own = fm["owner"] == by["id"]
    boss = pp.can(by, "update_task_any") or (pp.can(by, "update_task_down") and (own or fm.get("created_by") == by["id"] or fm["owner"] == "unassigned" or _tier(fm["owner"]) < core.TIERS[by["tier"]]))
    if not boss and not own:
        raise PermissionError("you can only update your own tasks")
    allowed = {"status", "notes", "review"} if not boss else {"title", "status", "owner", "due", "topics", "project", "stakeholders", "access", "notes", "review"}
    if not boss and d.get("review", "reviewed") != "reviewed":
        raise PermissionError("you can mark your own task as checked, nothing more")
    for k in d:
        if k not in allowed:
            raise PermissionError(f"you cannot change '{k}'")
    if "access" in d and not pp.can(by, "manage_people"):
        raise PermissionError("only the C-suite changes access levels")
    if "owner" in d and d["owner"] != "unassigned":
        if not pp.get(d["owner"]):
            raise ValueError("unknown person")
        if not pp.can(by, "create_task_any") and _tier(d["owner"]) >= core.TIERS[by["tier"]] and d["owner"] != by["id"]:
            raise PermissionError("you cannot assign a task to that person")
    if "status" in d and d["status"] not in STATUSES:
        raise ValueError("unknown status")
    if "topics" in d:
        tags.check_topics(d["topics"])
    if "project" in d:
        tags.check_project(d["project"])
    old_status, old_owner = fm["status"], fm["owner"]
    notes = d.pop("notes", None)
    fm.update(d)
    if "owner" in d and fm["owner"] != "unassigned" and fm["status"] == "unassigned":
        fm["status"] = "open"
    if fm["status"] != old_status or fm["owner"] != old_owner:
        fm["status_confidence"] = "stated"
        fm["history"].append({"date": core.now_iso()[:10], "by": by["id"], "from": old_status, "to": fm["status"],
                              "note": (f"reassigned to {fm['owner']}; " if fm["owner"] != old_owner else "") + "changed by " + by["name"]})
    if notes:
        body = (body + "\n\n" if body else "") + f"{core.now_iso()[:10]} {by['name']}: {notes}"
    with core.LOCK:
        dump_md(f, fm, body)
    indexes.rebuild("tasks")
    return fm | {"quote": body}


def delete(by, tid):
    if not pp.can(by, "delete"):
        raise PermissionError("only the C-suite can delete tasks")
    f = _dir() / f"{tid}.md"
    if not f.exists():
        raise KeyError(tid)
    with core.LOCK:
        f.unlink()
        indexes.rebuild("tasks")
