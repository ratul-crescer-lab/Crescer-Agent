"""Folders on other servers, reached over SSH with a key that can only list and read (helper/readonly_ssh.py runs on the far side as that key's one allowed command).
Servers are named in config.json, never typed into the app:
  "servers": {"data-server": {"label": "Data server", "host": "data-server", "user": "agent", "key": "~/.ssh/handoff_readonly", "port": 22}}
The key file stays on this machine. The app never shows it, never sends it anywhere, and refuses hosts it does not already trust (no first-time guessing)."""
import base64, json, os, re, shutil, subprocess
from pathlib import Path

from . import core

NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,30}")
SAFE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}")


def servers() -> dict:
    out = {}
    for name, c in (core.config().get("servers") or {}).items():
        if NAME.fullmatch(name) and SAFE.fullmatch(str(c.get("host", ""))) and SAFE.fullmatch(str(c.get("user", ""))) and c.get("key"):
            out[name] = c
    return out


def get(name) -> dict:
    c = servers().get(name)
    if not c:
        raise ValueError("that server is not set up in config.json")
    return c


def key_path(c) -> Path:
    return Path(os.path.expanduser(str(c["key"])))


def status() -> list:
    """What the pickers show: each server, and whether this machine can use it yet."""
    have_ssh = bool(shutil.which("ssh"))
    return [{"id": n, "label": c.get("label") or n, "ready": have_ssh and key_path(c).is_file()} for n, c in servers().items()]


def _argv(c, command) -> list:
    return ["ssh", "-T", "-i", str(key_path(c)), "-p", str(int(c.get("port", 22))), "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=8",
            "-o", "ClearAllForwardings=yes", "-o", "ForwardAgent=no", "-o", "ServerAliveInterval=15", f"{c['user']}@{c['host']}", "--", command]


def _launch(c, command, timeout) -> subprocess.CompletedProcess:
    return subprocess.run(_argv(c, command), capture_output=True, timeout=timeout)


def _why(c, err: str) -> str:
    label = c.get("label") or c["host"]
    if "Permission denied" in err:
        return f"{label} did not accept the agent's key. The key has to be added there once"
    if "Host key verification failed" in err or "REMOTE HOST IDENTIFICATION" in err:
        return f"This server does not know {label} yet. Connect to it once by hand so its identity is saved, then try again"
    if "refused:" in err:
        return f"{label}: " + err.split("refused:", 1)[1].strip().splitlines()[0]
    if "timed out" in err or "No route" in err or "Could not resolve" in err or "Connection refused" in err:
        return f"{label} did not answer. Is it on and on the network?"
    return f"{label} could not be read: " + (err.strip().splitlines() or ["no reason given"])[-1][:140]


def call(name, verb, path="-", *extra, timeout=120):
    """Run one allowed question on the other server and return its answer (parsed JSON)."""
    c = get(name)
    if not key_path(c).is_file():
        raise ValueError(f"The key for {c.get('label') or name} is not on this machine yet")
    if not shutil.which("ssh"):
        raise ValueError("This machine has no ssh program")
    b64 = lambda s: base64.b64encode(s.encode("utf-8")).decode()
    command = " ".join([verb, b64(path) if path != "-" else "-", *extra])
    try:
        r = _launch(c, command, timeout)
    except subprocess.TimeoutExpired:
        raise ValueError(f"{c.get('label') or name} took too long to answer") from None
    if r.returncode:
        raise ValueError(_why(c, r.stderr.decode("utf-8", "replace")))
    try:
        return json.loads(r.stdout.decode("utf-8", "replace"))
    except ValueError:
        raise ValueError(f"{c.get('label') or name} answered in a way the app could not read. Is the key set to run readonly_ssh.py?") from None


def browse(name, path="") -> dict:
    """Folders inside a folder on that server, for the click-through picker. Same shape as the local picker."""
    if not path:
        rs = call(name, "dirs", "-")["roots"]
        return {"path": "", "parent": None, "files": 0, "host": get(name).get("label") or name, "dirs": [{"name": r, "path": r} for r in rs]}
    p = "/" + "/".join(x for x in str(path).strip().split("/") if x)
    if ".." in p.split("/"):
        raise ValueError("give the full path, without ..")
    d = call(name, "dirs", p)
    top = set(call(name, "dirs", "-")["roots"])
    up = "" if p in top else p.rsplit("/", 1)[0] or ""
    return {"path": p, "parent": up, "files": d["files"], "host": get(name).get("label") or name, "dirs": [{"name": x, "path": p.rstrip("/") + "/" + x} for x in d["dirs"]]}


def files(name, path) -> list:
    return [[str(r[0]), int(r[1]), int(r[2]), ""] for r in call(name, "files", path, timeout=600)]


def texts(name, path, rels) -> dict:
    """{path inside the folder: first 20,000 characters} for plain-text files, 400 at a time."""
    out = {}
    for i in range(0, len(rels), 400):
        out.update(call(name, "read", path, base64.b64encode(json.dumps(rels[i:i + 400]).encode()).decode(), timeout=300))
    return out
