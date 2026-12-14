"""Rule-based extractor for Gemini-style meeting notes. Offline: no model call, nothing leaves the machine."""
import re
from datetime import date, timedelta

H_ITEMS = re.compile(r"^(suggested\s+)?(next steps|action items)\s*:?$", re.I)
H_STATUS = re.compile(r"^(status updates?|follow[- ]?ups?)\s*:?$", re.I)
H_SUMMARY = re.compile(r"^summary\s*:?$", re.I)
BULLET = re.compile(r"^\s*[-*•]\s+(.*\S)\s*$")
OWNER_BRACKET = re.compile(r"^\[([^\]]+)\]\s*(.*)$")
STATUS_TAIL = re.compile(r"\s*\((done|completed|blocked|in progress|dropped)\)\s*$", re.I)
STATUS_LEAD = re.compile(r"^(finished|completed|done)\b", re.I)
STATUS_MAP = {"done": "done", "completed": "done", "blocked": "blocked", "in progress": "in-progress", "dropped": "dropped"}
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]


def _due(text, meeting_date):
    m = re.search(r"\b(?:by|due)\s+(\d{4}-\d{2}-\d{2})", text, re.I)
    if m:
        return m.group(1)
    m = re.search(r"\b(?:by|on|before)\s+(" + "|".join(WEEKDAYS) + r")\b", text, re.I)
    if m and meeting_date:
        target = WEEKDAYS.index(m.group(1).lower())
        base = date.fromisoformat(meeting_date)
        delta = (target - base.weekday()) % 7 or 7
        return (base + timedelta(days=delta)).isoformat()
    return None


def _heading(raw) -> str:
    """A line without the markdown a Google Doc export adds around headings and bold labels."""
    return re.sub(r"^#{1,6}\s+|\*\*", "", raw.strip()).strip()


def is_note(text: str, filename: str) -> bool:
    """True only for a real meeting note: a Gemini export, or a plain note that says who attended and has a "Next steps",
    "Action items" or "Status updates" section with at least one bullet. A title alone, or a heading alone, is not enough."""
    from . import gemini
    if gemini.is_gemini(text, filename):
        return True
    # GUARD: connected folders hold design notes, configs and code with "title:" lines; none of those may become meetings
    attendees, section = False, False
    for raw in text.lstrip("\ufeff").splitlines():
        line = _heading(raw)
        if re.match(r"attendees\s*:\s*[A-Z]", line, re.I):
            attendees = True
        elif H_ITEMS.match(line) or H_STATUS.match(line):
            section = True
        elif section and BULLET.match(raw):
            if attendees:
                return True
        elif line and section:
            section = False
    return False


def parse_note(text: str, filename: str) -> dict:
    from . import gemini
    if gemini.is_gemini(text, filename):
        return gemini.parse(text, filename)
    return _parse_plain(text, filename)


def _parse_plain(text: str, filename: str) -> dict:
    meta = {"title": filename, "date": None, "attendees": []}
    section, summary, items = None, [], []
    for raw in text.splitlines():
        line = _heading(raw)
        if not line:
            continue
        mm = re.match(r"^(title|date|attendees)\s*:\s*(.+)$", line, re.I)
        if mm and section is None:
            k, v = mm.group(1).lower(), mm.group(2).strip()
            meta[k] = [x.strip() for x in v.split(",") if x.strip()] if k == "attendees" else v
            continue
        if H_SUMMARY.match(line):
            section = "summary"; continue
        if H_ITEMS.match(line):
            section = "items"; continue
        if H_STATUS.match(line):
            section = "status"; continue
        b = BULLET.match(raw)
        if section in ("items", "status") and b:
            body = b.group(1)
            owners, rest = [], body
            om = OWNER_BRACKET.match(body)
            if om:
                owners = [o.strip() for o in om.group(1).split(",") if o.strip()]
                rest = om.group(2)
            else:
                om = re.match(r"^([A-Z][a-z]+):\s+(.*)$", body)
                if om:
                    owners, rest = [om.group(1)], om.group(2)
            hint = None
            sm = STATUS_TAIL.search(rest)
            if sm:
                hint = STATUS_MAP[sm.group(1).lower()]
                rest = STATUS_TAIL.sub("", rest)
            elif STATUS_LEAD.match(rest):
                hint = "done"
            elif section == "status":
                hint = "in-progress"
            items.append({"owners": owners, "text": rest.strip(), "due": None, "_rest": rest,
                          "hint": hint, "quote": body, "section": section})
        elif section == "summary":
            summary.append(line)
    try:
        date.fromisoformat(meta["date"] or "")
    except ValueError:
        meta["date_invalid"] = meta["date"]
        meta["date"] = None
    meta["summary"] = " ".join(summary)[:400]
    for it in items:
        it["due"] = _due(it.pop("_rest"), meta["date"])
    meta["items"] = items
    meta.update(decisions=[], details=[], attendee_emails={}, transcript_link="", format="plain")
    return meta
