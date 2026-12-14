"""Pre-meeting brief: the short version a C-suite member reads before a meeting. Built fresh from the filed items each time it is opened.
No AI: every line is something filed, with its id, so nothing can be invented and restricted material goes to no model."""
from collections import Counter
from datetime import date

from . import catalog, core, decisions, gaps, meeting_folders, people as pp, quicknotes, tags, tasks as tk

SHOW = 8


def _need(by):
    if not pp.can(by, "brief"):
        raise PermissionError("the pre-meeting brief is for the C-suite")


def choices(by) -> list:
    """What a brief can be about: a meeting by name, or a project that has something filed."""
    _need(by)
    used = {x.get("project") for x in catalog.meetings(by) + tk.list_for(by) + quicknotes.list_for(by) + decisions.list_for(by)}
    return ([{"key": "meeting:" + n, "name": n, "kind": "Meeting"} for n in quicknotes.meeting_names(by)]
            + [{"key": "project:" + p, "name": p, "kind": "Project"} for p in tags.approved_projects() if p in used])


def _day(iso) -> str:
    try:
        d = date.fromisoformat(str(iso)[:10])
    except ValueError:
        return "no date"
    return f"{d.day} {d.strftime('%b %Y')}"


def _n(n, word) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def _first_paragraph(body) -> str:
    text = " ".join(str(body or "").split("\n## ")[0].split())
    return text[:400].rsplit(" ", 1)[0] + "..." if len(text) > 400 else text


def _still_open(body) -> list:
    part = str(body or "").partition("## Still open\n")[2].split("\n## ")[0]
    return [x[2:].strip() for x in part.splitlines() if x.startswith("- ")][:SHOW]


def build(by, key) -> dict:
    _need(by)
    if key not in [c["key"] for c in choices(by)]:
        raise KeyError("brief")
    kind, name = key.split(":", 1)
    meetings = catalog.meetings(by)
    if kind == "meeting":
        mts = [m for m in meetings if m.get("series") == name]
        folder = next((f for f in meeting_folders.load().values() if f["name"] == name and core.level_of(f["access"]) <= pp.clearance(by)), None)
        usual = Counter(m.get("project") for m in mts if m.get("project")).most_common(1)
        project = (folder or {}).get("project") or (usual[0][0] if usual else "")
    else:
        mts, project = [m for m in meetings if m.get("project") == name], name
    mts.sort(key=lambda m: (str(m.get("date") or ""), m["id"]), reverse=True)
    ids = {m["id"] for m in mts}
    names = {p["id"]: p["name"] for p in pp.load()}
    today = date.today().isoformat()

    def about(x):
        return bool(project) and x.get("project") == project

    all_tasks = [t for t in tk.list_for(by) if (t.get("source") or {}).get("meeting") in ids or about(t)]
    live = [t for t in all_tasks if t["status"] not in ("done", "dropped")]
    live.sort(key=lambda t: (str(t.get("due") or "9999"), t["id"]))

    def why(t):
        return [w for w, hit in (("overdue", t.get("due") and str(t["due"]) < today), ("blocked", t["status"] == "blocked"),
                                 ("no owner", t["owner"] == "unassigned")) if hit]

    def row(t):
        return {"id": t["id"], "title": t["title"], "why": why(t),
                "note": " · ".join([names.get(t["owner"], "nobody yet"), "due " + _day(t["due"]) if t.get("due") else "no due date"])}

    attention, others = [row(t) for t in live if why(t)], [row(t) for t in live if not why(t)]
    last = mts[0] if mts else None
    since = str(last.get("date") or "") if last else ""
    done = [t for t in all_tasks if since and t["status"] == "done"
            and any(h.get("to") == "done" and str(h.get("date") or "") >= since for h in t.get("history", []))]

    notes = [n for n in quicknotes.list_for(by) if about(n) or n.get("meeting") in ids or (kind == "meeting" and n.get("series") == name)]
    new = [n for n in notes if since and str(n.get("date") or "") >= since]

    def from_these(d):
        return about(d) or any(i in str(d.get("source") or "") for i in ids)

    decided = [d for d in decisions.list_for(by) if d["status"].startswith("active") and from_these(d)]
    drafts = [d for d in decisions.drafts_for(by) if from_these(d)]
    missing = gaps.matching(name)

    counts = Counter(w for r in attention for w in r["why"])
    flagged = ", ".join(f"{counts[w]} {w}" for w in ("overdue", "blocked", "no owner") if counts[w])
    short = [f"Last met {_day(since)}." if last else "No earlier meeting is filed.",
             _n(len(live), "open action item") + (f": {flagged}" if flagged else "") + "."]
    if done:
        short.append(f"{_n(len(done), 'action item')} finished since then.")
    if drafts:
        short.append(f"{_n(len(drafts), 'decision')} waiting to be confirmed.")
    if new:
        short.append(f"{_n(len(new), 'quick note')} added since then.")

    out = {"key": key, "name": name, "kind": "Meeting" if kind == "meeting" else "Project", "made": today, "short": short,
           "attention": attention[:SHOW], "open": others[:SHOW], "more_open": max(0, len(attention) - SHOW) + max(0, len(others) - SHOW),
           "last": {"id": last["id"], "title": last["title"], "date": since, "summary": _first_paragraph(last.get("summary")),
                    "still_open": _still_open(last.get("summary"))} if last else None,
           "decisions": [{"id": d["id"], "title": d["title"], "note": _day(d["date"])} for d in decided[:5]],
           "drafts": [{"id": d["id"], "title": d["title"], "note": "not confirmed"} for d in drafts[:5]],
           "notes": [{"id": n["id"], "title": n["title"], "note": f"{names.get(n.get('author'), n.get('author'))}, {_day(n.get('date'))}"} for n in (new or notes)[:5]],
           "gaps": [{"id": g["id"], "title": g["what"].removeprefix(gaps.PREFIX)} for g in missing[:5]]}
    out["text"] = _text(out)
    core.audit(by["id"], "brief.open", key)
    return out


def _text(b) -> str:
    """The brief as plain text, for copying into a message or a document."""
    def rows(title, items):
        return ["", title] + [f"- {r['title']}" + (f" ({', '.join(r['why'])})" if r.get("why") else "") + (f", {r['note']}" if r.get("note") else "") + f" [{r['id']}]" for r in items] if items else []
    out = [f"Pre-meeting brief: {b['name']} ({_day(b['made'])})", "", " ".join(b["short"])]
    out += rows("Needs attention", b["attention"]) + rows("Other open action items", b["open"])
    if b["last"]:
        out += ["", f"Last meeting: {b['last']['title']}, {_day(b['last']['date'])} [{b['last']['id']}]", b["last"]["summary"]]
        out += [f"- Still open: {x}" for x in b["last"]["still_open"]]
    out += rows("Waiting to be confirmed", b["drafts"]) + rows("Decisions in force", b["decisions"]) + rows("Quick notes", b["notes"]) + rows("Not yet filed (gaps)", b["gaps"])
    return "\n".join(out)
