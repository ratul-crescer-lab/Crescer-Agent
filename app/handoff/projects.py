"""Which project something belongs to, new project suggestions, and re-tagging. Rules: workflows/tagging/CONTEXT.md."""
import re
from collections import Counter
from datetime import date

from . import catalog, core, indexes, people as pp, rules, tags
from .store import dump_md, load_md, recording, write_atomic

TAGGING = "workflows/tagging/CONTEXT.md"
MEETINGS = "knowledge/meetings.md"
VIEW = "knowledge/projects.md"
GENERIC = {"sync", "standup", "stand", "up", "meeting", "weekly", "daily", "monthly", "pre", "post", "call", "review", "catch",
           "crescer", "team", "follow", "followup", "quick", "check", "in", "the", "and", "with", "of", "for", "session", "discussion"}


def not_projects() -> set:
    return {x.strip().lower() for x in rules.setting(TAGGING, "not_projects").split(",") if x.strip()}


def meeting_rules() -> list:
    return rules.table(MEETINGS, "Rules")


def _date_ok(value) -> bool:
    try:
        return not value or bool(date.fromisoformat(value))
    except ValueError:
        return False


def rule_for(name, day):
    """The meetings.md row for this meeting on this date, or None. A row still waiting for a date ('?') is ignored."""
    for r in meeting_rules():
        first, last = r.get("from", ""), r.get("until", "")
        if r.get("meeting", "").casefold() != str(name).casefold() or not (_date_ok(first) and _date_ok(last)):
            continue
        if (first or last) and not day:
            continue
        if (not first or str(day) >= first) and (not last or str(day) <= last):
            return r
    return None


def decide(name, day, text, fallback="") -> str:
    """The project of a meeting: its rule, else the folder's setting, else keywords. '' when nothing is clear."""
    r = rule_for(name, day)
    value = (r or {}).get("project", "").lower() or fallback or tags.suggest_project(text)
    return value if value in tags.approved_projects() and value not in not_projects() else ""


def rehearsal(m) -> bool:
    return (rule_for(catalog.meeting_name(m), m.get("date")) or {}).get("rehearsal", "").lower() == "yes"


# ---- the Projects section: approved, suggested, hidden ----
def _rows() -> list:
    return rules.table(VIEW, "List")


def _need(by, tier, what):
    if pp.clearance(by) < core.TIERS[tier]:
        raise PermissionError(what)


def title(slug) -> str:
    return slug.replace("-", " ").title()


def hidden() -> set:
    return {r["project"] for r in _rows() if r.get("status") == "hidden"}


def view(by) -> dict:
    _need(by, "member", "only team members can see this")
    off = hidden()
    return {"projects": [{"slug": p, "name": title(p), "hidden": p in off} for p in sorted(tags.approved_projects())],
            "suggested": [{"name": r["project"], "seen": r.get("seen in", "")} for r in _rows() if r.get("status") == "suggested"],
            "can_hide": pp.clearance(by) >= core.TIERS["c-suite"], "can_set_meetings": pp.clearance(by) >= core.TIERS["lead"]}


def _approve_row(by, slug, keywords):
    """Add a row to the Projects table in tags.md."""
    lines = tags._file().read_text(encoding="utf-8").replace("\r\n", "\n").split("\n")
    section, last = "", None
    for i, line in enumerate(lines):
        if line.startswith("## "):
            section = line[3:].strip().lower()
        if section.startswith("project") and line.startswith("|"):
            last = i
    if last is None:
        raise ValueError("tags.md has no Projects table")
    lines.insert(last + 1, f"| `{slug}` | {', '.join(keywords)} |")
    write_atomic(tags._file(), "\n".join(lines))
    core.audit(by["id"], "tag.approve", slug)


def add(by, d) -> dict:
    """A person names a project: it is approved at once."""
    _need(by, "member", "only team members can add a project")
    name = " ".join(str(d.get("name") or "").split())[:40]
    if not re.search(r"[A-Za-z0-9]", name):
        raise ValueError("give the project a name")
    slug = core.slug(name)
    words = [w for w in (re.sub(r"[^a-z0-9 -]", "", k.strip().lower()) for k in str(d.get("keywords") or "").split(",")) if w]
    with core.LOCK:
        if slug in tags.approved_projects():
            raise ValueError(f"{name} is already a project")
        _approve_row(by, slug, list(dict.fromkeys([slug.replace("-", " "), *words])))
        rules.write_table(VIEW, "List", [r for r in _rows() if core.slug(r["project"]) != slug])
    indexes.rebuild_all()
    return {"slug": slug}


def answer(by, name, approve: bool) -> dict:
    _need(by, "member", "only team members can answer this")
    with core.LOCK:
        rows = _rows()
        row = next((r for r in rows if r["project"] == name and r.get("status") == "suggested"), None)
        if not row:
            raise KeyError(name)
        if approve:
            return add(by, {"name": name})
        row["status"] = "rejected"
        rules.write_table(VIEW, "List", rows)
    core.audit(by["id"], "project.reject", core.slug(name))
    return {"ok": True}


def hide(by, slug, on: bool) -> dict:
    _need(by, "c-suite", "only the C-suite can hide a project")
    if slug not in tags.approved_projects():
        raise KeyError(slug)
    with core.LOCK:
        rows = [r for r in _rows() if not (r["project"] == slug and r.get("status") == "hidden")]
        if on:
            rows.append({"project": slug, "status": "hidden", "seen in": "", "date": core.now_iso()[:10]})
        rules.write_table(VIEW, "List", rows)
    return {"hidden": on}


def detect() -> list:
    """Recurring meetings that fit no rule and no project: suggest a project named after them."""
    need = rules.number(TAGGING, "suggest_from_meetings_held", 2)
    # GUARD: only meetings every team member may see can name a suggestion.
    held = Counter(catalog.meeting_name(m) for m in catalog.meetings({"tier": "member", "id": "_projects"}))
    ruled = {r.get("meeting", "").casefold() for r in meeting_rules()}
    with core.LOCK:
        rows = _rows()
        known = {core.slug(r["project"]) for r in rows} | set(tags.approved_projects()) | not_projects()
        found = []
        for meeting, n in held.items():
            if n < need or meeting.casefold() in ruled or tags.suggest_project(meeting):
                continue
            name = " ".join(w for w in re.findall(r"[A-Za-z0-9]+", meeting) if w.lower() not in GENERIC and not w.isdigit())[:40]
            if not name or core.slug(name) in known:
                continue
            known.add(core.slug(name))
            rows.append({"project": name, "status": "suggested", "seen in": meeting, "date": core.now_iso()[:10]})
            found.append(name)
        if found:
            rules.write_table(VIEW, "List", rows)
    return found


# ---- meeting settings, and applying them to what is already filed ----
def settings(by) -> dict:
    _need(by, "lead", "only a lead or the C-suite can set up meetings")
    held = Counter(catalog.meeting_name(m) for m in catalog.meetings(by))
    return {"rules": meeting_rules(), "meetings": [n for n, c in held.most_common() if c > 1], "projects": sorted(tags.approved_projects())}


def save_settings(by, d) -> dict:
    _need(by, "lead", "only a lead or the C-suite can set up meetings")
    out = []
    for r in list(d.get("rules") or [])[:100]:
        row = {k: " ".join(str(r.get(k) or "").split())[:80] for k in ("meeting", "project", "from", "until", "rehearsal")}
        if not row["meeting"]:
            continue
        if row["project"] not in ("", "none") and row["project"] not in tags.approved_projects():
            raise ValueError("unknown project " + row["project"])
        for k in ("from", "until"):
            if row[k] != "?" and not _date_ok(row[k]):
                raise ValueError("dates are written YYYY-MM-DD")
        row["rehearsal"] = "yes" if row["rehearsal"].lower() == "yes" else "no"
        out.append(row)
    rules.write_table(MEETINGS, "Rules", out)
    core.audit(by["id"], "meetings.rules", f"{len(out)} rows")
    return {"saved": len(out)}


def _changes(chosen=None) -> list:
    """[(path, front, body, new project)] for every item the current rules would move.
    `chosen` is {meeting id: project} picked by a person; it wins over the rules, and the meeting's tasks follow it."""
    chosen = chosen or {}
    bad, root, out, moved = not_projects(), core.vault(), [], {}
    good = set(tags.approved_projects()) - bad
    for f in sorted((root / "meetings").glob("mtg-*.md")):
        front, body = load_md(f)
        old = front.get("project") or ""
        value = (rule_for(catalog.meeting_name(front), front.get("date")) or {}).get("project", "").lower()
        new = ("" if value == "none" else value) if value else ("" if old in bad else old)
        if new and new not in good:
            new = old
        if front.get("id") in chosen:                        # a person's choice beats the rules
            new, value = chosen[front["id"]], "chosen"
        if new != old:
            out.append((f, front, body, new))
        if value:
            moved[front.get("id")] = new
    for folder, pattern in (("tasks", "task-*.md"), ("knowledge/cards", "*.md"), ("notes", "note-*.md")):
        for f in sorted((root / folder).glob(pattern)):
            front, body = load_md(f)
            if not front.get("id"):
                continue
            old = front.get("project") or ""
            mid = (front.get("source") or {}).get("meeting") if folder == "tasks" else None
            new = moved.get(mid, "" if old in bad else old)
            if new != old:
                out.append((f, front, body, new))
    return out


def _guess(front, body, good) -> str:
    """What the words in a meeting point to, shown only as a hint. Never applied by itself."""
    g = tags.suggest_project(f"{front.get('title', '')}. {body[:4000]}")
    return g if g in good else ""


def _about(body) -> str:
    """The first plain sentence of a meeting summary, so a person can tell which meeting it is."""
    for line in str(body).splitlines():
        line = re.sub(r"[#*_>`\[\]]", "", line).strip()
        if len(line) > 3:
            return line[:170] + ("..." if len(line) > 170 else "")
    return ""


def preview(by) -> dict:
    """Everything that would change, grouped by meeting, each item listed so a person can leave it as it is."""
    _need(by, "c-suite", "only the C-suite can re-tag filed items")
    changes, good = _changes(), set(tags.approved_projects()) - not_projects()
    kinds = {"meetings": "meeting", "tasks": "task", "cards": "card", "notes": "note"}
    row = lambda p, fm, new: {"id": fm["id"], "kind": kinds.get(p.parent.name, p.parent.name), "title": str(fm.get("title") or fm["id"])[:140],
                              "from": fm.get("project") or "none", "to": new or "none"}
    moves = Counter((p.parent.name, fm.get("project") or "none", new or "none") for p, fm, _, new in changes)
    waiting = sorted({r["meeting"] for r in meeting_rules() if "?" in (r.get("from"), r.get("until"))})
    tasks_of = {}
    for p, fm, _, new in changes:
        if p.parent.name == "tasks":
            tasks_of.setdefault((fm.get("source") or {}).get("meeting"), []).append(row(p, fm, new))
    groups, shown = [], set()
    for p, fm, body, new in changes:
        if p.parent.name != "meetings":
            continue
        mine = tasks_of.get(fm["id"], [])
        rule = rule_for(catalog.meeting_name(fm), fm.get("date")) or {}
        old = fm.get("project") or "none"
        reason = f"Meeting rule: {catalog.meeting_name(fm)} belongs to {rule['project']}." if rule.get("project") else f"“{old}” is not a project, so it is taken off."
        who = [str(a).split("@")[0].title() for a in (fm.get("attendees") or [])]
        groups.append({"id": fm["id"], "name": catalog.meeting_name(fm), "title": str(fm.get("title") or ""), "date": fm.get("date", ""), "from": old, "to": new or "none",
                       "who": who[:5], "who_more": max(0, len(who) - 5), "about": _about(body), "reason": reason, "guess": _guess(fm, body, good),
                       "items": [row(p, fm, new)] + mine[:60], "hidden": max(0, len(mine) - 60)})
        shown.update(x["id"] for x in groups[-1]["items"])
    other = [row(p, fm, new) for p, fm, _, new in changes if fm["id"] not in shown and (p.parent.name != "tasks" or (fm.get("source") or {}).get("meeting") not in {g["id"] for g in groups})]
    return {"moves": [{"what": w, "from": a, "to": b, "count": n} for (w, a, b), n in sorted(moves.items())], "waiting_for_date": waiting,
            "meetings": groups[:150], "more_meetings": max(0, len(groups) - 150), "other": other[:300], "unlisted": max(0, len(other) - 300), "projects": sorted(good)}


def apply(by, d=None) -> dict:
    _need(by, "c-suite", "only the C-suite can re-tag filed items")
    good, chosen = set(tags.approved_projects()) - not_projects(), {}
    for mid, value in ((d or {}).get("choices") or {}).items():
        value = str(value).lower()
        if value not in good and value not in ("none", ""):
            raise ValueError("unknown project " + value)
        chosen[str(mid)] = "" if value == "none" else value
    leave = {str(x) for x in (d or {}).get("leave") or []}                   # items a person chose to leave as they are
    with core.LOCK, recording() as changed:
        todo = [c for c in _changes(chosen) if c[1].get("id") not in leave]
        for path, front, body, new in todo:
            dump_md(path, front | {"project": new}, body)
        for name in () if leave else not_projects():          # GUARD: while anything is left under it, the name stays
            text = tags._file().read_text(encoding="utf-8")
            kept = re.sub(rf"^\| `{re.escape(name)}` \|[^\n]*\n", "", text, flags=re.M)
            if kept != text:
                write_atomic(tags._file(), kept)
        from . import actions
        undo = actions.keep_undo(by, f"Re-tagged {len(todo)} items", changed)
    indexes.rebuild_all()
    core.audit(by["id"], "projects.retag", f"{len(todo)} items")
    return {"changed": len(todo), "left": len(leave), "undo": undo}
