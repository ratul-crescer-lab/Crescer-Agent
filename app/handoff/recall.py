"""How chat finds things. It follows the router (CONTEXT.md), the same way the Work Engine does: read the catalog, open the few items it
points to and their links, then read the original only if the item is too thin. The full-text search (search.find) is the fallback,
used only when the catalog points nowhere.

The catalog is the generated wiki files: the INDEX.md files, the topic pages and the library graph index. It is the same for everyone,
because it describes the information, not the person asking. Access is still checked when an item is opened (search.item), so nobody
is shown an item above their level. Items above staff level are not in the catalog at all (see indexes.py); for those, the decision
check and the fallback search still apply, both filtered by level."""
import math, re

from . import core, library, search, tags

# WHY: these are the files an outside agent reads first too (CONTEXT.md, "where is / what is" row), so the app and Claude Code agree
CATALOG = ("knowledge/cards/INDEX.md", "knowledge/cards/INDEX-archive.md", "meetings/INDEX.md", "meetings/INDEX-archive.md",
           "tasks/INDEX.md", "tasks/INDEX-archive.md", "notes/INDEX.md", "notes/INDEX-archive.md", "decisions/INDEX.md", "wiki/graph/INDEX.md")
ROW = re.compile(r"^\|\s*`?([^|`\s]+)`?\s*\|(.*)\|\s*$")
TOPIC_LINE = re.compile(r"^- `([^`]+)`")
OPEN, LINKED, BODY, ORIGINAL = 8, 8, 1500, 1500


def rows() -> list:
    """(file, id, cells) for every row in the generated index files. Header rows are skipped."""
    out, root = [], core.root()
    for rel in CATALOG:
        try:
            text = (root / rel).read_text(encoding="utf-8")
        except OSError:
            continue
        for line in text.splitlines():
            m = ROW.match(line)
            if m and (search.ids(m.group(1)) == [m.group(1)] or library.PAGE_ID.fullmatch(m.group(1))):
                out.append((rel, m.group(1), [c.strip() for c in m.group(2).split("|")]))
    return out


def catalog() -> list:
    """(id, line) for every row in the catalog."""
    return [(iid, " ".join(cells)) for _, iid, cells in rows()]


def topic_ids(slug) -> list:
    try:
        text = (core.root() / "knowledge" / "topics" / f"{slug}.md").read_text(encoding="utf-8")
    except OSError:
        return []
    return [m.group(1) for m in map(TOPIC_LINE.match, text.splitlines()) if m]


def pick(text, limit=OPEN) -> list:
    """Ids the catalog points to for this question, best first. No AI and no person in it: the same question gives the same ids for anyone."""
    q = set(search.words(text))
    rows = catalog()
    if not q or not rows:
        return []
    lines = [(iid, set(search.words(line))) for iid, line in rows]
    n = len(lines) + 1
    df = {w: sum(1 for _, ws in lines if w in ws) for w in q}
    score = {}
    for iid, ws in lines:
        s = sum(math.log(1 + n / (1 + df[w])) for w in q & ws)
        if s:
            score[iid] = max(score.get(iid, 0), s)
    for slug in tags.suggest_topics(text):                          # the topic page lists everything filed under that topic
        for iid in topic_ids(slug):
            score[iid] = score.get(iid, 0) + 1.0
    best = sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))
    floor = best[0][1] * 0.3 if best else 0
    return [iid for iid, s in best[:limit] if s >= floor]


def _content(it, q) -> str:
    """The item as written, and the original only if the item says too little."""
    body = " ".join(str(it.get("body") or "").split())
    facts = "; ".join(f"{k}: {v}" for k, v in it.get("facts", []) if v)
    out = (facts + "\n" if facts else "") + body[:BODY]
    original = str(it.get("text") or "")
    if original and len(body) < 300:                                # GUARD: the original is read only when the card is too thin to answer from
        out += "\nFrom the original: " + search._excerpt(original, list(q), ORIGINAL)
    return out


def gather(view, text, skip=()) -> dict:
    """What chat gives the AI: the items the catalog points to, then their links one step out. Opened as `view`, so access holds."""
    q = list(dict.fromkeys(search.words(text)))
    picked = [i for i in pick(text) if i not in skip]
    opened, seen = [], set(skip)
    for iid in picked:
        it = search.item(view, iid)
        if it and iid not in seen:
            seen.add(iid)
            opened.append(it)
    linked = []
    for it in opened:
        for lid in it.get("links", []) or []:
            lid = lid if isinstance(lid, str) else (lid.get("id") if isinstance(lid, dict) else "")
            if not lid or lid in seen or len(linked) >= LINKED:
                continue
            seen.add(lid)
            n = search.item(view, lid)
            if n:
                linked.append(n)
    return {"picked": picked, "opened": opened, "linked": linked,
            "text": "\n\n".join([f"[{it['id']}] ({it['kind']}) {it['title']}\n{_content(it, q)}" for it in opened]
                                + ([("Linked to those (one step out):\n" + "\n".join(f"[{n['id']}] ({n['kind']}) {n['title']}" for n in linked))] if linked else []))}
