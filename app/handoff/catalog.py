"""The vault of knowledge: catalog records (where things live), meetings, tasks, people, and the graph, topic hubs and search built over them."""
import re

from . import core, people as pp, tags, tasks as tk
from .store import dump_md, load_md, next_id

TYPES = {"experiment": "exp", "dataset": "dst", "doc": "doc", "report": "rpt", "code": "cod", "other": "oth", "answer": "ans"}
KINDS = {"gdrive": "Google Drive", "server": "Server", "computer": "A person's computer", "vault": "This folder", "other": "Other"}


def _rdir():
    return core.vault() / "knowledge" / "cards"


def _cards():
    """Card files only. INDEX.md and INDEX-archive.md sit in the same folder and are not cards."""
    return [f for f in sorted(_rdir().glob("*.md")) if not f.name.startswith("INDEX")]


def _ok(p, item):
    return core.level_of(item.get("access", "staff")) <= pp.clearance(p)


def records(p):
    out = []
    for f in _cards():
        fm, body = load_md(f)
        if _ok(p, fm):
            out.append(fm | {"body": body})
    return out


# "Iris Sync - 2026-12-16 1229 EST - Notes by Gemini" is the meeting "Iris Sync". The date is kept in its own field.
_NOISE = re.compile(r"^\[SAMPLE\]\s*|\s*-\s*Notes by Gemini\s*$|\s*-\s*\d{4}[-_/]\d\d[-_/]\d\d(?:[ _]\d{1,2}[:_]?\d\d)?(?:\s*[A-Z]{2,4})?\s*$", re.I)


def meeting_name(m) -> str:
    """Which meeting this is: its meeting folder's name, else its title without the date and the Gemini suffix."""
    if m.get("series"):
        return m["series"]
    title, last = str(m.get("title") or ""), None
    pasted = re.match(r"\d{8}-\d{6}-(.+)", title)        # a pasted or uploaded note is titled after its file: 20261218-0605-iris-sync-2026-11-02-1200-est
    if pasted:
        title = re.sub(r"-\d{4}-\d\d-\d\d.*$", "", pasted[1]).replace("-", " ").title()
    while title != last:
        last, title = title, _NOISE.sub("", title).strip()
    return title or str(m.get("title") or "")


def meetings(p):
    out = []
    for f in sorted((core.vault() / "meetings").glob("mtg-*.md")):
        fm, body = load_md(f)
        if not _ok(p, fm):
            continue
        if p["tier"] == "labeller" and p["id"] not in fm.get("attendees", []):
            continue
        out.append(fm | {"summary": body})
    return out


def add_record(by, d):
    if not pp.can(by, "add_record"):
        raise PermissionError("you cannot add records")
    title = (d.get("title") or "").strip()
    typ = d.get("type", "other")
    loc = d.get("location") or {}
    if not title or typ not in TYPES or loc.get("kind") not in KINDS or not (loc.get("path") or "").strip():
        raise ValueError("a record needs a title, a type, and a location with a path")
    access = d.get("access", "staff")
    if access not in core.LEVELS or core.level_of(access) > pp.clearance(by):
        raise PermissionError("you cannot create material above your own level")
    rid = next_id(TYPES[typ], _rdir())
    fm = {"id": rid, "title": title, "type": typ, "location": {"kind": loc["kind"], "host": loc.get("host") or None, "path": loc["path"].strip()},
          "owner": d.get("owner") or by["id"], "date": d.get("date") or core.now_iso()[:10], "topics": tags.check_topics([core.slug(t) for t in d.get("topics", []) if t.strip()]),
          "related": d.get("related", []), "summary": d.get("summary", ""), "access": access, "confidence": d.get("confidence", "medium"),
          "last_verified": core.now_iso()[:10], "added_by": by["id"]}
    with core.LOCK:
        dump_md(_rdir() / f"{rid}.md", fm, d.get("body", ""))
    return fm


def update_record(by, rid, d):
    f = _rdir() / f"{rid}.md"
    if not f.exists():
        raise KeyError(rid)
    fm, body = load_md(f)
    if not _ok(by, fm):
        raise KeyError(rid)
    if not (pp.can(by, "manage_bots") or fm.get("added_by") == by["id"] or fm.get("owner") == by["id"]):
        raise PermissionError("only the C-suite or the owner can edit a record")
    for k in ("title", "type", "location", "owner", "date", "topics", "related", "summary", "access", "confidence", "review"):
        if k in d:
            fm[k] = tags.check_topics(d[k]) if k == "topics" else d[k]
    if core.level_of(fm["access"]) > pp.clearance(by):
        raise PermissionError("you cannot set a level above your own")
    fm["last_verified"] = core.now_iso()[:10]
    with core.LOCK:
        dump_md(f, fm, d.get("body", body))
    return fm


def delete_record(by, rid):
    if not pp.can(by, "delete"):
        raise PermissionError("only the C-suite can delete records")
    f = _rdir() / f"{rid}.md"
    if not f.exists():
        raise KeyError(rid)
    with core.LOCK:
        f.unlink()


def graph(p, focus=None):
    recs, mts, tks = records(p), meetings(p), tk.list_for(p)
    ppl = {x["id"]: x for x in pp.load() if x.get("active", True)}
    nodes, edges, seen = {}, [], set()

    def node(i, typ, label, **kw):
        nodes.setdefault(i, {"id": i, "type": typ, "label": label, **kw})

    def edge(a, b, kind):
        if a in nodes and b in nodes and (a, b, kind) not in seen:
            seen.add((a, b, kind)); edges.append({"s": a, "t": b, "kind": kind})
    from . import decisions, quicknotes
    qns = quicknotes.list_for(p)
    decs = [d for d in decisions.list_for(p) if not str(d.get("status", "")).startswith("superseded")]
    for r in recs:                                            # a connected folder's card is drawn as a folder: where data lives
        node(r["id"], "folder" if r.get("source_id") else "record", r["title"], sub=r.get("summary", "")[:80] if r.get("source_id") else r["type"], access=r.get("access"))
    for m in mts:
        node(m["id"], "meeting", m["title"], sub=m.get("date"))
    for t in tks:
        node(t["id"], "task", t["title"], sub=t["status"])
    for d in decs:
        node(d["id"], "decision", d["title"], sub=d.get("date"))
    for n in qns:
        node(n["id"], "note", n["title"], sub=n.get("date"))
    topics, projects = set(), set()
    for it in recs + mts + tks + qns:
        topics.update(it.get("topics", []))
        projects.add(it.get("project") or "")
    for d in decs:
        topics.update(d.get("tags", []))
        projects.add(d.get("project") or "")
    for tp in sorted(topics):
        node("topic:" + tp, "topic", tp)
    for pj in sorted(filter(None, projects)):
        node("project:" + pj, "project", pj)
    for pid, x in ppl.items():
        node("person:" + pid, "person", x["name"], sub=x["tier"])
    names = {x["name"].lower(): pid for pid, x in ppl.items()}
    for d in decs:
        for tp in d.get("tags", []): edge(d["id"], "topic:" + tp, "topic")
        if d.get("project"): edge(d["id"], "project:" + d["project"], "project")
        who = str(d.get("decided_by") or "")
        edge(d["id"], "person:" + (who if who in ppl else names.get(who.lower(), "")), "decided")
        for mid in re.findall(r"\bmtg-\d+", str(d.get("source") or "")): edge(mid, d["id"], "decided in")
    for n in qns:
        for tp in n.get("topics", []): edge(n["id"], "topic:" + tp, "topic")
        edge(n["id"], "person:" + str(n.get("author")), "wrote")
        if n.get("meeting"): edge(n["meeting"], n["id"], "note")
    for it in recs + mts + tks + qns:
        if it.get("project"): edge(it["id"], "project:" + it["project"], "project")
    for r in recs:
        for tp in r.get("topics", []): edge(r["id"], "topic:" + tp, "topic")
        edge(r["id"], "person:" + str(r.get("owner")), "owner")
        for rel in r.get("related", []): edge(r["id"], rel, "related")
    for m in mts:
        for tp in m.get("topics", []): edge(m["id"], "topic:" + tp, "topic")
        for a in m.get("attendees", []): edge(m["id"], "person:" + a, "attended")
        for tid in m.get("tasks_extracted", []): edge(m["id"], tid, "extracted")
    for t in tks:
        for tp in t.get("topics", []): edge(t["id"], "topic:" + tp, "topic")
        edge(t["id"], "person:" + str(t.get("owner")), "owner")
    # drop people with no connection so the picture stays readable
    linked = {e["s"] for e in edges} | {e["t"] for e in edges}
    nodes = {k: v for k, v in nodes.items() if k in linked or v["type"] != "person"}
    from . import library
    published = library.graph(p)
    endpoints = {edge[key] for edge in published["edges"] for key in ("s", "t")}
    for item in published["nodes"]:
        if item["type"] in library.SHELVES or item["id"] in endpoints:
            nodes[item["id"]] = {**nodes.get(item["id"], {}), **item}     # a project with a wiki page opens that page
    edges.extend(published["edges"])
    if focus and focus in nodes:
        keep = {focus} | {e["t"] for e in edges if e["s"] == focus} | {e["s"] for e in edges if e["t"] == focus}
        hub = ("topic", "project")
        keep |= {e["t"] for e in edges if e["s"] in keep and nodes.get(e["s"], {}).get("type") in hub} | {e["s"] for e in edges if e["t"] in keep and nodes.get(e["t"], {}).get("type") in hub}
        nodes = {k: v for k, v in nodes.items() if k in keep}
    edges = [e for e in edges if e["s"] in nodes and e["t"] in nodes]
    return {"nodes": list(nodes.values()), "edges": edges}


GROUPS = {"tasks": "Action items", "meetings": "Meetings", "decisions": "Decisions", "notes": "Notes", "knowledge": "Documents and filed answers", "wiki": "Library"}
LINK = re.compile(r"^\[(.*)\]\([^)]*\)$")


def index() -> list:
    """The wiki's index on screen: the generated INDEX.md files, grouped. The same for everyone, because it describes the information,
    not the person (items above staff level are never in these files)."""
    from . import recall
    out = {name: [] for name in GROUPS.values()}
    for rel, iid, cells in recall.rows():
        group = GROUPS[rel.split("/")[0]]
        cells = [LINK.sub(r"\1", c).replace("\\[", "[").replace("\\]", "]").replace("&#124;", "|") for c in cells if c]
        out[group].append({"id": iid, "title": cells[-1] if cells else iid, "note": " · ".join(cells[:-1])})
    return [{"name": k, "rows": sorted(v, key=lambda r: r["id"], reverse=True)} for k, v in out.items()]


LINE = re.compile(r"^## \[(\d{4}-\d\d-\d\d)\]\s*([\w-]+)\s*\|\s*(.*?)(?:\s*\|\s*([^|]*))?$")


def history(p, limit=300) -> list:
    """log.md on screen, newest first, with titles added for what this person may open.
    GUARD: the C-suite sees every line. Anyone else sees a line only if it names at least one item and they may see all of them,
    so the log never hints at something above their level."""
    from . import search
    try:
        text = (core.root() / "log.md").read_text(encoding="utf-8")
    except OSError:
        return []
    names = {x["id"]: x["name"] for x in pp.load()}
    top, seen, out = pp.clearance(p) >= core.TIERS["c-suite"], {}, []
    for raw in reversed(text.splitlines()):
        m = LINE.match(raw)
        if not m:
            continue
        date, kind, what, who = m.groups()
        ids = search.ids(what)
        if "decision.confirm" in what:                      # the draft id is gone once confirmed; the decision id decides
            ids = [i for i in ids if not i.startswith("dr-")]
        for i in ids:
            if i not in seen:
                seen[i] = search.item(p, i)
        if not top and not (ids and all(seen[i] for i in ids)):
            continue
        who = (who or "").strip()
        out.append({"date": date, "type": kind, "what": what.strip(), "who": names.get(who, who),
                    "items": [{"id": i, "title": seen[i]["title"]} for i in ids if seen[i]]})
        if len(out) >= limit:
            break
    return out


def topic_hub(p, slug):
    recs = [r for r in records(p) if slug in r.get("topics", [])]
    mts = [m for m in meetings(p) if slug in m.get("topics", [])]
    tks = [t for t in tk.list_for(p) if slug in t.get("topics", [])]
    ppl = {x["id"]: x["name"] for x in pp.load()}
    people = sorted({t["owner"] for t in tks if t["owner"] != "unassigned"} | {r["owner"] for r in recs if r.get("owner")})
    return {"topic": slug, "records": recs, "meetings": mts, "tasks": tks, "people": [{"id": i, "name": ppl.get(i, i)} for i in people],
            "counts": {"records": len(recs), "meetings": len(mts), "tasks": len(tks), "open": sum(t["status"] not in ("done", "dropped") for t in tks)}}


def all_topics(p):
    hubs = {}
    for it in records(p) + meetings(p) + tk.list_for(p):
        for t in it.get("topics", []):
            hubs[t] = hubs.get(t, 0) + 1
    return [{"topic": k, "items": v} for k, v in sorted(hubs.items(), key=lambda x: -x[1])]
