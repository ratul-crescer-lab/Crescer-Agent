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


def adopt_file(tmp: Path, path: Path) -> None:
    """Move a finished temporary file into place (uploads), remembered for Undo like any other write."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _note_before(path)
    os.replace(tmp, path)
    _note_after(path)


def write_atomic(path: Path, text: str) -> None:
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


def dump_md(path: Path, front: dict, body: str = "") -> None:
    lines = ["---"] + [f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in front.items()] + ["---", "", body.strip(), ""]
    write_atomic(path, "\n".join(lines))


def load_md(path: Path):
    text = Path(path).read_text(encoding="utf-8")
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return {}, text
    front = {}
    for line in m.group(1).splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        v = v.strip()
        try:
            front[k.strip()] = json.loads(v)
        except ValueError:
            front[k.strip()] = v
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
