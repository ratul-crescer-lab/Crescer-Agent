"""Shared paths, config, clearance levels and small helpers."""
import hashlib, json, os, re, secrets, threading
from datetime import datetime
from pathlib import Path

from .store import load_json

APP = Path(__file__).resolve().parent.parent
LOCK = threading.RLock()          # one writer at a time inside the server process
LEVELS = {"all": 0, "staff": 1, "leads": 2, "exec-only": 3}
LEVEL_LABEL = {"all": "Everyone", "staff": "Staff", "leads": "Leads and above", "exec-only": "C-suite only"}
TIERS = {"labeller": 0, "member": 1, "lead": 2, "c-suite": 3}
TIER_LABEL = {"c-suite": "C-suite", "lead": "Project lead", "member": "Team member", "labeller": "Labeller"}


def config():
    """config.json, with config.local.json on top. WHY: the local file holds what belongs to one machine (the model server's
    address on the private network) and is never committed, so the shared code carries no private addresses."""
    return load_json(APP / "config.json", {}) | load_json(APP / "config.local.json", {})


def data_dir() -> Path:
    """App-only state: settings, secrets, login key hashes, audit log, run state. Never inside the knowledge folder."""
    d = Path(os.environ.get("HANDOFF_DATA") or (APP / config()["sandbox_dir"])).resolve()
    d.mkdir(parents=True, exist_ok=True)
    return d


def root() -> Path:
    """The knowledge folder: the agent itself. Override with HANDOFF_ROOT (tests, a second copy)."""
    r = os.environ.get("HANDOFF_ROOT") or config().get("folder") or ".."
    return (APP / r).resolve() if not Path(r).is_absolute() else Path(r).resolve()


FOLDERS = ("meetings", "tasks", "knowledge/cards", "knowledge/topics", "bots", "people", "inbox", "notes", "decisions/drafts", "handoffs")


def vault() -> Path:
    v = root()
    for sub in FOLDERS:
        (v / sub).mkdir(parents=True, exist_ok=True)
    return v


def seed_samples() -> bool:
    return os.environ.get("HANDOFF_SEED_SAMPLES") == "1" or bool(config().get("seed_samples"))


def now_iso():
    return datetime.now().isoformat(timespec="seconds")


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "item"


def new_key() -> str:
    return secrets.token_urlsafe(18)


def hash_key(k: str) -> str:
    return hashlib.sha256(k.encode()).hexdigest()


def level_of(access: str) -> int:
    return LEVELS.get(access, LEVELS["exec-only"])   # unknown label is treated as most restricted


# ---- settings, secrets and audit (kept outside the vault: bots and the Ask flow can never read these) ----
def settings() -> dict:
    return load_json(data_dir() / "settings.json", {})


def save_settings(s: dict) -> None:
    from .store import save_json
    with LOCK:
        save_json(data_dir() / "settings.json", s)


def update_settings(fn) -> dict:
    with LOCK:
        s = settings()
        fn(s)
        save_settings(s)
        return s


def _secrets_dir() -> Path:
    d = data_dir() / "secrets"
    d.mkdir(exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def write_secret(name: str, obj: dict) -> None:
    """Secrets are written owner-only (0600), are never returned by the API and never placed in a prompt."""
    p = _secrets_dir() / (re.sub(r"[^a-z0-9-]", "", name) + ".json")
    fd = os.open(str(p) + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f)
    os.replace(str(p) + ".tmp", p)


def read_secret(name: str) -> dict:
    p = _secrets_dir() / (re.sub(r"[^a-z0-9-]", "", name) + ".json")
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def delete_secret(name: str) -> None:
    p = _secrets_dir() / (re.sub(r"[^a-z0-9-]", "", name) + ".json")
    if p.exists():
        p.unlink()


def has_secret(name: str) -> bool:
    return bool(read_secret(name))


def audit(who: str, action: str, detail: str = "") -> None:
    detail = re.sub(r"[\x00-\x1f]", " ", str(detail))                        # one event, one line
    with LOCK, open(data_dir() / "audit.log", "a", encoding="utf-8") as f:
        f.write(f"{now_iso()}\t{who}\t{action}\t{detail}\n")
    if action in LOGGED:
        log(LOGGED[action], " ".join([action] + ID.findall(detail)), who)


# ---- log.md: what happened, in the folder, in the same form people write by hand ----
LOGGED = {"decision.confirm": "decision", "decision.replace": "decision", "library.review": "library", "library.publish": "library", "library.undo": "undo", "undo": "undo", "tag.approve": "setup",
          "source.add": "setup", "source.remove": "setup", "source.paired": "setup", "drive.connect": "setup", "drive.disconnect": "setup",
          "engine.connect": "setup", "engine.disconnect": "setup", "agent.connect": "setup", "agent.disconnect": "setup",
          "channel.connect": "setup", "channel.disconnect": "setup",
          "note.add": "note", "note.change": "note", "note.delete": "note"}
ID = re.compile(r"\b(?:task-\d+|mtg-\d+|dr-\d+|D-\d+|src-\d+|note-\d+|lib-[0-9a-f]{6})")
LOG_HEAD = "# Log\n<!-- ## [YYYY-MM-DD] <type> | <description> | <author> -->\n"


def log(kind: str, text: str, who: str = "agent") -> None:
    """One line in log.md: ## [YYYY-MM-DD] type | what | who. WHY: ids only, never titles, because anyone who can open the
    folder can read log.md and a title can itself be restricted. Never fails the action that caused it."""
    from .store import append_line
    clean = re.sub(r"[\x00-\x1f|]", " ", str(text)).strip()[:200]
    f = root() / "log.md"
    try:
        with LOCK:
            lead = "\n" if f.exists() and f.stat().st_size and not f.read_bytes().endswith(b"\n") else ""
            append_line(f, f"{lead}## [{now_iso()[:10]}] {kind} | {clean} | {who}\n", LOG_HEAD)
    except OSError as e:
        print("log.md not written:", repr(e), flush=True)
