"""Propose cited library changes from filed sources and apply them after human review."""
import hashlib
import json
import re
import threading
from collections import Counter

from . import catalog, core, engines, gemini, library, net, people, sources, tags
from .store import dump_md, load_json, load_md, recording, save_json

WORKFLOW = "workflows/library/CONTEXT.md"
ENGINES = ("vllm", "local")
MAX_LINKS = 5
TEXT_LIMIT = 12000
PROPOSAL_ID = re.compile(r"lib-[0-9a-f]{24}")
_running = threading.Lock()
REVIEW_REASONS = {
    "wrong_relationship": ("The interpretation is wrong", "Require the sentence to assert the direction and kind of the link. A suggestion or a likely cause is neither an attempted method nor a successful fix."),
    "weak_evidence": ("The evidence is too weak", "Use one complete sentence that directly supports the relationship. Copy it exactly, including punctuation, without combining sentences."),
    "duplicate": ("This is already covered", "Reuse the known entity ID when it describes the same case. Skip a relationship that is already filed."),
    "out_of_scope": ("Outside the library's scope", "Start from the source’s Details and look for a problem, method, tool, client, or project. Skip attendance lists and links between two existing meeting, task, person, or document records."),
}
VALIDATION_LESSONS = {
    "quote": REVIEW_REASONS["weak_evidence"][1],
    "entity": "Use endpoint names literally present in the quotation. For a new page derive the lowercase hyphenated ID from that exact phrase.",
    "scope": REVIEW_REASONS["out_of_scope"][1],
    "relationship": REVIEW_REASONS["wrong_relationship"][1],
    "format": 'Return JSON only, in the shape {"links": [...]}, with at most five entries.',
}


def _folder():
    return core.root() / "wiki" / "proposals"


def engine_for(preferred=""):
    choices = (preferred,) if preferred in ENGINES else ENGINES
    return next((engine for engine in choices if engines.status(engine)["ready"]), "")


def _evidence(viewer, item, meeting):
    if meeting:
        original = sources.original(viewer, item["id"])
        if original:
            with original.open(encoding="utf-8", errors="replace") as handle:
                text = handle.read(TEXT_LIMIT)
            transcript = gemini.TRANSCRIPT_HEAD.search(text)
            text = text[:transcript.start()] if transcript else text
        else:
            text = item.get("summary", "")
    else:
        text = sources.card_text(item["id"]) or "\n\n".join(
            value for value in (item.get("summary"), item.get("body")) if value)
    text = text[:TEXT_LIMIT].strip()
    if not text:
        return None
    source = {"source": item["id"], "title": item["title"], "date": item.get("date") or "",
              "access": item.get("access") or "staff", "text": text}
    fingerprint = hashlib.sha256(json.dumps(source, sort_keys=True).encode()).hexdigest()[:24]
    return source | {"id": f"lib-{fingerprint}"}


def _source(viewer, iid):
    meeting = iid.startswith("mtg-")
    items = catalog.meetings(viewer) if meeting else catalog.records(viewer)
    item = next((item for item in items if item.get("id") == iid), None)
    return _evidence(viewer, item, meeting) if item else None


def _quote_in(quote, text):
    return isinstance(quote, str) and 1 <= len(quote.strip()) <= 800 and " ".join(quote.split()) in " ".join(text.split())


def _named(title, quote):
    needle = " ".join(title.casefold().split())
    return bool(needle and re.search(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", " ".join(quote.casefold().split())))


def _endpoint(value, nodes, quote):
    if not isinstance(value, dict):
        raise ValueError("invalid endpoint")
    iid, title = value.get("id"), value.get("title")
    if isinstance(iid, str) and iid in nodes:
        node = nodes[iid]
        if _named(node["label"], quote):
            return node
        raise ValueError("entity is absent from the quote")
    if (not isinstance(iid, str) or not library.PAGE_ID.fullmatch(iid)
            or not isinstance(title, str) or not 1 <= len(title) <= 100 or "\n" in title or not _named(title, quote)):
        raise ValueError("new entity needs a valid ID and a title from the quote")
    kind, slug = iid.split(":", 1)
    slug_from_title = core.slug(title)
    if slug != slug_from_title or (kind == "project" and slug not in tags.approved_projects()):
        raise ValueError("new entity needs a slug matching its title and an approved project")
    return {"id": iid, "type": kind, "label": title, "access": ""}


def _links(raw, source, viewer, rejected=None):
    rejected = Counter() if rejected is None else rejected
    try:
        data = json.loads(raw.strip().removeprefix("```json").removesuffix("```").strip())
    except ValueError:
        rejected["format"] += 1
        return []
    if not isinstance(data, dict) or not isinstance(data.get("links"), list) or len(data["links"]) > MAX_LINKS:
        rejected["format"] += 1
        return []
    graph = library.graph(viewer)
    nodes = {node["id"]: node for node in graph["nodes"]}
    result = []
    for entry in data["links"]:
        if not isinstance(entry, dict):
            rejected["format"] += 1
            continue
        endpoints = [entry.get(key) for key in ("from", "to")]
        if all(isinstance(value, dict) and isinstance(value.get("id"), str) for value in endpoints):
            if not any(library.PAGE_ID.fullmatch(value["id"]) for value in endpoints):
                rejected["scope"] += 1
                continue
        if not _quote_in(entry.get("quote"), source["text"]):
            rejected["quote"] += 1
            continue
        try:
            quote = entry["quote"].strip()
            start = _endpoint(entry.get("from"), nodes, quote)
            end = _endpoint(entry.get("to"), nodes, quote)
        except ValueError:
            rejected["entity"] += 1
            continue
        try:
            link = {"from": start["id"], "to": end["id"], "kind": entry.get("kind"), "source": source["source"],
                    "quote": quote, "date": source["date"]}
            if not any(node["type"] in library.SHELVES for node in (start, end)):
                rejected["scope"] += 1
                continue
            new = {node["id"]: node["label"] for node in (start, end) if not node.get("page")}
            from_source = {node["id"]: node | {"access": node["access"] or source["access"]} for node in (start, end)}
            edge = library._edge(start["id"], link, nodes | from_source, {})
            saved = {"link": link, "new": new, "access": edge[-1]}
            if dict(zip(library.EDGE_FIELDS, edge)) not in graph["edges"] and saved not in result:
                result.append(saved)
        except ValueError:
            rejected["relationship"] += 1
            continue
    return result


def _feedback_file():
    return core.data_dir() / "library-validation-feedback.json"


def _lessons(viewer):
    level = people.clearance(viewer)
    seen = Counter()
    for result in load_json(_feedback_file(), []):
        if core.level_of(result["access"]) <= level:
            seen.update({VALIDATION_LESSONS[key]: count for key, count in result["rejected"].items() if key in VALIDATION_LESSONS})
    for path in _folder().glob("lib-*.md"):
        front, _ = load_md(path)
        reason = front.get("feedback")
        if (front.get("status") == "dismissed" and isinstance(reason, str) and reason in REVIEW_REASONS
                and core.level_of(front.get("access", "exec-only")) <= level):
            source = _source(viewer, front["source"])
            if source and source["id"] == front["id"]:
                seen[REVIEW_REASONS[reason][1]] += 3
    return [lesson for lesson, _ in seen.most_common(4)]


def _remember_rejections(access, rejected):
    if rejected:
        with core.LOCK:
            path = _feedback_file()
            history = load_json(path, [])
            history.append({"access": access, "rejected": dict(rejected)})
            save_json(path, history[-24:])


def _suggest(engine, source, viewer, model):
    workflow = (core.root() / WORKFLOW).read_text(encoding="utf-8")
    prompt = workflow.split("```text\n", 1)[1].split("```", 1)[0].strip()
    nodes = library.graph(viewer)["nodes"]
    nodes.sort(key=lambda node: node["type"] not in library.SHELVES)
    candidates = [{"id": node["id"], "title": node["label"]} for node in nodes if _named(node["label"], source["text"])][:35]
    payload = {"candidate_entities": candidates, "source_text": source["text"]}
    lessons = _lessons(viewer)
    if lessons:
        prompt += "\n\nCorrections from earlier checks:\n" + "\n".join("- " + lesson for lesson in lessons)
    messages = [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}]
    rejected = Counter()
    response = engines.complete(engine, prompt, messages, max_tokens=2400, timeout=180, model=model)
    links = _links(response, source, viewer, rejected)
    _remember_rejections(source["access"], rejected)
    if links or not rejected:
        return links
    repair = "\n\nThe previous response had no usable links. Try once more:\n" + "\n".join(
        "- " + VALIDATION_LESSONS[key] for key, _ in rejected.most_common())
    rejected = Counter()
    response = engines.complete(engine, prompt + repair, messages, max_tokens=2400, timeout=180, model=model)
    links = _links(response, source, viewer, rejected)
    _remember_rejections(source["access"], rejected)
    if rejected.get("format") and not links:
        raise ValueError("the model did not return usable JSON")
    return links


def run(bot, viewer, source_id=""):
    """Check at most three revisions per run. The model only returns data."""
    if not _running.acquire(blocking=False):
        return {"quiet": True, "output": "The librarian is already checking sources."}
    try:
        return _run(bot, viewer, source_id)
    finally:
        _running.release()


def _run(bot, viewer, source_id):
    checked_path = core.data_dir() / "library-checked.json"
    checked = load_json(checked_path, {})
    items = [(item, True) for item in catalog.meetings(viewer)]
    items.extend((item, False) for item in catalog.records(viewer) if item.get("type") in {"doc", "report", "experiment"})
    items.sort(key=lambda pair: (pair[0].get("date") or "", pair[0]["id"]), reverse=True)
    pending = []
    for item, meeting in items:
        if source_id and source_id != item["id"]:
            continue
        evidence = _evidence(viewer, item, meeting)
        if evidence and checked.get(item["id"]) != evidence["id"] and not (_folder() / (evidence["id"] + ".md")).exists():
            pending.append(evidence)
        if len(pending) == 3:
            break
    if not pending:
        return {"quiet": True, "output": "No new readable sources to check."}
    engine = engine_for(bot.get("backend", ""))
    if not engine:
        raise PermissionError("the librarian needs a company or private-network model")
    count, failed = 0, 0
    for source in pending:
        try:
            links = _suggest(engine, source, viewer, bot.get("model", ""))
        except (ValueError, net.NetError):
            failed += 1
            continue
        with core.LOCK:
            current = _source(viewer, source["source"])
            if not current or current["id"] != source["id"]:
                continue
            if links:
                front = {key: source[key] for key in ("id", "source", "title", "date", "access")}
                front["access"] = max((entry["access"] for entry in links), key=core.level_of)
                dump_md(_folder() / (source["id"] + ".md"),
                        front | {"status": "pending", "links": links, "created_by": bot["id"], "created": core.now_iso()},
                        "# Library proposal\n\nCheck the cited sentences against the source before approving.")
                count += 1
            checked[source["source"]] = source["id"]
            save_json(checked_path, checked)
    if failed:
        return {"status": "failed", "output": f"{count} library proposal(s) waiting for review. {failed} source(s) could not be checked and can be retried."}
    return {"output": f"{count} library proposal(s) waiting for review."}


def _visible(by, front):
    if people.clearance(by) < core.TIERS["lead"] or front.get("status") != "pending":
        return False
    if people.clearance(by) < core.level_of(front.get("access", "exec-only")):
        return False
    source = _source(by, front["source"])
    if not source or source["id"] != front["id"]:
        return False
    visible = {node["id"] for node in library.graph(by)["nodes"]}
    for entry in front["links"]:
        for key in ("from", "to"):
            iid = entry["link"][key]
            if iid in visible:
                continue
            if iid not in entry["new"]:
                return False
            kind, slug = iid.split(":", 1)
            if (core.root() / "wiki" / library.SHELVES[kind] / f"{slug}.md").exists():
                return False
    return True


def pending(by):
    if people.clearance(by) < core.TIERS["lead"]:
        return []
    return [front for path in sorted(_folder().glob("lib-*.md")) for front, _ in [load_md(path)] if _visible(by, front)]


def _edits(by, proposal):
    nodes = {node["id"]: node for node in library.graph(by)["nodes"]}
    staged = {}
    for entry in proposal["links"]:
        link, new = entry["link"], entry["new"]
        for iid, label in new.items():
            if iid in nodes and nodes[iid]["label"].casefold() != label.casefold():
                raise ValueError("a proposed entity now has a different title")
            if iid not in nodes:
                kind, slug = iid.split(":", 1)
                if not library.PAGE_ID.fullmatch(iid) or (kind == "project" and slug not in tags.approved_projects()):
                    raise ValueError("a proposed entity has an invalid ID")
                page = core.root() / "wiki" / library.SHELVES[kind] / f"{slug}.md"
                if page.exists():
                    raise ValueError("a proposed page already exists or is restricted")
                front = {"id": iid, "title": label, "access": proposal["access"], "brief": "needs-review"}
                staged[iid] = (page, front, f"# {label}")
                nodes[iid] = library._node(iid, kind, label, proposal["access"], page.relative_to(core.root()).as_posix())
        start, end = link["from"], link["to"]
        edge = library._edge(start, link, nodes, {})
        access = edge[-1]
        owner = next((iid for iid in (start, end) if nodes[iid]["type"] in library.SHELVES
                      and core.level_of(nodes[iid]["access"]) >= core.level_of(access)), None)
        if owner is None:
            raise ValueError("the cited evidence is more restricted than either page")
        if owner not in staged:
            path = core.root() / nodes[owner]["page"]
            front, body = load_md(path)
            staged[owner] = (path, front, body)
        front = staged[owner][1]
        links = front.setdefault("library_links", [])
        if not isinstance(links, list):
            raise ValueError("an existing page has malformed links")
        if link not in links:
            links.append(link)
    return staged


def review(by, pid, approve, feedback=""):
    from . import actions
    if not PROPOSAL_ID.fullmatch(pid):
        raise KeyError(pid)
    if not isinstance(feedback, str) or (feedback and (approve or feedback not in REVIEW_REASONS)):
        raise ValueError("choose a supported rejection reason")
    path = _folder() / f"{pid}.md"
    with core.LOCK, recording() as changed:
        if not path.is_file():
            raise KeyError(pid)
        proposal, body = load_md(path)
        if not _visible(by, proposal):
            raise KeyError(pid)
        if approve:
            evidence = _source(by, proposal["source"])
            for entry in proposal["links"]:
                if entry["link"]["source"] != evidence["source"] or not _quote_in(entry["link"]["quote"], evidence["text"]):
                    raise ValueError("a proposed quotation no longer matches its source")
            for page, front, text in _edits(by, proposal).values():
                dump_md(page, front, text)
        status = "approved" if approve else "dismissed"
        dump_md(path, proposal | {"status": status, "reviewed_by": by["id"], "reviewed": core.now_iso(), "feedback": feedback}, body)
        undo = actions.keep_undo(by, f"Library proposal {status}", changed)
        core.audit(by["id"], "library.review", f"{pid} {status}")
    if approve:
        from . import library
        library.rebuild()                                   # WHY: wiki/graph is generated; rebuilt after every publish so it never goes stale
    return {"status": status, "undo": undo}
