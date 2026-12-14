"""Views over published library pages, project records and the file directory."""
from . import catalog, core, decisions, directory, library, search, sources, tags, tasks, quicknotes
from .store import load_md

PAGE_TYPES = set(library.SHELVES) | {"location"}


def _ref(node):
    return {"id": node["id"], "title": node["label"], "kind": node["type"]}


def _snapshot(viewer):
    if viewer["tier"] == "labeller":
        raise KeyError("wiki")
    graph = library.graph(viewer)
    location_ids = {source["id"] for source in sources.list_for(viewer)}
    nodes = {node["id"]: node for node in graph["nodes"]
             if node["type"] != "location" or node["id"] in location_ids}
    for project in tags.approved_projects():
        iid = f"project:{project}"
        nodes.setdefault(iid, {"id": iid, "label": project.replace("-", " ").title(), "type": "project",
                              "access": "staff", "page": ""})
    return nodes, [edge for edge in graph["edges"] if edge["s"] in nodes and edge["t"] in nodes]


def index(viewer, query=""):
    nodes, _ = _snapshot(viewer)
    pages = [_ref(node) for node in nodes.values() if node["type"] in PAGE_TYPES]
    pages.sort(key=lambda item: (item["title"].casefold(), item["id"]))
    if not query.strip():
        return {"pages": pages}
    hits = search.find(viewer, query, limit=40, kinds=set(library.SHELVES) | {"card", "meeting", "task", "decision"})
    words = search.words(query)
    visible = {item["id"] for item in hits}
    hits.extend(item for item in pages if item["id"] not in visible and words
                and all(word in item["title"].casefold() for word in words))
    return {"results": hits}


def _project_records(viewer, slug):
    def rows(items, kind):
        return [{"id": item["id"], "title": item["title"], "kind": kind} for item in items if item.get("project") == slug]

    meetings = sorted(catalog.meetings(viewer), key=lambda item: (item.get("date") or "", item["id"]), reverse=True)
    active_decisions = [item for item in decisions.list_for(viewer) if item["status"].startswith("active")]
    open_tasks = [item for item in tasks.list_for(viewer) if item["status"] not in ("done", "dropped")]
    open_tasks.sort(key=lambda item: (item.get("due") or "9999", item["id"]))
    return {"Quick notes": rows(quicknotes.list_for(viewer), "note"), "Action items": rows(open_tasks, "task"), "Decisions": rows(active_decisions, "decision"),
            "Meetings": rows(meetings, "meeting")}


def page(viewer, iid):
    nodes, edges = _snapshot(viewer)
    node = nodes.get(iid)
    if not node or node["type"] not in PAGE_TYPES:
        raise KeyError(iid)
    front, body = load_md(core.root() / node["page"]) if node["page"] else ({}, "")
    related = []
    backlinks = []
    for edge in edges:
        if iid not in (edge["s"], edge["t"]):
            continue
        outgoing = edge["s"] == iid
        other = edge["t"] if outgoing else edge["s"]
        relation = {"kind": edge["kind"], "page": _ref(nodes[other]), "source": _ref(nodes[edge["source"]]),
                    "quote": edge["quote"], "date": edge["date"]}
        (related if outgoing else backlinks).append(relation)

    data = _ref(node) | {"access": node["access"], "body": body, "related": related, "backlinks": backlinks}
    if node["type"] == "project":
        data["project_records"] = _project_records(viewer, iid.split(":", 1)[1])
    if node["type"] == "location":
        source = sources.get_for(viewer, iid)
        data["location"] = {"where": directory.where_label(source), "files": front.get("files", 0),
                            "checked": front.get("checked", ""), "types": front.get("types", [])}
    return data
