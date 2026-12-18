"""knowledge/ingested.md: every file the agent found, what it became, and what reached the wiki.
A readable copy of the app's own records (state.json, library-checked.json, the publish history), rebuilt after each change.
Editing it changes nothing, and the app never shows or searches it: file names of restricted notes are listed here."""
from collections import Counter

from . import core
from .store import load_json, load_md, write_atomic

FILE = "knowledge/ingested.md"
RESULT = {"done": "filed", "skipped": "skipped: not a meeting note", "waiting": "waiting: the meeting-notes bot is off", "new": "not read yet"}


def _cell(text) -> str:
    return " ".join(str(text).replace("|", "/").split())


def rebuild() -> None:
    v, d = core.vault(), core.data_dir()
    state = load_json(d / "state.json", {"files": {}}).get("files", {})
    meetings = {}
    for f in (v / "meetings").glob("mtg-*.md"):
        fm, _ = load_md(f)
        link = str(fm.get("notes_link") or "")
        if link.startswith("inbox/"):
            meetings[link[6:]] = fm
    checked = load_json(d / "library-checked.json", {})
    published = Counter()
    for r in load_json(d / "library-history.json", []):
        if not r.get("undone"):
            published[r.get("source")] += len(r.get("links") or [])
    waiting = set()
    for p in (v / "wiki" / "proposals").glob("lib-*.md"):
        fm, _ = load_md(p)
        if fm.get("status") == "pending":
            waiting.add(fm.get("source"))
    rows, counts, wiki_counts = [], Counter(), Counter()
    for name in sorted(set(state) | set(meetings)):
        rec, fm = state.get(name, {}), meetings.get(name, {})
        status = rec.get("status") or ("done" if fm else "new")
        result = RESULT.get(status) or f"failed {rec.get('failures', 0)} time(s): {rec.get('error', '')[:80]}"
        counts[result.split(":")[0].split(" ")[0]] += 1
        mid = fm.get("id", "")
        if not mid:
            wiki = "-"
        elif mid in waiting:
            wiki = "waiting for approval" + (f", {published[mid]} link(s) published" if published[mid] else "")
        elif published[mid]:
            wiki = f"{published[mid]} link(s) published"
        elif mid in checked:
            wiki = "checked, nothing to add"
        else:
            wiki = "not checked yet"
        if mid:
            wiki_counts["not checked yet" if wiki == "not checked yet" else "checked"] += 1
        first = rec.get("first") or fm.get("ingested") or ""
        rows.append(f"| {_cell(name)} | {first} | {_cell(result)} | {mid or '-'} | {wiki} |")
    total = ", ".join(f"{n} {k}" for k, n in counts.most_common())
    text = ("# Ingested\n\nEvery file the agent found in inbox/, what it became, and what reached the wiki. "
            "Rebuilt by the app after each ingest from its own records; editing this file changes nothing.\n\n"
            f"{len(rows)} files: {total or 'none yet'}. Wiki: {wiki_counts['checked']} meetings checked, {wiki_counts['not checked yet']} not yet.\n\n"
            "| file | first read | result | meeting | wiki |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
    f = v / FILE
    if not f.exists() or f.read_text(encoding="utf-8") != text:
        write_atomic(f, text)
