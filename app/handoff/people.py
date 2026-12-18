"""Team roster, tiers, login keys, personal passwords and permissions."""
import hashlib
import hmac
import re
import secrets
import time
from datetime import datetime, timedelta

from . import core
from .store import dump_md, load_json, load_md, save_json

# What each tier may do. Edit here to change company policy.
CAN = {
    "c-suite":  {"manage_people", "manage_bots", "create_task_any", "update_task_any", "delete", "add_meeting", "add_record", "ask", "run_bot", "see_all_tasks", "add_note", "brief"},
    "lead":     {"create_task_down", "update_task_down", "add_meeting", "add_record", "ask", "run_bot", "see_all_tasks", "add_note"},
    "member":   {"create_task_self", "ask", "run_bot", "see_all_tasks", "add_note"},
    "labeller": set(),
}


ROSTER = ("id", "name", "tier", "title", "email", "projects", "active", "aliases", "timezone", "added_by", "added")
ZONE = re.compile(r"[A-Za-z]+(?:/[A-Za-z0-9_+-]+){1,2}|UTC")      # an IANA name such as Asia/Kolkata


def _dir():
    return core.vault() / "people"


def _auth_path():
    return core.data_dir() / "auth.json"      # login key hashes live with the app, never in the folder


def load():
    """Roster from people/<id>.md (readable by any agent) joined with login hashes from the app's own data."""
    auth = load_json(_auth_path(), {})
    out = []
    for f in sorted(_dir().glob("*.md")):
        if f.name in ("INDEX.md", "README.md", "people.md"):
            continue
        fm, _ = load_md(f)
        if fm.get("id"):
            fm.setdefault("aliases", [])
            fm["key_hash"] = auth.get(fm["id"], "")
            out.append(fm)
    return out


def save(people):
    auth = {}
    for p in people:
        if p.get("key_hash"):
            auth[p["id"]] = p["key_hash"]
        front = {k: p.get(k, [] if k in ("projects", "aliases") else "") for k in ROSTER}
        front["active"] = p.get("active", True)
        f = _dir() / f"{p['id']}.md"
        if f.exists() and load_md(f)[0] == front:
            continue                              # unchanged: leave the file (and its history) alone
        dump_md(f, front, f"{p['name']}. Roster entry. Login keys are held by the app, not here.")
    save_json(_auth_path(), auth)
    from . import indexes
    indexes.rebuild("people")


def get(pid):
    return next((p for p in load() if p["id"] == pid), None)


def public(p):
    return {k: p[k] for k in ("id", "name", "tier", "title", "email", "active", "projects", "aliases", "timezone") if k in p}


def authenticate(key: str):
    """A login key (as handed out), or a session from signing in with a name and password."""
    if not key:
        return None
    h = core.hash_key(key)
    for p in load():
        if p.get("active", True) and hmac.compare_digest(p.get("key_hash", ""), h):
            return p
    if key.startswith("s-"):
        s = load_json(_sess_path(), {}).get(h)
        if s and s["until"] > core.now_iso():
            p = get(s["pid"])
            if p and p.get("active", True):
                return p
    return None


# ---- personal passwords ----
# WHY: a password is stored only as a salted, slow hash in the app's data (never in the folder). Nobody can read it back, the C-suite included.
PW_MIN, PW_ROUNDS, SESSION_DAYS = 10, 240_000, 30
_fails = {}


def _pw_path():
    return core.data_dir() / "passwords.json"


def _sess_path():
    return core.data_dir() / "sessions.json"


def _pw_hash(pw: str) -> str:
    salt = secrets.token_hex(16)
    return f"pbkdf2${PW_ROUNDS}${salt}${hashlib.pbkdf2_hmac('sha256', pw.encode(), bytes.fromhex(salt), PW_ROUNDS).hex()}"


def _pw_ok(pw: str, stored: str) -> bool:
    try:
        _, rounds, salt, digest = stored.split("$")
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(salt), int(rounds)).hex(), digest)
    except (ValueError, AttributeError):
        return False


def has_password(pid) -> bool:
    return pid in load_json(_pw_path(), {})


def _find(who: str):
    w = " ".join(str(who).split()).casefold()
    for p in load():
        if p.get("active", True) and w and w in {p["id"].casefold(), p["name"].casefold(), p["name"].split()[0].casefold(), str(p.get("email") or "").casefold()}:
            return p
    return None


def _new_session(pid) -> str:
    token, now = "s-" + core.new_key(), core.now_iso()
    with core.LOCK:
        s = {h: v for h, v in load_json(_sess_path(), {}).items() if v["until"] > now}
        s[core.hash_key(token)] = {"pid": pid, "until": (datetime.now() + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")}
        save_json(_sess_path(), s)
    return token


def _end_sessions(pid) -> None:
    with core.LOCK:
        save_json(_sess_path(), {h: v for h, v in load_json(_sess_path(), {}).items() if v["pid"] != pid})


def end_session(token: str) -> None:
    with core.LOCK:
        s = load_json(_sess_path(), {})
        if s.pop(core.hash_key(token or ""), None):
            save_json(_sess_path(), s)


def login(who: str, secret: str) -> str:
    """Name (or email) and password. Someone who has not set a password yet signs in with their key the same way."""
    p, now = _find(who), time.time()
    tag = p["id"] if p else " ".join(str(who).split()).casefold()
    count, until = _fails.get(tag, (0, 0))
    if until > now:                                            # GUARD: guessing is slowed down after repeated misses
        raise PermissionError("too many attempts; wait ten minutes and try again")
    stored = load_json(_pw_path(), {}).get(p["id"], {}).get("hash") if p else None
    ok = bool(p and secret) and (_pw_ok(secret, stored) if stored else hmac.compare_digest(p.get("key_hash") or "-", core.hash_key(secret)))
    if not ok:
        count += 1
        _fails[tag] = (count, now + 600 if count >= 8 else 0)
        raise ValueError("That name and password were not accepted.")
    _fails.pop(tag, None)
    return _new_session(p["id"])


def set_password(by, current: str, new: str) -> str:
    """The person's own choice. Their handed-out key stops working and every other device is signed out."""
    if len(new or "") < PW_MIN:
        raise ValueError(f"use at least {PW_MIN} characters")
    if new.casefold() in {by["id"].casefold(), by["name"].casefold(), by["name"].split()[0].casefold()}:
        raise ValueError("choose something other than your name")
    with core.LOCK:
        pws = load_json(_pw_path(), {})
        if by["id"] in pws and not _pw_ok(current or "", pws[by["id"]]["hash"]):
            raise ValueError("your current password is not right")
        pws[by["id"]] = {"hash": _pw_hash(new), "set": core.now_iso()}
        save_json(_pw_path(), pws)
        people = load()
        next(p for p in people if p["id"] == by["id"])["key_hash"] = ""
        save(people)
    _end_sessions(by["id"])
    core.audit(by["id"], "people.password", "changed")         # the audit line says that it changed, never what to
    return _new_session(by["id"])


def clearance(p) -> int:
    return core.TIERS[p["tier"]]      # labeller 0, member 1, lead 2, c-suite 3


def can(p, action) -> bool:
    return action in CAN.get(p["tier"], set())


def add(by, name, tier, title="", email="", projects=None):
    if not can(by, "manage_people"):
        raise PermissionError("only the C-suite can add people")
    if tier not in core.TIERS:
        raise ValueError("unknown tier")
    people = load()
    pid = core.slug(name)
    if any(p["id"] == pid for p in people):
        raise ValueError(f"{name} already exists")
    key = core.new_key()
    people.append({"id": pid, "name": name, "tier": tier, "title": title, "email": email, "projects": projects or [],
                   "active": True, "key_hash": core.hash_key(key), "added_by": by["id"], "added": core.now_iso()})
    save(people)
    return pid, key


def reset_key(by, pid):
    if not can(by, "manage_people"):
        raise PermissionError("only the C-suite can reset keys")
    people = load()
    p = next((x for x in people if x["id"] == pid), None)
    if not p:
        raise KeyError(pid)
    key = core.new_key()
    p["key_hash"] = core.hash_key(key)
    save(people)
    with core.LOCK:                                            # a lost password: the new key replaces it, and old sign-ins end
        pws = load_json(_pw_path(), {})
        if pws.pop(pid, None):
            save_json(_pw_path(), pws)
    _end_sessions(pid)
    return key


def update(by, pid, fields):
    own_zone = pid == by["id"] and set(fields) == {"timezone"}                 # anyone may set their own time zone
    if not can(by, "manage_people") and not own_zone:
        raise PermissionError("only the C-suite can edit people")
    if "timezone" in fields and fields["timezone"] and not (isinstance(fields["timezone"], str) and ZONE.fullmatch(fields["timezone"])):
        raise ValueError("choose a time zone such as Asia/Kolkata")
    people = load()
    p = next((x for x in people if x["id"] == pid), None)
    if not p:
        raise KeyError(pid)
    if p["tier"] == "c-suite" and fields.get("active") is False and sum(1 for x in people if x["tier"] == "c-suite" and x.get("active", True)) <= 1:
        raise ValueError("cannot switch off the last C-suite member")
    for k in ("name", "tier", "title", "email", "active", "projects", "aliases", "timezone"):
        if k in fields:
            if k == "tier" and fields[k] not in core.TIERS:
                raise ValueError("unknown tier")
            p[k] = fields[k]
    save(people)
    return public(p)


def bootstrap():
    """First start: create the founding roster and write each person's key once to a private file."""
    if load():
        return None
    seed = [("Geoff", "c-suite", "Top executive"), ("Hemanth", "c-suite", "Top executive"),
            ("Pratyaksh", "lead", "Handles big projects"), ("Siddharth", "lead", "Handles big projects"),
            ("Ratul", "member", ""), ("Sachin", "member", "")]
    people, lines = [], []
    for name, tier, title in seed:
        key = core.new_key()
        people.append({"id": core.slug(name), "name": name, "tier": tier, "title": title, "email": "", "projects": [], "active": True,
                       "key_hash": core.hash_key(key), "added_by": "bootstrap", "added": core.now_iso()})
        lines.append(f"{name:10} {tier:9} {key}")
    save(people)
    f = core.data_dir() / "bootstrap-keys.txt"
    import os
    fd = os.open(f, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        fh.write("Login keys. Hand each person their own line, then delete this file.\n" + "\n".join(lines) + "\n")
    return f
