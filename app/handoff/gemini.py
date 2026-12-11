"""Reads a real Google Meet 'Notes by Gemini' export. No model, no network: the structure is already there.
A note has: invited people, Summary, Decisions (Aligned), Next steps as '- [ ] [Owner] Title: description',
and Details paragraphs with timestamps. The full transcript follows it and is never read here.
Spec: workflows/meeting-to-board/02-extract/CONTEXT.md"""
import re
from datetime import date

MAIL = re.compile(r"\[([^\]]+)\]\(mailto:([^)]+)\)")
TS_LINK = re.compile(r"\s*\(\[\d\d:\d\d:\d\d\]\([^)]*\)\)")
TRANSCRIPT_HEAD = re.compile(r"^## \*\*.*Transcript\*\*\s*$", re.M)
DUE_WORDS = re.compile(r"\b(today|tomorrow|this week|next week|this month|by (?:the )?end of (?:the )?(?:day|week|month)|(?:by|on|before) (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b", re.I)
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def is_gemini(text: str, name: str = "") -> bool:
    return "Notes by Gemini" in name or bool(re.search(r"^### \*\*Next steps\*\*", text, re.M) and re.search(r"^- \[[ x]\] \\\[", text, re.M))


def _plain(s: str) -> str:
    """Drop markdown bold and links, and the backslashes Google puts before brackets."""
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1), s)
    return re.sub(r"\\(.)", r"\1", s.replace("**", "")).strip()


def _section(body: str, title: str):
    m = re.search(rf"^### \*\*{title}\*\*\s*\n(.*?)(?=^### |\Z)", body, re.S | re.M)
    return m.group(1) if m else ""


def _date(name: str, body: str):
    m = re.search(r"(\d{4})_(\d\d)_(\d\d)", name)
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3])).isoformat()
        except ValueError:
            pass
    m = re.search(r"^([A-Z][a-z]{2})[a-z]* (\d{1,2}), (\d{4})\s*$", body, re.M)
    if m and m[1].lower() in MONTHS:
        try:
            return date(int(m[3]), MONTHS[m[1].lower()], int(m[2])).isoformat()
        except ValueError:
            pass
    return None


def parse(text: str, filename: str) -> dict:
    text = text.replace("\r\n", "\n")
    stem = re.sub(r"\.(md|txt)$", "", filename)
    tm = TRANSCRIPT_HEAD.search(text)
    body = text[:tm.start()] if tm else text
    title = re.sub(r"\s+-\s+\d{4}_\d\d_\d\d.*$", "", stem).strip() or stem
    inv = re.search(r"^Invited (.*)$", body, re.M)
    people = MAIL.findall(inv.group(1)) if inv else MAIL.findall(body.split("\n### ")[0])
    names = [n for n, _ in people]
    emails = {n: e for n, e in people}
    sm = _section(body, "Summary")
    summary = _plain(sm.strip().split("\n\n")[0]) if sm.strip() else ""
    if not summary:                                   # Quick-notes header carries the one-line summary
        qm = re.search(r"^\[.*?\]\(mailto:.*?\)\s*\n\n(.+)$", body, re.M)
        summary = _plain(qm.group(1)) if qm else ""
    decisions = []
    for t, d in re.findall(r"^\* \*\*(.+?)\*\*[ \t]*(.*)$", _section(body, "Decisions"), re.M):
        decisions.append({"title": _plain(t), "text": _plain(d), "quote": _plain(t + " " + d)})
    items = []
    nd = _date(filename, body)
    for chk, owner, ttl, desc in re.findall(r"^- \[( |x)\] \\\[([^\]]+?)\\\] ([^:\n]+): (.*)$", _section(body, "Next steps"), re.M):
        owner, desc = _plain(owner), _plain(desc)
        dw = DUE_WORDS.search(desc)
        from .extract import _due
        items.append({"owners": [owner], "title": ttl.strip(), "text": desc, "due": _due(dw.group(0), nd) if dw else None,
                      "due_text": dw.group(0).lower() if dw else "", "hint": "done" if chk == "x" else None,
                      "quote": f"[{owner}] {ttl.strip()}: {desc}", "section": "items"})
    det = re.search(r"^### \*\*Details\*\*\s*\n(.*?)(?=^\*You should review|\Z)", body, re.S | re.M)
    details = []
    if det:
        for para in [p.strip() for p in det.group(1).split("\n---\n") if p.strip()]:
            head, _, rest = para.partition("**: ")
            stamps = re.findall(r"\[(\d\d:\d\d:\d\d)\]", rest)
            details.append({"topic": _plain(head), "text": _plain(TS_LINK.sub("", rest)), "timestamps": stamps})
    tl = re.search(r"\[Transcript\]\(([^)]+)\)", body)
    return {"title": title, "date": _date(filename, body), "attendees": names, "attendee_emails": emails, "summary": summary[:600],
            "items": items, "decisions": decisions, "details": details, "transcript_link": tl.group(1) if tl else "",
            "format": "gemini", "notes_chars": len(body), "transcript_chars": len(text) - len(body)}
