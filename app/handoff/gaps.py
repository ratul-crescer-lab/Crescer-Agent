"""The gap engine: gap-engine/gaps.md, what the company knows it does not have filed. Plays the part the Work Engine's gaps.md plays.

Chat reads the open gaps that match a question, so it says "we already know this is missing" instead of guessing.
Chat writes a gap when a question finds nothing filed. People close a gap by editing its status in the file (open -> closed).
One line per gap:  - G-0001 | open | 2026-12-14 | chat | owner: unassigned | <what is missing>"""
import re

from . import core, people as pp, search
from .store import append_line

HEAD = "# Gaps\nKnown unknowns. One entry each: what, where discovered, owner, status.\nClose one by changing `open` to `closed` on its line.\n\n"
PREFIX = "Nothing filed answers: "
LINE = re.compile(r"^- (G-\d{4}) \| (\w+) \| (\d{4}-\d\d-\d\d) \| ([^|]*) \| owner: ([^|]*) \| (.*)$")


def _file():
    return core.root() / "gap-engine" / "gaps.md"


def all_gaps() -> list:
    try:
        text = _file().read_text(encoding="utf-8")
    except OSError:
        return []
    return [{"id": m[1], "status": m[2], "date": m[3], "found": m[4].strip(), "owner": m[5].strip(), "what": m[6].strip()}
            for m in map(LINE.match, text.splitlines()) if m]


def _about(g) -> set:
    return set(search.words(g["what"].removeprefix(PREFIX)))


def _near(a: set, b: set) -> bool:
    return bool(a and b) and len(a & b) >= max(1, (min(len(a), len(b)) + 1) // 2)


def matching(text) -> list:
    """Open gaps on the same subject as this text."""
    q = set(search.words(text))
    return [g for g in all_gaps() if g["status"] == "open" and _near(q, _about(g))]


def record(by, question, found="chat"):
    """Add a gap for a question nothing filed could answer. Returns the gap, the open one it repeats, or None if not recorded."""
    words = set(search.words(question))
    if len(words) < 2:
        return None
    # GUARD: gaps.md is a staff-level file anyone can open. A lead's or the C-suite's question may itself be restricted, so it is not written down
    if pp.clearance(by) > core.LEVELS["staff"]:
        return None
    same = next((g for g in all_gaps() if g["status"] == "open" and _near(words, _about(g))), None)
    if same:
        return same
    what = " ".join(str(question).split()).replace("|", "/")[:240]
    with core.LOCK:
        n = max((int(g["id"][2:]) for g in all_gaps()), default=0) + 1
        gid = f"G-{n:04d}"
        f = _file()
        lead = "\n" if f.exists() and f.stat().st_size and not f.read_bytes().endswith(b"\n") else ""
        append_line(f, f"{lead}- {gid} | open | {core.now_iso()[:10]} | {found} | owner: unassigned | {PREFIX}{what}\n", HEAD)
    core.log("gap", f"{gid} recorded (from {found})", by["id"])
    return {"id": gid, "status": "open", "what": what, "new": True}
