"""The fixed list of things the agent can do, as code. ACTIONS.md is the same list for people; a test keeps the two equal.
Chat, bots and outside agents all go through run(). There is no other way for an AI to change anything.
  who      the lowest tier that may use it. The storage modules check again, so a mistake here cannot widen access.
  confirm  the person must press Confirm first. The agent only prepares it.
  mcp      also offered to a person's own agent (Claude Code, Codex, Hermes) through the /mcp address.
Anything that changes a file without asking first is recorded, so it can be undone."""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

from . import bots, catalog, core, decisions, directory, indexes, ingest, people as pp, search, sources, tags, tasks as tk
from .extract import WEEKDAYS, is_note
from .pipeline import load_people, resolve
from .store import dump_md, file_hash, load_json, recording, save_json, write_atomic

ACTIONS = {}


@dataclass
class Ctx:
    """Who is asking, and what may be shown. by: the real person. view: the same person, limited to what the AI in use may be shown."""
    by: dict
    view: dict
    channel: str = "chat"
    message: str = ""


@dataclass
class Result:
    text: str                                   # what the AI is told
    say: str = ""                               # one short line for the person
    ids: list = field(default_factory=list)     # items it touched or found


def ctx(by, cap=3, channel="chat", message="") -> Ctx:
    level = min(pp.clearance(by), cap)
    view = by if level == pp.clearance(by) else by | {"tier": next(k for k, v in core.TIERS.items() if v == level)}
    return Ctx(by, view, channel, message)


def action(name, does, args=None, who="labeller", confirm=False, mcp=False, ask=None):
    def wrap(fn):
        ACTIONS[name] = {"name": name, "does": does, "args": args or {}, "who": who, "confirm": confirm, "mcp": mcp, "ask": ask, "fn": fn}
        return fn
    return wrap


def allowed(by, mcp=False) -> list:
    return [a for a in ACTIONS.values() if pp.clearance(by) >= core.TIERS[a["who"]] and (a["mcp"] or not mcp)]


def _clean(a, args) -> dict:
    """Keep only the arguments this action has, as text or a list of text. Anything else the AI sends is dropped."""
    out = {}
    for k in a["args"]:
        v = (args or {}).get(k)
        if v is None or v == "":
            continue
        out[k] = [str(x).strip() for x in v] if isinstance(v, (list, tuple)) else str(v).strip()
    return out


def lookup(by, name) -> dict:
    a = ACTIONS.get(str(name).replace("_", ".") if str(name) not in ACTIONS else name)
    if not a:
        raise ValueError(f"there is no action called {name}. The actions are: {', '.join(x['name'] for x in allowed(by))}")
    if pp.clearance(by) < core.TIERS[a["who"]]:
        raise PermissionError(f"{core.TIER_LABEL[by['tier']]}s cannot do this; it needs {core.TIER_LABEL[a['who']].lower()} or above")
    return a


def prepare(c: Ctx, name, args):
    """For an action that needs a yes: check it can work, and say in one sentence what will happen."""
    a = lookup(c.by, name)
    args = _clean(a, args)
    return a, args, a["ask"](c, args)


def run(c: Ctx, name, args, confirmed=False):
    """Returns (Result, undo id or None). Raises with a readable reason if it cannot be done."""
    a = lookup(c.by, name)
    if a["confirm"] and not confirmed:
        raise PermissionError("this needs the person to confirm it in the app")
    args = _clean(a, args)
    with recording() as changed:
        r = a["fn"](c, **args)
    if a["who"] != "labeller" or changed:
        core.audit(c.by["id"], f"{c.channel}.{a['name']}", r.say[:160])
    if changed and a["name"] != "note.add":                       # note.add is logged by ingest, once per meeting
        kind = a["name"].split(".")[0] if a["name"].split(".")[0] in ("task", "decision", "library") else "setup"
        core.log(kind, f"{a['name']} {' '.join(r.ids[:6])} (from {c.channel})", c.by["id"])
    return r, None if a["confirm"] else _keep_undo(c.by, r.say, changed)


# ---- undo ----
def _keep_undo(by, what, changed):
    root, data, files = core.root(), core.data_dir(), {}
    for p, v in changed.items():
        path = Path(p)
        if root not in path.parents or data in path.parents:
            continue
        rel = path.relative_to(root).as_posix()
        if path.name.startswith("INDEX") or rel.startswith(("knowledge/topics/", "wiki/graph/")) or rel in ("knowledge/unfiled.md", "log.md"):
            continue                                        # generated pages are rebuilt, not restored
        files[rel] = v
    if not files:
        return None
    uid = "undo-" + core.new_key()[:10]
    save_json(core.data_dir() / "undo" / f"{uid}.json", {"by": by["id"], "what": what, "at": core.now_iso(), "files": files})
    return uid


def keep_undo(by, what, changed):
    return _keep_undo(by, what, changed)


def undo(by, uid) -> dict:
    """Put every file back as it was. Refused if anyone has changed one of them since."""
    if not re.fullmatch(r"undo-[\w-]{10}", str(uid)):
        raise KeyError("undo")
    f = core.data_dir() / "undo" / f"{uid}.json"
    u = load_json(f, None)
    if not u or u["by"] != by["id"]:
        raise KeyError("undo")
    root = core.root()
    with core.LOCK:
        for rel, v in u["files"].items():
            p = root / rel
            if not p.exists() or file_hash(p) != v["after"]:
                raise ValueError(f"{rel} has changed since, so this can no longer be undone. Edit it instead")
        known, gone = load_json(sources._known_file(), {}), set()
        for rel, v in u["files"].items():
            p = root / rel
            if v["before"] is None:
                gone.add(p.stem)
                p.unlink()
            else:
                write_atomic(p, v["before"])
        tags.drop_unfiled(gone)
        save_json(sources._known_file(), {k: i for k, i in known.items() if i not in gone})     # so the same file can be added again
        f.unlink()
    indexes.rebuild_all()
    from . import library
    library.rebuild()                                       # the Map and wiki/graph follow the folder after an Undo too
    core.audit(by["id"], "undo", u["what"][:160])
    return {"ok": True, "what": u["what"]}


# ---- helpers ----
def _person(c, name) -> str:
    n = str(name).strip()
    if n.lower() in ("me", "myself", "i"):
        return c.by["id"]
    if n.lower() in ("", "unassigned", "nobody", "no one", "none"):
        return "unassigned"
    people = load_people()
    pid = n.lower() if n.lower() in people else resolve(n, people)
    if not pid:
        raise ValueError(f"I could not match '{n}' to one person on the team. The team: {', '.join(p['name'] for p in pp.load() if p.get('active', True))}")
    return pid


def when(text) -> str:
    """A due date as YYYY-MM-DD from plain words. Never guesses: an unclear date is refused."""
    t = str(text).strip().lower().replace("by ", "").replace("on ", "").replace("next ", "")
    today = date.today()
    if t in ("", "none", "no date"):
        return ""
    if t in ("today", "tomorrow"):
        return (today + timedelta(days=t == "tomorrow")).isoformat()
    if t in WEEKDAYS:
        return (today + timedelta(days=(WEEKDAYS.index(t) - today.weekday()) % 7 or 7)).isoformat()
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError:
        raise ValueError(f"'{text}' is not a clear date. Give a day such as Friday, or YYYY-MM-DD")


def _name(pid):
    p = pp.get(pid)
    return p["name"] if p else "nobody yet"


def _line(t):
    return f"[{t['id']}] {t['title']} | {t['status']} | {_name(t['owner'])} | due {t.get('due') or t.get('due_text') or 'not stated'}" + (f" | {t['project']}" if t.get("project") else "")


def _tags(v):
    v = v if isinstance(v, list) else re.split(r"[,;]", v or "")
    return [core.slug(x) for x in v if x.strip()]


# ---- looking ----
@action("find", "Search everything: files, folders, documents, meetings, tasks and decisions.", {"query": "what to look for, in a few words"}, mcp=True)
def _find(c, query=""):
    hits = search.find(c.view, query)
    if not hits:
        return Result(f"Nothing found for '{query}'.", f"Searched for “{query}”. Nothing found")
    lines = [f"[{h['id']}] ({h['kind']}) {h['title']}" + (f" | {h['date']}" if h["date"] else "") + (f" | at {h['where']}" if h["where"] else "") + f" | {h['note']}" for h in hits]
    return Result("\n".join(lines), f"Searched for “{query}”. {len(hits)} found", [h["id"] for h in hits])


@action("read", "Open one item, or one file in a connected folder, by its id.", {"id": "for example task-0004, mtg-0002, D-001, doc-0003 or src-1:reports/plan.docx"}, mcp=True)
def _read(c, id=""):
    it = search.item(c.view, id)
    if not it:
        return Result(f"There is no {id}, or this person may not see it.", f"Could not open {id}")
    text = it.get("text") or it.get("body") or ""
    facts = "\n".join(f"{k}: {v}" for k, v in it.get("facts", []) if v)
    extra = f"\nNote: {it['note']}" if it.get("note") else ""
    return Result(f"{it['kind']} {it['id']}: {it['title']}\n{facts}{extra}\nLinked: {', '.join(it.get('links', [])) or 'nothing'}\n\n{text[:9000]}", f"Read {it['title'][:60]}", [it["id"]])


@action("tasks.list", "List tasks.", {"owner": "a person, or me (optional)", "status": "open, overdue, blocked, unassigned, done or all (optional; open if left out)", "project": "optional"}, mcp=True)
def _tasks(c, owner="", status="open", project=""):
    today, ts = date.today().isoformat(), tk.list_for(c.view)
    if owner:
        pid = _person(c, owner)
        ts = [t for t in ts if t["owner"] == pid]
    live = lambda t: t["status"] not in ("done", "dropped")
    s = status.lower()
    keep = {"all": lambda t: True, "overdue": lambda t: live(t) and (t.get("due") or "9") < today}.get(s, live if s == "open" else (lambda t: t["status"] == s))
    ts = sorted((t for t in ts if keep(t) and (not project or t.get("project") == project.lower())), key=lambda t: (t.get("due") or "9999", t["id"]))
    say = f"Looked at {'all' if s == 'all' else s} tasks" + (f" for {_name(pid)}" if owner else "") + f". {len(ts)} found"
    return Result("\n".join(map(_line, ts[:40])) or "No tasks match.", say, [t["id"] for t in ts[:40]])


@action("decisions.list", "List decisions: what was chosen, by whom and why.", {"about": "a topic or project (optional)", "status": "confirmed, waiting or all (optional)"}, mcp=True)
def _decisions(c, about="", status="all"):
    want = set(search.words(about))
    hit = lambda d: not want or want & set(search.words(f"{d['title']} {d.get('project', '')} {' '.join(d.get('tags', []))} {d.get('decision', '')} {d.get('body', '')}"))
    out, ids = [], []
    if status != "waiting":
        for d in filter(hit, decisions.list_for(c.view)):
            ids.append(d["id"]); out.append(f"[{d['id']}] {d['date']} {d['title']} | {d['status']} | by {d['decided_by']} | {d['decision'][:200]} | why: {d['reasons'][:200]}")
    if status != "confirmed":
        for d in filter(hit, decisions.drafts_for(c.view)):
            ids.append(d["id"]); out.append(f"[{d['id']}] {d['date']} {d['title']} | DRAFT, not confirmed yet")
    return Result("\n".join(out[:30]) or "No decisions match.", f"Looked at decisions. {len(out)} found", ids[:30])


@action("folders.list", "List the folders and drives that are connected, with what they hold.", {}, mcp=True)
def _folders(c):
    ss = sources.list_for(c.view)
    return Result("\n".join(f"[{s['id']}] {s['name']} | {s['kind_label']} | {s['host']} {s['path']} | {s['files'] or 0:,} files, {s['size']} | newest {s['latest'] or 'unknown'}" for s in ss) or "No folders are connected yet.",
                  f"Looked at connected folders. {len(ss)} found", [s["id"] for s in ss])


@action("where", "Find where files are kept, by file type (s7k, xtf, las) or folder name. Uses only the file lists of connected folders.", {"what": "a file type or folder name, for example: s7k files"}, mcp=True)
def _where(c, what=""):
    r = directory.answer(c.view, what, asked=True)
    if not r:
        return Result(f"No connected folder holds anything matching '{what}'. Folders nobody connected are not known.", f"Looked in the directory for “{what}”. Nothing found")
    return Result(r["text"], f"Looked in the directory for “{what}”. Found in {r['places']} connected folder{'s' * (r['places'] != 1)}", r["ids"])


# ---- doing: done at once, with Undo ----
@action("task.add", "Create a task.", {"title": "what has to be done", "owner": "a person, or me", "due": "a day such as Friday, or YYYY-MM-DD (optional)", "project": "optional", "notes": "optional"}, who="member", mcp=True)
def _task_add(c, title="", owner="", due="", project="", notes=""):
    pid = _person(c, owner or "me")
    words = title + " " + notes
    proj = core.slug(project) if project else tags.suggest_project(words)          # WHY: sorted the same way with or without an AI
    topics = tags.suggest_topics(words)
    unclear = not proj and not topics
    t = tk.create(c.by, {"title": title, "owner": pid, "due": when(due) or None, "project": proj, "topics": topics, "notes": notes,
                         **({"review": "needs-review", "review_reason": "Which project or topic is this for?"} if unclear else {})})
    filed = ", ".join(filter(None, [f"project {proj}" if proj else "", ("topics " + ", ".join(topics)) if topics else ""]))
    return Result("Created " + _line(t) + (f" Filed under {filed}." if filed else " No project or topic matched, so it is in Needs you to sort."),
                  f"Added a task for {_name(pid)}: {title}" + (f", due {t['due']}" if t["due"] else "") + (f" ({filed})" if filed else " (to sort in Needs you)"), [t["id"]])


@action("task.update", "Change a task: its status, owner, due date, or add a note.", {"id": "task-0000", "status": "open, in-progress, blocked, done or dropped (optional)", "owner": "optional", "due": "optional", "note": "optional"}, who="member", mcp=True)
def _task_update(c, id="", status="", owner="", due="", note=""):
    if not any(t["id"] == id for t in tk.list_for(c.view)):
        raise ValueError(f"there is no task {id}")
    d = {}
    if status: d["status"] = status.lower().replace(" ", "-")
    if owner: d["owner"] = _person(c, owner)
    if due: d["due"] = when(due) or None
    if note: d["notes"] = note
    if not d:
        raise ValueError("say what to change")
    t = tk.update(c.by, id, d)
    bits = [f"status {t['status']}"] * bool(status) + [f"owner {_name(t['owner'])}"] * bool(owner) + [f"due {t['due']}"] * bool(due) + ["note added"] * bool(note)
    return Result("Updated " + _line(t), f"Updated “{t['title']}”: " + ", ".join(bits), [id])


@action("note.add", "Turn the meeting note in the person's last message into a meeting, tasks and decision drafts. Use it when they paste a note; never retype the note.", {"title": "the meeting's name"}, who="lead")
def _note(c, title="Meeting"):
    if len(c.message) < 80 or not is_note(c.message, title):
        raise ValueError("that message does not look like a meeting note. It needs an 'Attendees:' line and a 'Next steps' or 'Action items' heading with bullets under it")
    name = ingest.add_pasted_note(title, c.message)
    r = ingest.run_once(only={name})
    m = next((x for x in r["meetings"] if sources._links(x["meeting"], name)), None)
    if not m:
        raise ValueError("the note could not be read")
    return Result(sources.note_report(m) + ". Tasks: " + ", ".join(m["created"] + m["updated"]) + ". Drafts: " + ", ".join(m["decisions"]), sources.note_report(m), [m["meeting"]] + m["created"] + m["decisions"])


@action("decision.draft", "Write a draft decision. A person confirms it before it counts.", {"title": "the choice, in one line", "decision": "what was chosen", "reasons": "why, only if stated", "project": "optional", "tags": "approved topics, comma separated", "decided_by": "who decided, if stated"}, who="member", mcp=True)
def _draft(c, title="", decision="", reasons="", project="", tags="", decided_by=""):
    from . import tags as tg
    known = [t for t in _tags(tags) if t in tg.approved_topics()] or tg.suggest_topics(f"{title} {decision}")
    d = decisions.draft(c.by, {"title": title, "decision": decision, "reasons": reasons, "project": core.slug(project) if project else "", "tags": known, "decided_by": decided_by, "source": c.channel})
    return Result(f"Draft {d['id']} written. It is not a decision until someone confirms it.", f"Drafted a decision: {title}", [d["id"]])


@action("tag.propose", "Suggest a new topic or project tag. A lead approves it.", {"tag": "short-name", "example": "an item it would fit"}, who="member", mcp=True)
def _propose(c, tag="", example=""):
    return Result(f"Proposed {tags.propose(c.by, tag, example)}. A lead approves it.", f"Suggested the tag {tag}")


@action("handoff.write", "Write a hand-over page for a person: their open tasks, recent meetings, decisions and files.", {"person": "whose work", "to": "who takes over (optional)"}, who="lead")
def _handoff(c, person="", to=""):
    pid, staff = _person(c, person), c.view if pp.clearance(c.view) <= 1 else c.view | {"tier": "member"}        # the page is readable by staff, so it only holds staff material
    ts = [t for t in tk.list_for(staff) if t["owner"] == pid and t["status"] not in ("done", "dropped")]
    ms = sorted((m for m in catalog.meetings(staff) if pid in m.get("attendees", [])), key=lambda m: m.get("date") or "", reverse=True)[:8]
    topics = {x for t in ts for x in t.get("topics", [])}
    rs = [r for r in catalog.records(staff) if r.get("owner") == pid or topics & set(r.get("topics", []))][:12]
    ds = decisions.active_on(topics, staff)[:8]
    sec = lambda h, rows: f"## {h}\n" + ("\n".join(rows) or "None recorded.")
    body = "\n\n".join([sec("Open tasks", ["- " + _line(t) for t in ts]), sec("Recent meetings", [f"- [{m['id']}] {m.get('date') or ''} {m['title']}" for m in ms]),
                        sec("Decisions that affect this work", [f"- [{d['id']}] {d['title']}" for d in ds]), sec("Files and data", [f"- [{r['id']}] {r['title']}: {r.get('summary', '')[:120]}" for r in rs]),
                        "## Still to ask " + _name(pid) + "\n- What is half done and not written down?\n- Who outside the company is waiting on something?"])
    f = core.vault() / "handoffs" / f"{date.today().isoformat()}-{pid}.md"
    dump_md(f, {"title": f"Hand-over of {_name(pid)}'s work", "person": pid, "to": _person(c, to) if to else "", "date": date.today().isoformat(), "access": "staff", "written_by": c.by["id"]}, body)
    return Result(f"Saved as handoffs/{f.name}.\n\n{body}", f"Wrote a hand-over page for {_name(pid)}: {len(ts)} open tasks, {len(ms)} meetings", [t["id"] for t in ts])


# ---- doing: only after the person presses Confirm ----
def _ask_folder(c, a):
    p = sources.check_host_path(c.by, a.get("path", ""))
    a["path"], a["access"] = str(p), _level(a.get("access"), "exec-only")
    return f"Connect the folder {p} on {sources.this_host()}. I will read it, never change it. Files visible to: {core.LEVEL_LABEL[a['access']]}."


def _level(v, default):
    v = (v or default).lower().replace("c-suite", "exec-only").replace("executives", "exec-only").replace("everyone", "all")
    return v if v in core.LEVELS else default


@action("folder.add", "Connect a folder on this server so its files can be found and read.", {"path": "the full path", "access": "who may see it: staff, leads or exec-only (optional; exec-only if left out)"}, who="c-suite", confirm=True, ask=_ask_folder)
def _folder(c, path="", access="exec-only"):
    s = sources.add_host(c.by, path, access=_level(access, "exec-only"))
    return Result(f"Connected {s['name']} as {s['id']}: {s['files']:,} files, {s['size']}.", f"Connected {s['name']}: {s['files']:,} files, {s['size']}", [s["id"]])


def _ask_confirm(c, a):
    d = next((d for d in decisions.drafts_for(c.view) if d["id"] == a.get("id")), None)
    if not d:
        raise ValueError(f"there is no draft {a.get('id')}")
    if not decisions.may_confirm(c.by, d):
        raise PermissionError("only the person who decided, or the C-suite, can confirm this")
    a["tags"] = [t for t in _tags(a.get("tags")) if t in tags.approved_topics()] or d.get("tags") or []
    if not a["tags"]:
        raise ValueError(f"this decision needs a topic first. Choose from: {', '.join(tags.approved_topics())}")
    return f"Record as a decision: “{d['title']}”" + (f", project {d['project']}" if d.get("project") else "") + f", topics {', '.join(a['tags'])}. It can be replaced later, not edited."


@action("decision.confirm", "Turn a draft into a recorded decision.", {"id": "dr-0000", "tags": "approved topics, if the draft has none", "reasons": "optional"}, who="member", confirm=True, ask=_ask_confirm)
def _confirm(c, id="", tags="", reasons=""):
    r = decisions.confirm(c.by, id, {"tags": _tags(tags) or None, "reasons": reasons})
    return Result(f"Recorded as {r['id']}.", f"Recorded {r['id']}: {r['title']}", [r["id"]])


def _ask_replace(c, a):
    d = next((d for d in decisions.list_for(c.view) if d["id"] == a.get("id")), None)
    if not d or not a.get("title") or not a.get("reasons"):
        raise ValueError("name the decision to replace, the new choice, and the reason for the change")
    return f"Replace {d['id']} “{d['title']}” with “{a['title']}”. Reason: {a['reasons']}. The old one stays on record, marked as replaced."


@action("decision.replace", "Replace a recorded decision with a new one.", {"id": "D-000", "title": "the new choice", "decision": "what was chosen", "reasons": "why it changed"}, who="member", confirm=True, ask=_ask_replace)
def _replace(c, id="", title="", decision="", reasons=""):
    r = decisions.replace(c.by, id, {"title": title, "decision": decision, "reasons": reasons})
    return Result(f"{r['id']} replaces {id}.", f"{r['id']} now replaces {id}", [r["id"]])


def _ask_bot(c, a):
    from . import schedule as sch
    if not a.get("name") or not a.get("job"):
        raise ValueError("a bot needs a name and a job")
    when_ = ""
    if a.get("schedule"):
        sch.normalise(a["schedule"])
        when_ = " Runs " + sch.describe(a["schedule"]) + "."
    return f"Create and switch on the bot “{a['name']}”. Job: {a['job']}.{when_} It can look things up and report; it cannot change or send anything."


@action("bot.create", "Create a bot that does one job, on a schedule or when asked.", {"name": "short name", "job": "what it does, in one or two sentences", "schedule": "for example: every weekday 9am (optional)", "task": "what to do on each run"}, who="c-suite", confirm=True, ask=_ask_bot)
def _bot(c, name="", job="", schedule="", task=""):
    b = bots.create(c.by, {"name": name, "job": job, "tasks": [task or job], "enabled": True, "max_access": "staff", "schedules": [{"name": name, "spec": schedule, "task": task or job}] if schedule else []})
    return Result(f"Created the bot {b['name']}.", f"Created the bot {b['name']}" + (f", next run {b['schedules'][0]['next_run'][:16].replace('T', ' ')}" if b["schedules"] else ""))


def _ask_send(c, a):
    from . import channels
    on = channels.ready("staff")
    if not on:
        raise ValueError("no messaging service is connected. Connect Slack, Telegram or WhatsApp on the Connect page")
    if not a.get("text"):
        raise ValueError("write the message first")
    return f"Send to {' and '.join(on)}: “{a['text']}”"


@action("message.send", "Send a message to the company's connected Slack, Telegram or WhatsApp.", {"text": "the exact message"}, who="c-suite", confirm=True, ask=_ask_send)
def _send(c, text=""):
    from . import channels
    sent = channels.deliver(text, "staff", None)
    if not sent:
        raise ValueError("it could not be sent. See the Connect page")
    return Result("Sent to " + ", ".join(sent), "Sent to " + ", ".join(sent))
