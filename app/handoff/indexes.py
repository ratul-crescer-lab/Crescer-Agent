"""Generated INDEX.md files: one line per item, so an agent reads the index instead of the whole folder.
Never hand-edited. Items above staff level are left out, because a file anyone can open must not describe them.
When an index passes 200 lines the oldest entries move to INDEX-archive.md."""
from pathlib import Path

from . import core
from .store import load_md, write_atomic

LIMIT = 200
HEAD = "# {title} index\n\nGenerated. Do not edit by hand. One line per item. Items above staff level are not listed here.\n\n"


def _public(fm) -> bool:
    return core.level_of(fm.get("access", "staff")) <= core.LEVELS["staff"]


def _cells(*xs):
    return " | ".join(str(x).replace("\n", " ").replace("|", "/") for x in xs)


def _named(f) -> str:
    """A meeting from a meeting folder is listed under its meeting name, so a question naming it finds it."""
    s = f.get("series", "")
    return f"{s}: {f['title']}" if s and s.lower() not in str(f["title"]).lower() else f["title"]


def _scan(folder: Path, pattern: str, line, sort_key, reverse=True):
    rows = []
    for f in sorted(folder.glob(pattern)):
        fm, body = load_md(f)
        if fm.get("id") and _public(fm):
            rows.append((sort_key(fm), line(fm, body)))
    rows.sort(key=lambda r: r[0], reverse=reverse)
    return [r[1] for r in rows]


def _write(folder: Path, title: str, lines: list, header: str):
    text = HEAD.format(title=title) + header + "\n".join(lines[:LIMIT]) + "\n"
    if len(lines) > LIMIT:
        text += f"\nOlder items ({len(lines) - LIMIT}): see INDEX-archive.md\n"
        write_atomic(folder / "INDEX-archive.md", HEAD.format(title=title + " archive") + header + "\n".join(lines[LIMIT:]) + "\n")
    else:
        try:
            (folder / "INDEX-archive.md").unlink()
        except OSError:
            pass
    write_atomic(folder / "INDEX.md", text)


def rebuild(kind: str) -> None:
    v = core.vault()
    if kind == "people":
        lines = _scan(v / "people", "*.md", lambda f, b: f"| {_cells(f['id'], f['name'], f['tier'], f.get('title', ''), 'active' if f.get('active', True) else 'inactive')} |",
                      lambda f: f["id"], reverse=False)
        _write(v / "people", "People", lines, "| id | name | tier | title | state |\n|---|---|---|---|---|\n")
    elif kind == "tasks":
        lines = _scan(v / "tasks", "task-*.md", lambda f, b: f"| {_cells(f['id'], f.get('status'), f.get('owner'), f.get('due') or f.get('due_text') or '', f.get('project', ''), ', '.join(f.get('topics', [])), f['title'])} |",
                      lambda f: f["id"])
        _write(v / "tasks", "Tasks", lines, "| id | status | owner | due | project | topics | title |\n|---|---|---|---|---|---|---|\n")
    elif kind == "meetings":
        lines = _scan(v / "meetings", "mtg-*.md", lambda f, b: f"| {_cells(f['id'], f.get('date') or '', f.get('project', ''), ', '.join(f.get('topics', [])), len(f.get('tasks_extracted', [])), _named(f))} |",
                      lambda f: (f.get("date") or "", f["id"]))
        _write(v / "meetings", "Meetings", lines, "| id | date | project | topics | tasks | title |\n|---|---|---|---|---|---|\n")
    elif kind == "cards":
        lines = _scan(v / "knowledge" / "cards", "*.md", lambda f, b: f"| {_cells(f['id'], f.get('type'), f.get('project', ''), ', '.join(f.get('topics', [])), f.get('owner', ''), f['title'])} |",
                      lambda f: f["id"])
        _write(v / "knowledge" / "cards", "Cards", lines, "| id | type | project | topics | owner | title |\n|---|---|---|---|---|---|\n")
    elif kind == "notes":
        lines = _scan(v / "notes", "note-*.md", lambda f, b: f"| {_cells(f['id'], f.get('date') or '', f.get('project', ''), f.get('subproject', ''), ', '.join(f.get('topics', [])), f.get('series', ''), f['title'])} |",
                      lambda f: (str(f.get("date") or ""), f["id"]))
        _write(v / "notes", "Notes", lines, "| id | date | project | sub-project | topics | meeting | title |\n|---|---|---|---|---|---|---|\n")
    elif kind == "topics":
        _topics(v)
    else:
        raise ValueError("unknown index " + kind)


def _topics(v: Path) -> None:
    """One page per approved topic: everything tagged with it, newest first. Staff level and below."""
    from . import decisions, tags
    items = {"Cards": ("knowledge/cards", "*.md"), "Meetings": ("meetings", "mtg-*.md"), "Tasks": ("tasks", "task-*.md"), "Notes": ("notes", "note-*.md")}
    loaded = {}
    for label, (d, pat) in items.items():
        loaded[label] = [fm for f in sorted((v / d).glob(pat)) for fm, _ in [load_md(f)] if fm.get("id") and _public(fm)]
    decs = [e for e in decisions.all_decisions() if core.level_of(e.get("access") or "staff") <= core.LEVELS["staff"]]
    for slug, info in tags.load()["topics"].items():
        out = [f"# {slug}", "", info["meaning"], "", "Generated. Do not edit by hand.", ""]
        for label, rows in loaded.items():
            hit = sorted((r for r in rows if slug in r.get("topics", [])), key=lambda r: str(r.get("date") or r["id"]), reverse=True)
            if hit:
                out += [f"## {label}", ""] + [f"- `{r['id']}` {r['title']}" + (f" ({r['status']}, {r['owner']})" if label == "Tasks" else "") for r in hit] + [""]
        dh = [e for e in decs if slug in e["tags"]]
        if dh:
            out += ["## Decisions", ""] + [f"- `{e['id']}` {e['title']} ({e['status']})" for e in dh] + [""]
        write_atomic(v / "knowledge" / "topics" / f"{slug}.md", "\n".join(out))


def rebuild_all() -> None:
    for k in ("people", "tasks", "meetings", "cards", "notes", "topics"):
        rebuild(k)
    from . import decisions
    decisions.rebuild_index()
