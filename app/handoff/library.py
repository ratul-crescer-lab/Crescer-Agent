"""Markdown library shelves, source-backed relationships, and derived graph tables."""
import argparse
import csv
import io
import posixpath
import re
from datetime import date

from . import catalog, core, decisions, people, tags, tasks
from .store import load_md, write_atomic

SHELVES = {"problem": "problems", "method": "methods", "tool": "tools", "client": "clients", "project": "projects"}
PAGE_ID = re.compile(r"(?:" + "|".join(SHELVES) + r"):[a-z0-9]+(?:-[a-z0-9]+)*")
RELATIONSHIPS = {
    "solved by": ({"problem"}, {"method"}),
    "tried": ({"problem"}, {"method"}),
    "uses": ({"method", "task"}, {"tool"}),
    "for": ({"problem", "task"}, {"client", "project"}),
    "worked on by": (None, {"person"}),
    "kept in": ({"problem", "method", "tool", "record"}, {"location"}),
    "decided in": ({"decision"}, {"problem", "method"}),
}
NODE_FIELDS = ("id", "type", "label", "access", "page")
EDGE_FIELDS = ("s", "t", "kind", "source", "quote", "date", "access")


def _node(iid, kind, label, access, path):
    return dict(zip(NODE_FIELDS, (iid, kind, label, access, path)))


def _visible(viewer, access):
    return core.level_of(access) <= people.clearance(viewer)


def _pages(viewer, problems):
    if viewer["tier"] == "labeller":
        return
    root = core.root()
    projects = tags.approved_projects()
    for kind, shelf in SHELVES.items():
        for path in sorted((root / "wiki" / shelf).glob("*.md")):
            if path.name in ("README.md", "INDEX.md"):
                continue
            front, body = load_md(path)
            iid = f"{kind}:{path.stem}"
            label, access = front.get("title"), front.get("access")
            rel = path.relative_to(root).as_posix()
            if (not PAGE_ID.fullmatch(iid) or front.get("id") != iid or not isinstance(label, str)
                    or not label.strip() or not isinstance(access, str) or access not in core.LEVELS
                    or (kind == "project" and path.stem not in projects)):
                problems.append(f"{rel}: expected a matching id, title, and access, with an approved slug for projects")
                continue
            if _visible(viewer, access):
                yield _node(iid, kind, label.strip(), access, rel), front, body


def documents(viewer):
    """Searchable pages, without relationship metadata or private excerpts."""
    for node, _, body in _pages(viewer, []):
        yield node, body


def _existing(viewer):
    root = core.root()
    cards = {}
    for kind, folder, items in (
        ("record", "knowledge/cards", catalog.records(viewer)),
        ("meeting", "meetings", catalog.meetings(viewer)),
        ("task", "tasks", tasks.list_for(viewer)),
        ("decision", "decisions", decisions.list_for(viewer)),
    ):
        for item in items:
            iid = item.get("id")
            if not iid:
                continue
            filename = item["register"] if kind == "decision" else iid
            node = _node(iid, kind, item["title"], item.get("access") or "staff", f"{folder}/{filename}.md")
            if kind == "record":
                cards[iid] = node
            yield node, item
    for path in sorted((root / "people").glob("*.md")):
        front, _ = load_md(path)
        if front.get("id") and front.get("name") and front.get("active", True):
            yield _node("person:" + front["id"], "person", front["name"], "staff", f"people/{path.name}"), {}
    for path in sorted((root / "wiki" / "locations").glob("src-*.md")):
        front, _ = load_md(path)
        access = front.get("access", "exec-only")
        card = cards.get(front.get("card"))
        if front.get("id") == path.stem and card and _visible(viewer, access):
            # GUARD: a folder's card may have been restricted since its last directory refresh.
            access = max((access, card["access"]), key=core.level_of)
            yield _node(front["id"], "location", card["label"], access, f"wiki/locations/{path.name}"), {}


def _edge(owner, link, nodes, dates):
    if not isinstance(link, dict):
        raise ValueError("expected a link object")
    start, end, kind = link.get("from", owner), link.get("to"), link.get("kind")
    source, quote = link.get("source"), link.get("quote")
    if not all(isinstance(value, str) and value.strip() for value in (start, end, kind, source, quote)):
        raise ValueError("expected nonempty from, to, kind, source, and quote fields")
    if owner not in (start, end):
        raise ValueError("the declaring page must be one endpoint")
    if kind not in RELATIONSHIPS:
        raise ValueError(f"unknown relationship {kind!r}")
    if any(iid not in nodes for iid in (start, end, source)):
        raise ValueError("an endpoint or evidence source is missing or unavailable")
    origin_types, target_types = RELATIONSHIPS[kind]
    if (origin_types is not None and nodes[start]["type"] not in origin_types) or nodes[end]["type"] not in target_types:
        raise ValueError(f"invalid endpoints for {kind!r}")
    if nodes[source]["type"] not in {"meeting", "record"}:
        raise ValueError("evidence must point to a meeting or document card")
    stated_date = link.get("date", dates.get(source))
    if stated_date not in ("", None):
        try:
            if date.fromisoformat(stated_date).isoformat() != stated_date:
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError("evidence date must use YYYY-MM-DD") from None
    access = max((nodes[iid]["access"] for iid in (owner, start, end, source)), key=core.level_of)
    return start, end, kind, source, quote.strip(), stated_date or "", access


def graph(viewer, problems=None):
    """Resolve page IDs and citations against the same records the caller can open."""
    if viewer["tier"] == "labeller":
        return {"nodes": [], "edges": []}
    problems = [] if problems is None else problems
    entries = list(_existing(viewer))
    entries.extend((node, front) for node, front, _ in _pages(viewer, problems))
    nodes = {node["id"]: node for node, _ in entries}
    dates = {node["id"]: front.get("date") for node, front in entries}
    edges = set()
    for node, front in entries:
        links = front.get("library_links", [])
        if not isinstance(links, list):
            problems.append(f"{node['page']}: library_links must be a list")
            continue
        for number, link in enumerate(links, 1):
            try:
                edges.add(_edge(node["id"], link, nodes, dates))
            except ValueError as exc:
                problems.append(f"{node['page']}: library link {number}: {exc}")
    return {"nodes": [nodes[iid] for iid in sorted(nodes)],
            "edges": [dict(zip(EDGE_FIELDS, edge)) for edge in sorted(edges)]}


def item(viewer, iid):
    for node, body in documents(viewer):
        if node["id"] != iid:
            continue
        edges = [edge for edge in graph(viewer)["edges"] if iid in (edge["s"], edge["t"])]
        facts = [[edge["kind"].capitalize(),
                  f"[{edge['s']}] → [{edge['t']}]. “{edge['quote']}” [{edge['source']}]"
                  + (f" ({edge['date']})" if edge["date"] else "")] for edge in edges]
        references = [ref for edge in edges for ref in (edge["s"], edge["t"], edge["source"]) if ref != iid]
        return {"id": iid, "kind": node["type"], "title": node["label"], "access": node["access"],
                "body": body, "facts": facts, "links": list(dict.fromkeys(references)), "page": node["page"]}
    return None


def _csv(rows, fields):
    out = io.StringIO()
    writer = csv.DictWriter(out, fields, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue()


def rebuild():
    """Write staff-level exports. The app reads the underlying pages at request time."""
    with core.LOCK:
        problems = []
        full = graph({"tier": "c-suite", "id": "library-maintainer"}, problems)
        staff = {"tier": "member"}
        nodes = [node for node in full["nodes"] if _visible(staff, node["access"])]
        edges = [edge for edge in full["edges"] if _visible(staff, edge["access"])]
        folder = core.root() / "wiki" / "graph"
        lines = ["# Library graph", "", "Generated from Markdown. Includes staff-level material and below.", "",
                 "See [nodes.csv](nodes.csv) and [edges.csv](edges.csv) for the tables.", "",
                 "| ID | Type | Page |", "|---|---|---|"]
        for node in nodes:
            label = " ".join(node["label"].split()).replace("|", "&#124;").replace("[", "\\[").replace("]", "\\]")
            rel = posixpath.relpath(node["page"], "wiki/graph")
            lines.append(f"| `{node['id']}` | {node['type']} | [{label}]({rel}) |")
        write_atomic(folder / "nodes.csv", _csv(nodes, NODE_FIELDS))
        write_atomic(folder / "edges.csv", _csv(edges, EDGE_FIELDS))
        write_atomic(folder / "INDEX.md", "\n".join(lines) + "\n")
    return len(nodes), len(edges), problems


def main():
    parser = argparse.ArgumentParser(description="Rebuild the staff library graph from the Handoff Markdown folder.")
    parser.parse_args()
    nodes, edges, problems = rebuild()
    print(f"Rebuilt wiki/graph with {nodes} nodes and {edges} cited links.")
    for problem in problems:
        print(problem)
    return bool(problems)


if __name__ == "__main__":
    raise SystemExit(main())
