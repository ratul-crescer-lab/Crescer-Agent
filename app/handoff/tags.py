"""Approved projects and topics, read from knowledge/tags.md. Editing that file changes behaviour; no code change.
Code rejects any tag that is not listed there, so tidiness never depends on the AI behaving."""
import re
from pathlib import Path

from . import core, people as pp
from .store import write_atomic

ROW = re.compile(r"^\|\s*`([a-z0-9-]+)`\s*\|(.*)\|\s*$")


def _file() -> Path:
    return core.vault() / "knowledge" / "tags.md"


def load() -> dict:
    """{'projects': {slug: [keywords]}, 'topics': {slug: {'meaning': str, 'keywords': [..]}}}"""
    out, section = {"projects": {}, "topics": {}}, None
    try:
        text = _file().read_text(encoding="utf-8")
    except OSError:
        return out
    for line in text.splitlines():
        if line.startswith("## "):
            h = line[3:].strip().lower()
            section = "projects" if h.startswith("project") else "topics" if h.startswith("topic") else None
            continue
        m = ROW.match(line.strip())
        if not m or section is None:
            continue
        cells = [c.strip() for c in m.group(2).split("|")]
        kws = [k.strip().lower() for k in cells[-1].split(",") if k.strip()]
        if section == "projects":
            out["projects"][m.group(1)] = kws
        else:
            out["topics"][m.group(1)] = {"meaning": cells[0] if len(cells) > 1 else "", "keywords": kws}
    return out


def approved_topics():
    return sorted(load()["topics"])


def approved_projects():
    return sorted(load()["projects"])


def check_topics(topics) -> list:
    """Return the list unchanged if every tag is approved. Otherwise say which ones are not and what is allowed."""
    t = load()["topics"]
    bad = [x for x in topics if x not in t]
    if bad:
        raise ValueError(f"Unknown tag(s): {', '.join(bad)}. Approved topics: {', '.join(sorted(t))}. "
                         "Propose a new one and a lead can approve it.")
    return list(topics)


def check_project(project):
    if project and project not in load()["projects"]:
        raise ValueError(f"Unknown project: {project}. Approved: {', '.join(approved_projects())}.")
    return project or ""


def _hit(text, kw):
    return re.search(r"(?<![a-z0-9])" + re.escape(kw) + r"(?![a-z0-9])", text) is not None


def suggest_topics(text, limit=3) -> list:
    """Topics whose keywords appear in the text, most hits first. Empty list means unfiled."""
    t, scored = text.lower(), []
    for slug, v in load()["topics"].items():
        n = sum(_hit(t, k) for k in v["keywords"])
        if n:
            scored.append((-n, slug))
    return [s for _, s in sorted(scored)[:limit]]


def suggest_project(text) -> str:
    t = text.lower()
    scored = sorted(((sum(_hit(t, k) for k in kws), slug) for slug, kws in load()["projects"].items()), reverse=True)
    if not scored or not scored[0][0] or (len(scored) > 1 and scored[1][0] == scored[0][0]):
        return ""                                        # nothing, or a tie: never guess
    return scored[0][1]


def add_unfiled(item_id, title, question):
    """Items we could not place wait here with a question. Same item is not listed twice."""
    f = core.vault() / "knowledge" / "unfiled.md"
    head = "# Unfiled\n\nItems the agent could not place. A lead answers, and the item is filed.\n\n"
    text = f.read_text(encoding="utf-8") if f.exists() else head
    if f"`{item_id}`" in text:
        return
    with core.LOCK:
        write_atomic(f, text.rstrip("\n") + f"\n- `{item_id}` {title}: {question}\n")


def drop_unfiled(ids) -> None:
    """Remove questions about items that no longer exist."""
    f = core.vault() / "knowledge" / "unfiled.md"
    if ids and f.exists():
        lines = f.read_text(encoding="utf-8").split("\n")
        write_atomic(f, "\n".join(x for x in lines if not any(x.startswith(f"- `{i}`") for i in ids)))


def propose(by, tag, example, kind="topic"):
    tag = core.slug(tag)
    f = core.vault() / "knowledge" / "proposals.md"
    head = "# Proposed tags\n\nA lead approves one by adding a row to `tags.md`.\n\n"
    text = f.read_text(encoding="utf-8") if f.exists() else head
    with core.LOCK:
        write_atomic(f, text.rstrip("\n") + f"\n- {core.now_iso()[:10]} **{tag}** ({kind}), proposed by {by['id']}. Example: {example}\n")
    return tag


def approve(by, tag, meaning, keywords, kind="topic"):
    """Add a row to tags.md. Leads and above only."""
    if pp.clearance(by) < core.TIERS["lead"]:
        raise PermissionError("only a lead or the C-suite can approve a tag")
    tag = core.slug(tag)
    if not tag or (tag in load()["topics"] or tag in load()["projects"]):
        raise ValueError("that tag already exists or is empty")
    kws = ", ".join(k.strip().lower() for k in keywords if k.strip())
    row = f"| `{tag}` | {kws} |" if kind == "project" else f"| `{tag}` | {meaning.replace('|', '/')} | {kws} |"
    f = _file()
    lines = f.read_text(encoding="utf-8").split("\n")
    want = "projects" if kind == "project" else "topics"
    sec, last = None, None
    for i, line in enumerate(lines):
        if line.startswith("## "):
            sec = "projects" if line[3:].strip().lower().startswith("project") else "topics" if line[3:].strip().lower().startswith("topic") else None
        if sec == want and ROW.match(line.strip()):
            last = i
    if last is None:
        raise ValueError("tags.md has no table to add to")
    with core.LOCK:
        lines.insert(last + 1, row)
        write_atomic(f, "\n".join(lines))
    core.audit(by["id"], "tag.approve", tag)
    return tag
