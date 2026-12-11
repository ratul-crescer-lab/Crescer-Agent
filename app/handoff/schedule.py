"""Schedule specs, modelled on Hermes cron: 'every 30m', 'every weekday 9am', 5-field cron, or a one-shot ISO time."""
import re
from datetime import datetime, timedelta

DOW = {"sun": 0, "mon": 1, "tue": 2, "wed": 3, "thu": 4, "fri": 5, "sat": 6}
DAYNAMES = {"sunday": 0, "monday": 1, "tuesday": 2, "wednesday": 3, "thursday": 4, "friday": 5, "saturday": 6}


def _field(text, lo, hi, names=None):
    out = set()
    for part in text.split(","):
        step = 1
        if "/" in part:
            part, s = part.split("/", 1)
            step = int(s)
        if part in ("*", ""):
            a, b = lo, hi
        elif "-" in part:
            a, b = (_val(x, names) for x in part.split("-", 1))
        else:
            a = _val(part, names)
            b = hi if step != 1 else a
        if a < lo or b > hi or a > b or step < 1:
            raise ValueError(f"bad cron field {text!r}")
        out.update(range(a, b + 1, step))
    return out


def _val(x, names):
    x = x.strip().lower()
    return names[x[:3]] if names and x[:3] in names else int(x)


def parse_cron(expr):
    f = expr.split()
    if len(f) != 5:
        raise ValueError("cron needs 5 fields: minute hour day-of-month month day-of-week")
    dow = _field(f[4], 0, 7, DOW)
    return {"min": _field(f[0], 0, 59), "hour": _field(f[1], 0, 23), "dom": _field(f[2], 1, 31), "mon": _field(f[3], 1, 12),
            "dow": {0 if d == 7 else d for d in dow}, "dom_star": f[2] == "*", "dow_star": f[4] == "*"}


def _time(text):
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*(am|pm)?", text.strip().lower())
    if not m:
        raise ValueError(f"cannot read time {text!r}")
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == "pm" and h < 12: h += 12
    if ap == "am" and h == 12: h = 0
    if h > 23 or mi > 59: raise ValueError("time out of range")
    return h, mi


def normalise(spec: str) -> dict:
    """Return {'kind': 'interval'|'cron'|'once', ...} or raise ValueError."""
    s = " ".join(spec.strip().split())
    low = s.lower()
    m = re.fullmatch(r"every (\d+)\s*(m|min|minutes?|h|hours?|d|days?)", low)
    if m:
        n, u = int(m.group(1)), m.group(2)[0]
        secs = n * {"m": 60, "h": 3600, "d": 86400}[u]
        if secs < 60: raise ValueError("minimum interval is 1 minute")
        return {"kind": "interval", "seconds": secs}
    m = re.fullmatch(r"every (day|weekday|weekdays|" + "|".join(DAYNAMES) + r")(?: at)? (.+)", low)
    if m:
        h, mi = _time(m.group(2))
        d = m.group(1)
        dow = "*" if d == "day" else "1-5" if d.startswith("weekday") else str(DAYNAMES[d])
        return {"kind": "cron", "cron": f"{mi} {h} * * {dow}"}
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?", s):
        return {"kind": "once", "at": datetime.fromisoformat(s.replace(" ", "T")).isoformat(timespec="seconds")}
    parse_cron(s)
    return {"kind": "cron", "cron": s}


def next_run(spec: str, after: datetime):
    n = normalise(spec)
    if n["kind"] == "interval":
        return after + timedelta(seconds=n["seconds"])
    if n["kind"] == "once":
        at = datetime.fromisoformat(n["at"])
        return at if at > after else None
    c = parse_cron(n["cron"])
    day = after.replace(hour=0, minute=0, second=0, microsecond=0)
    for _ in range(800):
        dom_ok, dow_ok = day.day in c["dom"], ((day.weekday() + 1) % 7) in c["dow"]
        match = (dom_ok or dow_ok) if (not c["dom_star"] and not c["dow_star"]) else (dom_ok and dow_ok)
        if day.month in c["mon"] and match:
            for h in sorted(c["hour"]):
                for mi in sorted(c["min"]):
                    cand = day.replace(hour=h, minute=mi)
                    if cand > after:
                        return cand
        day += timedelta(days=1)
    return None


def describe(spec: str) -> str:
    n = normalise(spec)
    if n["kind"] == "interval":
        s = n["seconds"]
        num, unit = (s // 86400, "day") if s % 86400 == 0 else (s // 3600, "hour") if s % 3600 == 0 else (s // 60, "minute")
        return f"Every {unit}" if num == 1 else f"Every {num} {unit}s"
    if n["kind"] == "once":
        return "Once at " + n["at"].replace("T", " ")
    mi, h, dom, mon, dow = n["cron"].split()
    if dom == "*" and mon == "*" and mi.isdigit() and h.isdigit():
        t = f"{int(h) % 12 or 12}:{int(mi):02d} {'AM' if int(h) < 12 else 'PM'}"
        if dow == "*": return f"Every day at {t}"
        if dow == "1-5": return f"Weekdays at {t}"
        if dow in "0123456": return f"Every {next(k for k, v in DAYNAMES.items() if v == int(dow)).capitalize()} at {t}"
    return "Cron " + n["cron"]
