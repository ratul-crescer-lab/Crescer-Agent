"""Team roster, tiers, login keys and permissions."""
import hmac

from . import core
from .store import dump_md, load_json, load_md, save_json

# What each tier may do. Edit here to change company policy.
CAN = {
    "c-suite":  {"manage_people", "manage_bots", "create_task_any", "update_task_any", "delete", "add_meeting", "add_record", "ask", "run_bot", "see_all_tasks", "add_note", "brief"},
    "lead":     {"create_task_down", "update_task_down", "add_meeting", "add_record", "ask", "run_bot", "see_all_tasks", "add_note"},
    "member":   {"create_task_self", "ask", "run_bot", "see_all_tasks", "add_note"},
    "labeller": set(),
}


ROSTER = ("id", "name", "tier", "title", "email", "projects", "active", "aliases", "added_by", "added")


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
    return {k: p[k] for k in ("id", "name", "tier", "title", "email", "active", "projects", "aliases") if k in p}


def authenticate(key: str):
    if not key:
        return None
    h = core.hash_key(key)
    for p in load():
        if p.get("active", True) and hmac.compare_digest(p.get("key_hash", ""), h):
            return p
    return None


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
    return key


def update(by, pid, fields):
    if not can(by, "manage_people"):
        raise PermissionError("only the C-suite can edit people")
    people = load()
    p = next((x for x in people if x["id"] == pid), None)
    if not p:
        raise KeyError(pid)
    if p["tier"] == "c-suite" and fields.get("active") is False and sum(1 for x in people if x["tier"] == "c-suite" and x.get("active", True)) <= 1:
        raise ValueError("cannot switch off the last C-suite member")
    for k in ("name", "tier", "title", "email", "active", "projects", "aliases"):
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
