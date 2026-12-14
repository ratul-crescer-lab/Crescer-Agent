"""Plain-file storage: markdown with JSON-valued frontmatter (valid YAML), atomic writes, lock, and a change recorder for Undo."""
import hashlib, json, os, re, tempfile, threading, time
from contextlib import contextmanager
from pathlib import Path

_rec = threading.local()


@contextmanager
def recording():
    """Collects every file this thread writes while the block runs: {path: {"before": text or None, "after": hash}}. Undo uses it."""
    outer, _rec.files = getattr(_rec, "files", None), {}
    try:
        yield _rec.files
    finally:
        _rec.files = outer


def _note_before(path: Path) -> None:
    files = getattr(_rec, "files", None)
    if files is not None and str(path) not in files:
        files[str(path)] = {"before": Path(path).read_text(encoding="utf-8") if Path(path).exists() else None, "after": ""}


def _note_after(path: Path) -> None:
    files = getattr(_rec, "files", None)
    if files is not None and str(path) in files:
        files[str(path)]["after"] = file_hash(path)


def file_hash(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def guard_write(path) -> Path:
    """GUARD: the agent writes only inside its own folder (HANDOFF_ROOT) and its own data folder (HANDOFF_DATA).
    Connected folders, servers (Ninja, Wall-e) and Google Drive are read, never written: any write that lands
    anywhere else is refused here, whatever asked for it (a bot, the chat, an outside agent, a bug)."""
    from . import core                                       # core imports store, so this import waits until it is needed
    p = Path(os.path.abspath(path))
    for home in (core.root(), core.data_dir()):
        h = Path(os.path.abspath(home))
        if p == h or h in p.parents:
            return p
    raise PermissionError(f"refused to write {p.name}: the agent only writes inside its own folder")


def adopt_file(tmp: Path, path: Path) -> None:
    """Move a finished temporary file into place (uploads), remembered for Undo like any other write."""
    guard_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _note_before(path)
    os.replace(tmp, path)
    _note_after(path)


def append_line(path: Path, text: str, head: str = "") -> None:
    """Add to the end of a log-style file (log.md, runs.md). The head is written first when the file is new."""
    guard_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    new = not path.exists()
    with open(path, "a", encoding="utf-8", newline="\n") as out:
        out.write((head if new else "") + text)


def write_atomic(path: Path, text: str) -> None:
    guard_write(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    _note_before(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.replace(tmp, path)
        _note_after(path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


FRONT = re.compile(r"^---\n(.*?)\n---\n?(.*)$", re.S)
KEY = re.compile(r"^([A-Za-z0-9_][\w.-]*)\s*:(.*)$")


def _read(path) -> str:
    return Path(path).read_text(encoding="utf-8").lstrip("﻿")      # a BOM (Windows editors) must not hide the frontmatter


def _groups(head: str) -> list:
    """Frontmatter split into (key, lines). Lines under a key (indented, '- item', comments) belong to it; lines before any key get None."""
    out = []
    for line in head.split("\n"):
        m = KEY.match(line)
        if m:
            out.append((m.group(1), [line]))
        elif out:
            out[-1][1].append(line)
        else:
            out.append((None, [line]))
    return out


def _unquote(s: str) -> str:
    s = s.strip()
    return s[1:-1] if len(s) > 1 and s[0] == s[-1] and s[0] in "'\"" else s


def _value(lines: list):
    """The value of one key. JSON first (what the app writes), then the plain YAML people type by hand:
    a flow list [a, b], a block list of '- a' lines, or a bare word."""
    v = lines[0].split(":", 1)[1].strip()
    if v:
        try:
            return json.loads(v)
        except ValueError:
            if v.startswith("[") and v.endswith("]"):
                return [_unquote(x) for x in v[1:-1].split(",") if x.strip()]
            return _unquote(v)
    items = [_unquote(x.strip()[2:]) for x in lines[1:] if x.strip().startswith("- ")]
    return items if items else ""


def dump_md(path: Path, front: dict, body: str = "") -> None:
    """Write a markdown file with frontmatter. WHY: people edit these files by hand, so a key whose value did not change keeps
    its original line(s) exactly as typed (YAML lists, comments, quoting); only changed or new keys are written, as JSON.
    A file whose text would not change is not written at all."""
    head, old_text = [], None
    if Path(path).exists():
        old_text = _read(path)
        m = FRONT.match(old_text)
        used = set()
        for key, lines in _groups(m.group(1)) if m else []:
            if key is None:
                head += lines
            elif key in front and key not in used:
                used.add(key)
                head += lines if _value(lines) == front[key] else [f"{key}: {json.dumps(front[key], ensure_ascii=False)}"]
        head += [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in front.items() if k not in used]
    else:
        head = [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in front.items()]
    text = "\n".join(["---"] + head + ["---", "", body.strip(), ""])
    if text != old_text:
        write_atomic(path, text)


def load_md(path: Path):
    text = _read(path)
    m = FRONT.match(text)
    if not m:
        return {}, text
    front = {}
    for key, lines in _groups(m.group(1)):
        if key is not None and key not in front:
            front[key] = _value(lines)
    return front, m.group(2).strip()


def next_id(prefix: str, folder: Path) -> str:
    n = 0
    for p in folder.glob(f"{prefix}-*.md"):
        try:
            n = max(n, int(p.stem.split("-")[1]))
        except (IndexError, ValueError):
            pass
    return f"{prefix}-{n + 1:04d}"


def load_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def save_json(path: Path, obj) -> None:
    write_atomic(path, json.dumps(obj, indent=2, ensure_ascii=False))


@contextmanager
def run_lock(path: Path, stale_seconds: int = 1800):
    """Single-run lock so two ticks never overlap. Stale locks are reclaimed."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and time.time() - path.stat().st_mtime > stale_seconds:
        path.unlink()
    try:
        fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        yield False
        return
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        yield True
    finally:
        try:
            path.unlink()
        except OSError:
            pass
