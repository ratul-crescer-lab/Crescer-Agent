"""Rules people can read and change, kept in the folder's md files. Code reads them here so a rule changes by editing text.
A setting is a `- key: value` line. A table is the pipe table under a `## Heading`."""
import re

from . import core
from .store import write_atomic


def _read(rel) -> str:
    f = core.vault() / rel
    return f.read_text(encoding="utf-8").replace("\r\n", "\n") if f.exists() else ""


def setting(rel, key, default=""):
    m = re.search(rf"^- {re.escape(key)}:[ \t]*(.*)$", _read(rel), re.M)
    return m.group(1).strip() if m and m.group(1).strip() else default


def number(rel, key, default: int) -> int:
    try:
        return max(1, int(setting(rel, key, default)))
    except ValueError:
        return default


def set_setting(rel, key, value):
    with core.LOCK:
        text, line = _read(rel), f"- {key}: {value}"
        new, n = re.subn(rf"^- {re.escape(key)}:.*$", lambda m: line, text, count=1, flags=re.M)
        write_atomic(core.vault() / rel, new if n else text.rstrip("\n") + f"\n\n## Settings\n\n{line}\n")


def _span(text, heading):
    """(lines, header row index, one past the last row) of the table under a heading, or None."""
    lines = text.split("\n")
    at = next((i for i, x in enumerate(lines) if x.strip().lower() == f"## {heading}".lower()), None)
    if at is None:
        return None
    i = at + 1
    while i < len(lines) and not lines[i].startswith("|"):
        if lines[i].startswith("## "):
            return None
        i += 1
    j = i + 2                                                  # skip the header and the dashes
    while j < len(lines) and lines[j].startswith("|"):
        j += 1
    return lines, i, j


def table(rel, heading) -> list:
    found = _span(_read(rel), heading)
    if not found:
        return []
    lines, i, j = found
    head = [c.strip() for c in lines[i].strip("|").split("|")]
    return [dict(zip(head, [c.strip() for c in x.strip("|").split("|")])) for x in lines[i + 2:j]]


def write_table(rel, heading, rows):
    with core.LOCK:
        text = _read(rel)
        found = _span(text, heading)
        if not found:
            raise ValueError(f"{rel} has no table under '{heading}'")
        lines, i, j = found
        head = [c.strip() for c in lines[i].strip("|").split("|")]
        cell = lambda v: " ".join(str(v or "").split()).replace("|", "/")          # GUARD: a value cannot add rows or columns
        lines[i + 2:j] = ["| " + " | ".join(cell(r.get(h, "")) for h in head) + " |" for r in rows]
        write_atomic(core.vault() / rel, "\n".join(lines))
