"""Ingest one meeting note: write the meeting, create or update tasks, draft decisions. Idempotent per note.
Stages are described in workflows/meeting-to-board/. Tags come from knowledge/tags.md; names from people/."""
import re
from datetime import date
from pathlib import Path

from . import catalog, core, decisions, indexes, names, people as pp, projects, tags
from .extract import parse_note
from .store import dump_md, load_md, next_id

STOP = set("a an the to of for and or in on at by with from is are was be it this that we will should send check share finished completed done set up".split())
STATUS_RANK = {"unassigned": 0, "open": 1, "in-progress": 2, "blocked": 2, "done": 3, "dropped": 3}
SYSTEM = {"id": "ingest", "name": "ingest", "tier": "c-suite"}


def load_people():
    """{id: {id, name, aliases, email, role}}. Inactive people stay resolvable so old notes keep their owners."""
    return {p["id"]: {"id": p["id"], "name": p["name"], "aliases": [a.lower() for a in p.get("aliases", [])], "email": (p.get("email") or "").lower(),
                      "role": p["tier"], "team": p.get("title", "")} for p in pp.load()}


def resolve(name, people, email=None):
    """Match a name from a note to the roster. Several possible people, or none, gives None: never a guess."""
    if email:
        hit = [p["id"] for p in people.values() if p.get("email") and p["email"] == email.lower()]
        if len(hit) == 1:
            return hit[0]
    n = name.strip().lower()
    toks = n.split()
    hits = set()
    for p in people.values():
        pt = p["name"].lower().split()
        if n in (p["id"], p["name"].lower()) or n in p["aliases"] or (toks and pt and (pt[:len(toks)] == toks or toks[:len(pt)] == pt)):
            hits.add(p["id"])
    return next(iter(hits)) if len(hits) == 1 else None


def tokens(text):
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 1}


def similar(a, b):
    ta, tb = tokens(a), tokens(b)
    return len(ta & tb) / len(ta | tb) if ta and tb else 0.0


def _existing_meeting(meetings_dir: Path, link: str):
    for f in meetings_dir.glob("mtg-*.md"):
        fm, _ = load_md(f)
        if fm.get("notes_link") == link:
            return fm["id"]
    return None


def process_note(note_path: Path, vault: Path, people, cfg, note=None, floor="staff", meta=None) -> dict:
    text = Path(note_path).read_text(encoding="utf-8")
    note = note or parse_note(text, Path(note_path).stem)
    table, heard = names.confirmed(), []                  # misheard names are corrected in what is filed; the note stays as written

    def right(value):
        fixed, used = names.fix(value, table)
        heard.extend(used)
        return fixed
    note = note | {"summary": right(note["summary"]),
                   "items": [i | {"title": right(i.get("title", "")), "text": right(i["text"])} for i in note["items"]],
                   "decisions": [d | {"title": right(d["title"]), "text": right(d["text"])} for d in note.get("decisions", [])]}
    meetings_dir, tasks_dir = vault / "meetings", vault / "tasks"
    link = f"inbox/{Path(note_path).name}"
    mid = _existing_meeting(meetings_dir, link) or next_id("mtg", meetings_dir)
    blob = " ".join([note["title"], note["summary"]] + [i["text"] for i in note["items"]] + [d["text"] for d in note.get("decisions", [])])
    restricted = [k for k in cfg["restricted_keywords"] if k in blob.lower()]
    m_access = "exec-only" if restricted else floor
    emails = note.get("attendee_emails", {})
    attendees = [resolve(a, people, emails.get(a)) or a for a in note["attendees"]]
    unresolved = {a for a in note["attendees"] if not resolve(a, people, emails.get(a))}
    before = load_md(meetings_dir / f"{mid}.md")[0] if (meetings_dir / f"{mid}.md").exists() else {}
    series = (meta or {}).get("series") or before.get("series", "")          # a meeting folder names the meeting and may set its project
    words = note["title"] + " " + note["summary"]
    project = projects.decide(series or catalog.meeting_name({"title": note["title"]}), note["date"],
                              words if tags.suggest_project(words) else blob, (meta or {}).get("project") or "")
    m_topics = tags.suggest_topics(blob)
    outside = [o["name"] for o in note.get("outside_parties", [])]

    existing = []
    for p in tasks_dir.glob("task-*.md"):
        f, body = load_md(p)
        existing.append((p, f, body))

    created, updated, review = [], [], []
    for it in note["items"]:
        owners = [resolve(o, people) for o in it["owners"]]
        for o, r in zip(it["owners"], owners):
            if r is None:
                unresolved.add(o)
        owner = next((o for o in owners if o), None)
        title = it.get("title") or it["text"]
        desc = it["text"] if it.get("title") else ""
        full = f"{title} {desc}".strip()
        stake = sorted({r for r in owners[1:] if r} | {pid for pid, p in people.items() if p["name"].lower() in full.lower() and pid != owner})
        match, best = None, 0.0
        for p, f, body in existing:
            if f["status"] in ("dropped",):
                continue
            if owner and f["owner"] not in (owner, "unassigned"):
                continue
            s = similar(full, f["title"] + " " + f.get("description", ""))
            if s >= 0.5 and s > best:
                match, best = (p, f, body), s
        entry = {"date": note["date"], "meeting": mid, "quote": it["quote"]}
        if match:
            p, f, body = match
            if any(h.get("meeting") == mid and h.get("quote") == it["quote"] for h in f["history"]):
                updated.append(f["id"])           # this note already updated it; running again changes nothing
                continue
            old = f["status"]
            new = it["hint"] or old
            if STATUS_RANK.get(new, 0) < STATUS_RANK.get(old, 0) and new != "blocked":
                new = old
            if f["owner"] == "unassigned" and owner:
                f["owner"] = owner
            f["history"].append({**entry, "from": old, "to": new, "note": "status stated" if it["hint"] else "mentioned again"})
            if new != old:
                f["status"] = new
                f["status_confidence"] = "stated" if it["section"] == "status" or it["hint"] else "inferred"
            f["due"] = it["due"] or f.get("due")
            if it.get("due_text"):
                f["due_text"] = it["due_text"]
            f["topics"] = sorted(set(f["topics"]) | set(tags.suggest_topics(full)))[:3]
            if core.level_of(m_access) > core.level_of(f.get("access", "staff")):
                f["access"] = m_access
            dump_md(p, f, body)
            updated.append(f["id"])
        else:
            tid = next_id("task", tasks_dir)
            status = it["hint"] or ("open" if owner else "unassigned")
            if not owner and status == "open":
                status = "unassigned"
            t_topics = tags.suggest_topics(full)       # only what this task's own words match. Not inherited from the meeting.
            reason = []
            if not owner:
                reason.append("owner not on the team list" if it["owners"] else "no owner stated")
            front = {"id": tid, "title": re.sub(r"\s*\b(?:by|due)\s+\d{4}-\d{2}-\d{2}", "", title), "description": desc, "status": status,
                     "status_confidence": "stated" if it["hint"] else "inferred", "owner": owner or "unassigned", "stakeholders": stake,
                     "outside_parties": [o for o in outside if o.lower() in full.lower()], "due": it["due"], "due_text": it.get("due_text") or "",
                     "topics": t_topics, "project": project,
                     "related_decisions": [d["id"] for d in decisions.active_on(t_topics)],
                     "source": {"meeting": mid, "quote": it["quote"], "link": link},
                     "history": [{**entry, "from": None, "to": status, "note": "created"}],
                     "review": "needs-review" if reason else "pending", "review_reason": "; ".join(reason), "access": m_access, "created_by": "ingest"}
            dump_md(tasks_dir / f"{tid}.md", front, f"Source quote: {it['quote']}")
            existing.append((tasks_dir / f"{tid}.md", front, ""))
            created.append(tid)
            if reason:
                review.append(tid)

    drafted = []
    for d in note.get("decisions", []):
        dfull = d["title"] + " " + d["text"]
        link_task = next((tid for tid in created + updated
                          if similar(dfull, next(f["title"] + " " + f.get("description", "") for p, f, b in existing if f["id"] == tid)) >= 0.5), "")
        dd = {"title": d["title"], "date": note["date"], "decided_by": "", "task": link_task, "source": f"meeting {mid}",
              "project": project, "tags": tags.suggest_topics(dfull), "access": m_access, "decision": d["text"],
              "reasons": d.get("reasons", ""), "evidence": f"Meeting {mid} ({note['date'] or 'date unknown'}): \"{d['quote']}\""}
        drafted.append(decisions.draft(SYSTEM, dd)["id"])

    if not m_topics:
        tags.add_unfiled(mid, note["title"], "No approved topic matched. Which topic?")
    if not project:
        tags.add_unfiled(mid, note["title"], "No approved project matched. Which project?")
    body = note["summary"]
    for label, key in (("Achieved", "achieved"), ("Still open", "open")):
        if note.get(key):
            body += f"\n\n## {label}\n" + "\n".join(f"- {x['text']}" for x in note[key])
    if outside:
        body += "\n\n## Outside parties named\n" + "\n".join(f"- {o}" for o in outside)
    dump_md(meetings_dir / f"{mid}.md",
            {"id": mid, "title": note["title"], "date": note["date"], "attendees": attendees, "notes_link": link,
             "transcript_link": note.get("transcript_link", ""), "project": project, "topics": m_topics,
             "tasks_extracted": sorted(set(created + updated)), "decisions_drafted": drafted, "ingested": date.today().isoformat(),
             "access": m_access, "access_reason": restricted} | ({"series": series} if series else {}), body)
    indexes.rebuild("meetings")
    indexes.rebuild("tasks")
    names.record(mid, heard)
    return {"meeting": mid, "title": note["title"], "created": created, "updated": updated, "decisions": drafted, "review": review,
            "unresolved_names": sorted(unresolved), "restricted": bool(restricted)}
