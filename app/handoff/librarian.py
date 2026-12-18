"""Propose cited library changes from filed sources. A link between two pages that already exist is published at once and can be
undone from the publish history. Anything that would make a new page waits for a lead or the C-suite."""
import hashlib
import json
import re
import threading
from collections import Counter

from . import catalog, core, engines, gemini, library, net, people, rules, sources, tags
from .store import dump_md, load_json, load_md, recording, save_json

WORKFLOW = "workflows/library/CONTEXT.md"
ENGINES = ("vllm", "local")
MAX_LINKS = 5
TEXT_LIMIT = 12000
PROPOSAL_ID = re.compile(r"lib-[0-9a-f]{24}")
PUBLISH_ID = re.compile(r"pub-[\w-]{10}")
LIBRARIAN = {"id": "librarian", "name": "Librarian"}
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


def run(bot, viewer, source_id="", limit=3, progress=None):
    """Check at most `limit` sources per run (None: every one not yet checked, as the Ingest button does). The model only returns data.
    Each source is marked checked as soon as it is done, so a stopped run carries on where it stopped."""
    if not _running.acquire(blocking=False):
        return {"quiet": True, "output": "The librarian is already checking sources."}
    try:
        return _run(bot, viewer, source_id, limit, progress)
    finally:
        _running.release()


def _run(bot, viewer, source_id, limit=3, progress=None):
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
        if limit and len(pending) == limit:
            break
    swept = sweep(viewer) if auto_on() else 0                # proposals filed before auto-publishing existed
    if not pending:
        if swept:
            library.rebuild()
            return {"output": f"{swept} link(s) between existing pages published from earlier proposals; see the publish history."}
        return {"quiet": True, "output": "No new readable sources to check."}
    engine = engine_for(bot.get("backend", ""))
    if not engine:
        raise PermissionError("the librarian needs a company or private-network model")
    count, failed, count_auto = 0, 0, [0]
    for n, source in enumerate(pending, 1):
        if progress:
            progress(n, len(pending))
        try:
            links = _suggest(engine, source, viewer, bot.get("model", ""))
        except (ValueError, net.NetError):
            failed += 1
            continue
        with core.LOCK:
            current = _source(viewer, source["source"])
            if not current or current["id"] != source["id"]:
                continue
            published = 0
            if links and auto_on():
                links, published = _auto(viewer, source, links)
            count_auto[0] += published
            if links:
                front = {key: source[key] for key in ("id", "source", "title", "date", "access")}
                front["access"] = max((entry["access"] for entry in links), key=core.level_of)
                dump_md(_folder() / (source["id"] + ".md"),
                        front | {"status": "pending", "links": links, "created_by": bot["id"], "created": core.now_iso()},
                        "# Library proposal\n\nCheck the cited sentences against the source before approving.")
                count += 1
            checked[source["source"]] = source["id"]
            save_json(checked_path, checked)
    if count_auto[0]:
        library.rebuild()
    said = f"{count} library proposal(s) waiting for review." + (f" {count_auto[0]} link(s) between existing pages published; see the publish history." if count_auto[0] else "")
    if failed:
        return {"status": "failed", "output": f"{said} {failed} source(s) could not be checked and can be retried."}
    return {"output": said}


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


def approve_many(by, ids) -> dict:
    """Publish several waiting proposals, each checked on its own as in review(). One that no longer fits is skipped, not forced."""
    done, skipped, undos = 0, [], []
    for pid in list(dict.fromkeys(ids))[:200]:
        try:
            undos.append(review(by, str(pid), True)["undo"])
            done += 1
        except (KeyError, ValueError) as e:
            skipped.append({"id": str(pid), "why": "no longer available" if isinstance(e, KeyError) else str(e)[:120]})
    return {"approved": done, "skipped": skipped, "undos": [u for u in undos if u]}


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
            _publish(by, proposal, proposal["links"], "reviewed")
        status = "approved" if approve else "dismissed"
        dump_md(path, proposal | {"status": status, "reviewed_by": by["id"], "reviewed": core.now_iso(), "feedback": feedback}, body)
        undo = actions.keep_undo(by, f"Library proposal {status}", changed)
        core.audit(by["id"], "library.review", f"{pid} {status}")
    if approve:
        from . import library
        library.rebuild()                                   # WHY: wiki/graph is generated; rebuilt after every publish so it never goes stale
    return {"status": status, "undo": undo}


# ---- publishing without a reviewer, and the history the C-suite reads ----
def auto_on() -> bool:
    return rules.setting(WORKFLOW, "publish_without_asking", "yes").lower() != "no"


def set_auto(by, on):
    if people.clearance(by) < core.TIERS["c-suite"]:
        raise PermissionError("only the C-suite can change automatic publishing")
    rules.set_setting(WORKFLOW, "publish_without_asking", "yes" if on else "no")
    core.audit(by["id"], "library.auto", "on" if on else "off")
    return {"auto": bool(on)}


def _history_file():
    return core.data_dir() / "library-history.json"


def _publish(by, proposal, entries, mode):
    """Write the links into their pages and record what was done. The caller holds core.LOCK."""
    staged = _edits(by, proposal | {"links": entries})
    root, created = core.root(), []
    for page, front, text in staged.values():
        if not page.exists():
            created.append(page.relative_to(root).as_posix())
        dump_md(page, front, text)
    labels = {node["id"]: node["label"] for node in library.graph(by)["nodes"]}
    for entry in entries:
        labels.update(entry["new"])
    record = {"id": "pub-" + core.new_key()[:10], "at": core.now_iso(), "by": by["id"], "mode": mode,
              "source": proposal["source"], "title": proposal.get("title", ""), "date": proposal.get("date", ""),
              "access": max((entry["access"] for entry in entries), key=core.level_of),
              "links": [entry["link"] for entry in entries], "labels": {iid: labels.get(iid, iid) for e in entries for iid in (e["link"]["from"], e["link"]["to"])},
              "pages": sorted(page.relative_to(root).as_posix() for page, _, _ in staged.values()), "created": created}
    history = load_json(_history_file(), [])
    history.append(record)
    save_json(_history_file(), history[-3000:])
    core.audit(by["id"], "library.publish", f"{record['id']} {mode} {proposal['source']}")
    return record


def _auto(viewer, source, links):
    """Publish the links whose two ends are pages already in the library. Returns (links still needing a person, count published)."""
    known = {node["id"] for node in library.graph(viewer)["nodes"]}
    ready = [entry for entry in links if all(iid in known for iid in entry["new"])]      # a page proposed earlier may exist by now
    if not ready:
        return links, 0
    try:
        _publish(LIBRARIAN | {"tier": viewer["tier"]}, {key: source[key] for key in ("source", "title", "date")}, ready, "auto")
    except ValueError:
        return links, 0                                         # FALLBACK: anything odd waits for a person instead
    return [entry for entry in links if entry not in ready], len(ready)


def sweep(viewer):
    """Publish the existing-page links of proposals still waiting, then keep only what needs a person."""
    done = 0
    with core.LOCK:
        for path in sorted(_folder().glob("lib-*.md")):
            front, body = load_md(path)
            if front.get("status") != "pending" or core.level_of(front.get("access", "exec-only")) > people.clearance(viewer):
                continue
            source = _source(viewer, front["source"])
            if not source or source["id"] != front["id"] or not all(_quote_in(e["link"]["quote"], source["text"]) for e in front["links"]):
                continue
            rest, published = _auto(viewer, source, front["links"])
            if not published:
                continue
            done += published
            if rest:
                dump_md(path, front | {"links": rest, "access": max((e["access"] for e in rest), key=core.level_of)}, body)
            else:
                dump_md(path, front | {"status": "published", "reviewed_by": "librarian", "reviewed": core.now_iso()}, body)
    return done


def _present(record):
    """Whether the links are still on their pages: an Undo elsewhere may have taken them off already."""
    root = core.root()
    for rel in record["pages"]:
        path = root / rel
        if path.is_file():
            links = load_md(path)[0].get("library_links") or []
            if any(link in links for link in record["links"]):
                return True
    return False


def history(by):
    if people.clearance(by) < core.TIERS["c-suite"]:
        raise PermissionError("the publish history is for the C-suite")
    names = {p["id"]: p["name"] for p in people.load()} | {"librarian": "Librarian"}
    out = []
    for record in reversed(load_json(_history_file(), [])):
        state = "undone" if record.get("undone") else "published" if _present(record) else "removed"
        out.append(record | {"state": state, "who": names.get(record["by"], record["by"]),
                             "undone_who": names.get((record.get("undone") or {}).get("by"), "")})
    return {"auto": auto_on(), "entries": out[:400]}


def undo_publish(by, rid):
    """Take one publish's links back off their pages. Pages it made are removed if nothing else was added to them since."""
    if not PUBLISH_ID.fullmatch(str(rid)):
        raise KeyError(rid)
    with core.LOCK:
        records = load_json(_history_file(), [])
        record = next((r for r in records if r["id"] == rid), None)
        if not record or not (people.clearance(by) >= core.TIERS["c-suite"] or record["by"] == by["id"]):
            raise KeyError(rid)
        if record.get("undone"):
            raise ValueError("this was undone already")
        root, made = core.root(), []
        for rel in record["pages"]:
            path = root / rel
            if not path.is_file():
                continue
            front, body = load_md(path)
            links = [link for link in front.get("library_links") or [] if link not in record["links"]]
            dump_md(path, front | {"library_links": links}, body)
            if rel in record["created"] and not links and body.strip() == f"# {front.get('title', '')}".strip():
                made.append((path, front.get("id")))
        used = {end for shelf in library.SHELVES.values() for page in (root / "wiki" / shelf).glob("*.md")
                for link in load_md(page)[0].get("library_links") or [] if isinstance(link, dict) for end in (link.get("from"), link.get("to"))}
        for path, iid in made:
            if iid not in used:                                 # GUARD: a later publish may point at a page this one made
                path.unlink()
        record["undone"] = {"by": by["id"], "at": core.now_iso()}
        save_json(_history_file(), records)
        core.audit(by["id"], "library.undo", f"{rid} {record['source']}")
    library.rebuild()
    return {"ok": True}
