"""Background for a task or a meeting, quoted from the meeting's own Gemini note. Nothing is written by a model: a task gets the
Details paragraph that shares the most words with it, so a reader can tell which project, region or model it is about."""
import re

from . import catalog, core, gemini

LEAD = 320          # characters of a paragraph shown before "Read the whole discussion"


def _lead(text: str) -> str:
    out = ""
    for sentence in re.split(r"(?<=[.!?])\s+", text.strip()):
        if out and len(out) + len(sentence) > LEAD:
            break
        out = (out + " " + sentence).strip()
        if len(out) >= LEAD // 2:
            break
    return out if len(out) <= LEAD else out[:LEAD].rsplit(" ", 1)[0] + "..."


def _note(p, mid):
    """The filed Gemini note of a meeting this person may see, or None."""
    m = next((m for m in catalog.meetings(p) if m["id"] == mid), None)
    rel = str((m or {}).get("notes_link") or "")
    base = (core.vault() / "inbox").resolve()
    path = (base / rel[6:]).resolve() if rel.startswith("inbox/") else None
    if not path or base not in path.parents or not path.is_file():           # GUARD: only a note this app filed, inside inbox/
        return None
    return path


def discussed(p, mid, corrected=True) -> list:
    """The Details of a meeting: one entry per topic, with the sentence or two that open it. [] if we do not hold a Gemini note."""
    path = _note(p, mid)
    if not path:
        return []
    text = path.read_text(encoding="utf-8", errors="replace")
    if not gemini.is_gemini(text, path.name):
        return []
    # ASSUMPTION: the Details section of a Gemini note is a list of "**Topic**: paragraph" blocks (see gemini.parse).
    from . import names
    table, out = names.confirmed() if corrected else {}, []
    for d in gemini.parse(text, path.name)["details"]:
        if d["text"]:
            body = names.fix(d["text"], table)[0]
            out.append({"topic": names.fix(d["topic"], table)[0], "lead": _lead(body), "text": body, "stamps": d["timestamps"]})
    return out


def said(p, mid, stamps) -> list:
    """Only the minutes of the transcript the given timestamps point to, as spoken. [] if there is no transcript."""
    path = _note(p, mid)
    if not path:
        return []
    text = path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n")
    head = gemini.TRANSCRIPT_HEAD.search(text)
    if not head:
        return []
    parts = re.split(r"^### \*{0,2}(\d\d:\d\d:\d\d)\*{0,2}[^\n]*$", text[head.end():], flags=re.M)
    blocks, out, seen = list(zip(parts[1::2], parts[2::2])), [], set()
    for stamp in list(stamps)[:3]:
        at = max((i for i, (t, _) in enumerate(blocks) if t <= stamp), default=None)
        if at is None or at in seen:
            continue
        seen.add(at)
        lines = [gemini._plain(x) for x in blocks[at][1].split("\n") if x.strip() and not x.startswith("#")]
        out.append({"at": blocks[at][0], "text": "\n".join(lines)[:2500]})
    return out


def for_task(p, t):
    """The paragraph of the source meeting this task was discussed in, or None when no paragraph clearly matches."""
    mid = (t.get("source") or {}).get("meeting")
    if not mid:
        return None
    from .pipeline import tokens
    want = tokens(f"{t['title']} {t.get('description', '')}")
    best, score = None, 0
    for d in discussed(p, mid):
        s = len(want & tokens(d["topic"] + " " + d["text"])) + 2 * len(want & tokens(d["topic"]))
        if s > score:
            best, score = d, s
    # GUARD: a weak match would point a reader at the wrong discussion, which is worse than none.
    return best if best and score >= 3 and score >= 0.3 * len(want) else None
