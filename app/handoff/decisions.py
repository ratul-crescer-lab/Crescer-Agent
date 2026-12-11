"""Decision registers, in the Work Engine's format, plus tags, task link, who decided and reasons.
A draft is not a decision: it waits in decisions/drafts/ until the person who decided confirms it.
Confirmed entries are never edited. A later choice replaces them, and only the status line of the old one changes.
Rules: workflows/record-decision/CONTEXT.md"""
import re
from datetime import date
from pathlib import Path

from . import core, people as pp, tags
from .store import dump_md, load_md, next_id, write_atomic

ENTRY = re.compile(r"^### (D-\d+) — (.*)$", re.M)
FIELDS = ("context", "decision", "reasons", "rejected", "evidence", "revisit_if")
LABELS = {"context": "Context", "decision": "Decision", "reasons": "Reasons", "rejected": "Rejected alternatives",
          "evidence": "Evidence", "revisit_if": "Revisit if"}
NOT_RECORDED = "not recorded"
RESTRICTED = "restricted"


def _dir() -> Path:
    return core.vault() / "decisions"


def _drafts() -> Path:
    d = _dir() / "drafts"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _register_name(project, access) -> str:
    if core.level_of(access) > core.LEVELS["staff"]:
        return RESTRICTED
    return project or "company"


def _body(d: dict) -> str:
    """The sections of an entry. Empty fields say 'not recorded' so a reader never thinks a reason was lost."""
    out = []
    for k in FIELDS:
        v = d.get(k)
        if isinstance(v, list):
            v = "\n".join(f"({i}) {x}" for i, x in enumerate(v, 1)) if v else ""
        out.append(f"**{LABELS[k]}.** {(v or '').strip() or NOT_RECORDED}")
    return "\n".join(out)


def _entry(did, d, status="active") -> str:
    tagline = ", ".join(d.get("tags", [])) or "none"
    lines = [f"### {did} — {d['title']}",
             f"**Date:** {d['date']} · **Status:** {status}",
             f"**Task:** {d.get('task') or 'none'} · **Decided by:** {d.get('decided_by') or 'unknown'} · **Source:** {d.get('source') or 'unknown'}",
             f"**Project:** {d.get('project') or 'company'} · **Tags:** {tagline} · **Who can see it:** {d.get('access', 'staff')}"]
    if d.get("replaces"):
        lines.append(f"**Replaces:** {d['replaces']}")
    return "\n".join(lines) + "\n\n" + _body(d) + "\n"


def _header(name) -> str:
    today = date.today().isoformat()
    title = "Restricted" if name == RESTRICTED else name.capitalize()
    return (f"---\ntitle: {title} Decision Register\ntype: decisions\nproject: {name}\nstatus: active\ncreated: {today}\nupdated: {today}\n---\n\n"
            f"# {title} Decisions\n\n> Newest first. Never delete an entry; replace it.\n> Format and rules: `workflows/record-decision/CONTEXT.md`.\n\n")


def _registers():
    return [f for f in sorted(_dir().glob("*.md")) if f.name not in ("README.md", "INDEX.md")]


def _parse_register(f: Path):
    text = f.read_text(encoding="utf-8")
    parts = ENTRY.split(text)
    out = []
    for i in range(1, len(parts), 3):
        did, title, rest = parts[i], parts[i + 1].strip(), parts[i + 2]
        e = {"id": did, "title": title, "register": f.stem}
        for key, pat in (("date", r"\*\*Date:\*\* (\S+)"), ("status", r"\*\*Status:\*\* ([^\n]+)"), ("task", r"\*\*Task:\*\* (.*?) ·"),
                         ("decided_by", r"\*\*Decided by:\*\* (.*?) ·"), ("source", r"\*\*Source:\*\* ([^\n]+)"),
                         ("project", r"\*\*Project:\*\* (.*?) ·"), ("tags", r"\*\*Tags:\*\* (.*?) ·"), ("access", r"\*\*Who can see it:\*\* ([^\n]+)"),
                         ("replaces", r"\*\*Replaces:\*\* ([^\n]+)")):
            m = re.search(pat, rest)
            e[key] = m.group(1).strip() if m else ""
        e["tags"] = [] if e["tags"] in ("", "none") else [t.strip() for t in e["tags"].split(",")]
        for k in FIELDS:
            m = re.search(rf"\*\*{re.escape(LABELS[k])}\.\*\* (.*?)(?=\n\*\*[A-Z][^*]*\.\*\* |\Z)", rest, re.S)
            e[k] = m.group(1).strip() if m else ""
        out.append(e)
    return out


def all_decisions():
    out = []
    for f in _registers():
        out += _parse_register(f)
    return sorted(out, key=lambda e: int(e["id"][2:]), reverse=True)


def _next_number() -> int:
    n = 0
    for f in _registers():
        for m in ENTRY.finditer(f.read_text(encoding="utf-8")):
            n = max(n, int(m.group(1)[2:]))
    return n + 1


def _ok(p, access) -> bool:
    return core.level_of(access or "staff") <= pp.clearance(p)


def list_for(p):
    return [d for d in all_decisions() if _ok(p, d.get("access"))]


def drafts_for(p):
    out = []
    for f in sorted(_drafts().glob("dr-*.md")):
        fm, body = load_md(f)
        if fm.get("status") == "draft" and _ok(p, fm.get("access")):
            out.append(fm | {"body": body})
    return out


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def draft(by, d: dict) -> dict:
    """Write a draft. Same title from the same source is not drafted twice."""
    title = (d.get("title") or "").strip()
    if not title:
        raise ValueError("a decision needs a title")
    access = d.get("access", "staff")
    if access not in core.LEVELS or core.level_of(access) > pp.clearance(by):
        raise PermissionError("you cannot create material above your own level")
    project = tags.check_project(d.get("project", ""))
    tg = tags.check_topics(d.get("tags", []))
    src = d.get("source") or ""
    for f in _drafts().glob("dr-*.md"):
        fm, _ = load_md(f)
        if fm.get("source") == src and _norm(fm.get("title", "")) == _norm(title) and fm.get("status") == "draft":
            return fm
    for e in all_decisions():
        if e["source"] == src and _norm(e["title"]) == _norm(title):
            return e
    with core.LOCK:
        did = next_id("dr", _drafts())
        fm = {"id": did, "title": title, "status": "draft", "date": d.get("date") or date.today().isoformat(), "decided_by": d.get("decided_by", ""),
              "task": d.get("task", ""), "source": src, "project": project, "tags": tg, "access": access, "drafted_by": by["id"]}
        dump_md(_drafts() / f"{did}.md", fm, _body({k: d.get(k) for k in FIELDS}))
    rebuild_index()
    return fm


def _read_draft(did):
    f = _drafts() / f"{did}.md"
    if not f.exists():
        raise KeyError(did)
    fm, body = load_md(f)
    if fm.get("status") != "draft":
        raise ValueError("that draft was already handled")
    sections = {}
    for k in FIELDS:
        m = re.search(rf"\*\*{re.escape(LABELS[k])}\.\*\* (.*?)(?=\n\*\*[A-Z][^*]*\.\*\* |\Z)", body, re.S)
        v = m.group(1).strip() if m else ""
        sections[k] = "" if v == NOT_RECORDED else v
    return f, fm, sections


def may_confirm(by, fm) -> bool:
    decider = fm.get("decided_by") or ""
    return by["tier"] == "c-suite" or (bool(decider) and decider in (by["id"], by["name"]))


def _append(register: str, entry: str) -> None:
    f = _dir() / f"{register}.md"
    text = f.read_text(encoding="utf-8") if f.exists() else _header(register)
    m = ENTRY.search(text)
    text = text[:m.start()] + entry + "\n" + text[m.start():] if m else text.rstrip("\n") + "\n\n" + entry
    text = re.sub(r"^updated: .*$", f"updated: {date.today().isoformat()}", text, count=1, flags=re.M)
    write_atomic(f, text)


def confirm(by, draft_id, edits=None) -> dict:
    """Turn a draft into a decision. Only the named decider, or the C-suite, may do it."""
    f, fm, sections = _read_draft(draft_id)
    if not _ok(by, fm.get("access")):
        raise KeyError(draft_id)
    if not may_confirm(by, fm):
        raise PermissionError("only the person who decided, or the C-suite, can confirm this decision")
    edits = edits or {}
    d = {**fm, **sections}
    for k in ("title", "task", "decided_by") + FIELDS:
        if edits.get(k) not in (None, ""):
            d[k] = edits[k]
    if edits.get("project") is not None:
        d["project"] = tags.check_project(edits["project"])
    if edits.get("tags") is not None:
        d["tags"] = tags.check_topics(edits["tags"])
    if edits.get("access"):
        if edits["access"] not in core.LEVELS or core.level_of(edits["access"]) > pp.clearance(by):
            raise PermissionError("you cannot set a level above your own")
        d["access"] = edits["access"]
    if d.get("decided_by") in ("", "team", None) and edits.get("decided_by") in (None, ""):
        d["decided_by"] = by["name"] + " (confirmed)"
    if not d.get("tags"):
        raise ValueError("choose at least one approved topic before confirming, so this decision can be found later")
    with core.LOCK:
        did = f"D-{_next_number():03d}"
        _append(_register_name(d.get("project"), d.get("access", "staff")), _entry(did, d))
        fm.update(status="confirmed", confirmed_as=did, confirmed_by=by["id"], confirmed=date.today().isoformat())
        dump_md(f, fm, "Moved to the register as " + did + ".")
    core.audit(by["id"], "decision.confirm", f"{draft_id} -> {did}")
    rebuild_index()
    return {"id": did, "title": d["title"]}


def replace(by, old_id, new: dict) -> dict:
    """Write a new decision that replaces an active one. The old entry keeps its text; only its status line changes."""
    old = next((e for e in all_decisions() if e["id"] == old_id), None)
    if not old or not _ok(by, old.get("access")):
        raise KeyError(old_id)
    if not (by["tier"] == "c-suite" or old["decided_by"] in (by["id"], by["name"])):
        raise PermissionError("only the original decider, or the C-suite, can replace a decision")
    if not old["status"].startswith("active"):
        raise ValueError("only an active decision can be replaced")
    if not (new.get("title") or "").strip() or not (new.get("reasons") or "").strip():
        raise ValueError("a replacement needs a title and the reason for the change")
    d = {"title": new["title"].strip(), "date": date.today().isoformat(), "decided_by": new.get("decided_by") or by["name"],
         "task": new.get("task", ""), "source": new.get("source", "chat"), "project": tags.check_project(new.get("project", old["project"] if old["project"] != "company" else "")),
         "tags": tags.check_topics(new.get("tags", old["tags"])), "access": new.get("access", old["access"] or "staff"), "replaces": old_id,
         **{k: new.get(k, "") for k in FIELDS}}
    if core.level_of(d["access"]) > pp.clearance(by):
        raise PermissionError("you cannot set a level above your own")
    with core.LOCK:
        did = f"D-{_next_number():03d}"
        _append(_register_name(d["project"], d["access"]), _entry(did, d))
        rf = _dir() / f"{old['register']}.md"
        text = rf.read_text(encoding="utf-8")
        block = re.search(rf"^### {old_id} — .*?(?=^### D-|\Z)", text, re.S | re.M).group(0)
        text = text.replace(block, block.replace("**Status:** active", f"**Status:** superseded by {did}", 1), 1)
        write_atomic(rf, text)
    core.audit(by["id"], "decision.replace", f"{old_id} -> {did}")
    rebuild_index()
    return {"id": did, "replaces": old_id}


def active_on(topics, p=None) -> list:
    """Active decisions sharing a topic. Shown beside a task or answer; this does not judge whether they conflict."""
    want = set(topics)
    return [e for e in all_decisions() if e["status"].startswith("active") and want & set(e["tags"]) and (p is None or _ok(p, e.get("access")))]


def rebuild_index() -> None:
    rows = [e for e in all_decisions() if core.level_of(e.get("access") or "staff") <= core.LEVELS["staff"]]
    lines = ["# Decisions index", "",
             "Generated. Do not edit by hand. Restricted decisions are not listed here; they are in `restricted.md`.", "",
             "| id | status | date | project | tags | task | decided by | title |", "|---|---|---|---|---|---|---|---|"]
    for e in rows:
        c = lambda s: str(s).replace("|", "/")
        lines.append(f"| {e['id']} | {c(e['status'])} | {e['date']} | {e['project']} | {', '.join(e['tags'])} | {c(e['task'])} | {c(e['decided_by'])} | {c(e['title'])} |")
    pend = []
    for f in sorted(_drafts().glob("dr-*.md")):
        fm, _ = load_md(f)
        if fm.get("status") == "draft" and core.level_of(fm.get("access", "staff")) <= core.LEVELS["staff"]:
            pend.append(f"| {fm['id']} | {fm['date']} | {fm.get('project', '')} | {fm.get('source', '')} | {str(fm['title']).replace('|', '/')} |")
    lines += ["", "## Waiting for confirmation", "", "| draft | date | project | source | title |", "|---|---|---|---|---|"] + pend
    write_atomic(_dir() / "INDEX.md", "\n".join(lines) + "\n")
