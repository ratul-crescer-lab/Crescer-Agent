"""Data the agent can see. Five ways in, one result:
  upload    a file handed over in the app. Kept in inbox/, read once, filed as a card (a meeting note becomes tasks and decision drafts).
  host      a folder on the machine the app runs on. Read in place, never changed. Checked again every half hour.
  browser   a folder on someone's own computer, chosen in the browser. Documents are read; large data is only listed (name, size, date).
  computer  a folder on another server, listed by a small read-only helper (helper/connect.py).
  ssh       a folder on a named server (Wall-e), reached over SSH with a key that can only list and read (remote.py, helper/readonly_ssh.py).
  drive     Google Drive folders shared with the agent's Google address (drive.py).
Every folder gets one card in knowledge/cards/, so any agent opening this folder knows it exists and where it is.
The full file list is app data (it can always be rebuilt), and file names in it are searchable."""
import json, os, re, secrets, shutil, socket, threading, time
from collections import Counter
from datetime import datetime
from pathlib import Path

from . import catalog, core, directory, files, indexes, ingest, people as pp, remote, tags
from .extract import is_note
from .store import adopt_file, dump_md, file_hash, load_json, load_md, next_id, save_json, write_atomic

KINDS = {"host": "Folder on this server", "browser": "Folder from a person's computer", "computer": "Folder on another server", "ssh": "Folder on another server", "drive": "Google Drive"}
MAX_FILES, MAX_DOCS, REFRESH = 200_000, 400, 1800
DENY_POSIX = ("/etc", "/proc", "/sys", "/dev", "/run", "/boot", "/root", "/var", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/lib32", "/snap", "/opt", "/tmp", "/lost+found")
DENY_WIN = {"windows", "program files", "program files (x86)", "programdata", "$recycle.bin", "system volume information", "recovery", "perflogs"}
_codes, _guard = {}, threading.Lock()


# ---- the list of connected folders ----
def _file():
    return core.data_dir() / "sources.json"


def load() -> dict:
    return load_json(_file(), {})


def _save(sid, **kw) -> dict:
    with core.LOCK:
        s = load()
        s[sid] = {**s.get(sid, {}), **kw}
        save_json(_file(), s)
        return s[sid]


def _listing_file(sid, what="files"):
    return core.data_dir() / "sources" / f"{sid}.{what}.json"


def listing(sid) -> list:
    """[[relative path, size, modified time, link or ""], ...]"""
    return load_json(_listing_file(sid), [])


def texts(sid) -> dict:
    """{relative path: {"m": modified, "t": text}} for the documents that could be read."""
    return load_json(_listing_file(sid, "text"), {})


def visible(p, s) -> bool:
    return core.level_of(s.get("access", "exec-only")) <= pp.clearance(p) and p["tier"] != "labeller"


def public(s) -> dict:
    keys = ("id", "name", "kind", "server", "host", "path", "access", "notes_access", "project", "topics", "files", "bytes", "types", "latest", "checked", "problem", "added_by", "added", "card", "readable", "notes")
    return {k: s.get(k) for k in keys} | {"kind_label": KINDS.get(s["kind"], s["kind"]), "size": files.size(s.get("bytes") or 0)}


def list_for(p) -> list:
    return [public(s) for s in load().values() if visible(p, s)]


def get_for(p, sid) -> dict:
    s = load().get(sid)
    if not s or not visible(p, s):
        raise KeyError(sid)
    return s


def new_id() -> str:
    return "src-" + str(1 + max([int(k[4:]) for k in load()] + [0]))


def check_level(by, access) -> str:
    if access not in core.LEVELS or core.level_of(access) > pp.clearance(by):
        raise PermissionError("you cannot choose a level above your own")
    return access


def _need_exec(by):
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can connect folders")


# ---- files handed over in the app ----
def _known_file():
    return core.data_dir() / "known-files.json"


def _remember(digest, item):
    with core.LOCK:
        k = load_json(_known_file(), {})
        k[digest] = item
        save_json(_known_file(), k)


def add_file(by, name, tmp: Path, access="staff", project="") -> dict:
    """File one uploaded document. Returns what happened, in words and ids. The original is kept as dropped."""
    if not pp.can(by, "add_record"):
        raise PermissionError("only project leads and the C-suite can add files. Ask one of them to add it")
    check_level(by, access)
    tags.check_project(project)
    name = files.clean_name(name)
    if files.is_private_name(name):
        raise ValueError(f"{name} looks like a key or password file, so it was not kept")
    digest = file_hash(tmp)
    hit = load_json(_known_file(), {}).get(digest)
    if hit:
        from . import search
        it = search.item(by, hit)
        if it:
            return {"name": name, "id": hit, "title": it["title"], "kind": it["kind"], "already": True, "text": f"Already here as {hit}"}
    box = core.vault() / "inbox"
    dst, n = box / name, 1
    while dst.exists() or dst.name.lower() in ingest.SKIP:
        n += 1
        stem, dot, e = name.rpartition(".")
        dst = box / (f"{stem} ({n}).{e}" if dot else f"{name} ({n})")
    adopt_file(tmp, dst)
    text, problem = files.read_text(dst)
    if files.ext(name) in ("md", "txt") and is_note(text, name):
        r = ingest.run_once(floors={dst.name: access}, only={dst.name})          # a person uploaded it: read it now, bot on or off
        m = next((x for x in r["meetings"] if _links(x["meeting"], dst.name)), None)
        if m:
            _remember(digest, m["meeting"])
            return {"name": name, "id": m["meeting"], "title": m["title"], "kind": "meeting", "text": note_report(m), "created": m["created"],
                    "decisions": m["decisions"], "restricted": m["restricted"]}
        if r["failed"]:
            problem = "it looked like a meeting note but could not be read as one"
    fm = file_card(by, name, f"inbox/{dst.name}", dst.stat().st_size, text, problem, access, project)
    _remember(digest, fm["id"])
    out = {"name": name, "id": fm["id"], "title": fm["title"], "kind": "card", "restricted": fm["access"] == "exec-only" and access != "exec-only",
           "text": "Filed" + (f" under {', '.join(fm['topics'])}" if fm["topics"] else "") + (f". {problem[:1].upper() + problem[1:]}" if problem else "")}
    if "Notes by Gemini" in name or "Notes by Gemini" in text[:3000]:
        out["text"] += ". This looks like a Gemini meeting note. To get its tasks and decisions, download it from Google Docs as Markdown (.md) and add that"
    if out["restricted"]:
        out["text"] += ". It mentions sensitive words, so only the C-suite can see it"
    return out


def _links(mid, fname) -> bool:
    f = core.vault() / "meetings" / f"{mid}.md"
    return f.exists() and load_md(f)[0].get("notes_link") == "inbox/" + fname


def note_report(m) -> str:
    many = lambda n, w: f"{n} {w}{'s' * (n != 1)}"
    bits = [many(len(m["created"]), "new task")] + ([f"{len(m['updated'])} updated"] if m["updated"] else []) + ([many(len(m["decisions"]), "decision") + " to confirm"] if m["decisions"] else [])
    return "Meeting filed: " + ", ".join(bits) + (". It mentions sensitive words, so only the C-suite can see it" if m["restricted"] else "")


def file_card(by, name, where, size, text, problem, access, project="") -> dict:
    """One card for one document: what it is, where the original is, and how it starts."""
    blob = name + " " + text[:20000]
    if access != "exec-only" and any(re.search(r"\b" + re.escape(k), blob, re.I) for k in core.config().get("restricted_keywords", [])):
        access = "exec-only"
    e = files.ext(name)
    plain = " ".join(re.sub(r"[#*_|`>\\]", " ", text).split())
    typ = "dataset" if e in files.DATA or e in ("csv", "xlsx") else "code" if e in ("py", "js", "ts", "cpp", "sh", "ipynb", "sql") else "doc"
    d = core.vault() / "knowledge" / "cards"
    with core.LOCK:
        rid = next_id(catalog.TYPES[typ], d)
        fm = {"id": rid, "title": name, "type": typ, "location": {"kind": "vault", "host": None, "path": where}, "owner": by["id"], "date": core.now_iso()[:10],
              "project": project or tags.suggest_project(blob), "topics": tags.suggest_topics(blob), "related": [],
              "summary": (plain[:220] + ("..." if len(plain) > 220 else "")) or f"{files.size(size)} {e or 'file'}. {problem[:1].upper() + problem[1:]}.", "access": access,
              "confidence": "medium", "last_verified": core.now_iso()[:10], "added_by": by["id"]}
        dump_md(d / f"{rid}.md", fm, "## How it starts\n\n" + re.sub(r"^#", r"\\#", text[:1500], flags=re.M) if text else "")
    if text:
        save_json(core.data_dir() / "text" / f"{rid}.json", {"t": text})
    if not fm["topics"]:
        tags.add_unfiled(rid, name if core.level_of(access) <= 1 else "(restricted item)", "No approved topic matched. Which topic?")
    indexes.rebuild("cards"); indexes.rebuild("topics")
    return fm


def card_text(rid) -> str:
    return load_json(core.data_dir() / "text" / f"{rid}.json", {}).get("t", "")


# ---- folders on this machine ----
def _denied(p: Path) -> bool:
    data = core.data_dir()
    if p == data or data in p.parents:
        return True
    if os.name == "nt":
        return len(p.parts) > 1 and p.parts[1].lower() in DENY_WIN
    return any(str(p) == d or str(p).startswith(d + "/") for d in DENY_POSIX)


def _roots() -> list:
    """Where browsing may go. HANDOFF_BROWSE or "browse_roots" in config.json narrows it; otherwise the whole machine except system folders."""
    conf = [x for x in os.environ.get("HANDOFF_BROWSE", "").split(os.pathsep) if x] or core.config().get("browse_roots") or []
    if conf:
        return [Path(os.path.expanduser(x)).resolve() for x in conf]
    if os.name == "nt":
        return [Path(f"{c}:/") for c in "CDEFGHIJ" if os.path.exists(f"{c}:/")]
    return [Path("/")]


def _inside(p: Path, r: Path) -> bool:
    return p == r or r in p.parents


def _allowed(path) -> Path:
    p = Path(os.path.expanduser(str(path).strip().strip("\"'")))
    if not p.is_absolute():
        raise ValueError("give the full path, for example /data/surveys")
    p = p.resolve()                                                # links are followed first, then checked, so a link cannot lead outside
    if not any(_inside(p, r) for r in _roots()):
        raise ValueError("that folder is outside what the agent may read")
    if _denied(p) or any(files.is_private_name(x) for x in p.parts[1:]):
        raise ValueError("that is a system, hidden or private folder, so the agent does not read it")
    return p


def _dirs(p: Path) -> list:
    try:
        with os.scandir(p) as it:
            ds = [Path(e.path) for e in it if e.is_dir(follow_symlinks=False) and not files.is_private_name(e.name)]
    except OSError:
        return []
    return sorted((d for d in ds if not _denied(d)), key=lambda d: d.name.lower())[:500]


def browse(by, path="", server="") -> dict:
    """Folders inside a folder, for the click-through picker. Names only. server: a name from config.json to look on that server instead of here."""
    _need_exec(by)
    if server and server != "here":
        return remote.browse(server, path)
    roots = _roots()
    if not path:
        home = Path.home()
        tops = [home] if any(_inside(home, r) for r in roots) else []
        for r in roots:
            tops += _dirs(r) if str(r) == "/" else [r]
        return {"path": "", "parent": None, "files": 0, "host": this_host(),
                "dirs": [{"name": f"Home ({home.name})" if d == home else str(d), "path": str(d)} for d in dict.fromkeys(tops)]}
    p = _allowed(path)
    if not p.is_dir():
        raise ValueError("there is no folder at that path")
    try:
        with os.scandir(p) as it:
            n = sum(1 for e in it if e.is_file(follow_symlinks=False) and not files.is_private_name(e.name))
    except OSError:
        raise ValueError("the app is not allowed to open that folder on this machine")
    up = "" if p in roots or str(p.parent) == "/" else str(p.parent)
    return {"path": str(p), "parent": up, "dirs": [{"name": d.name, "path": str(d)} for d in _dirs(p)], "files": n, "host": this_host()}


def _walk(root: Path) -> list:
    out = []
    for dp, dn, fn in os.walk(root, followlinks=False):
        here = Path(dp)
        dn[:] = sorted(d for d in dn if not files.is_private_name(d) and d not in ("node_modules", "__pycache__") and not (here / d).is_symlink() and not _denied(here / d))
        for f in sorted(fn):
            full = here / f
            try:
                if files.is_private_name(f) or full.is_symlink():
                    continue
                st = full.stat()
            except OSError:
                continue
            out.append([full.relative_to(root).as_posix(), st.st_size, int(st.st_mtime), ""])
            if len(out) >= MAX_FILES:
                return out
    return out


def this_host() -> str:
    return core.config().get("host_name") or socket.gethostname()


def check_host_path(by, path) -> Path:
    """Everything that can be refused about a folder, checked before anyone is asked to confirm it."""
    _need_exec(by)
    p = _allowed(path)
    if not p.is_dir():
        raise ValueError("there is no folder at that path on " + this_host())
    if len(p.parts) <= 1:
        raise ValueError("choose a folder inside it, not the whole machine")
    if any(_inside(p, mine) or _inside(mine, p) for mine in (core.root(), core.data_dir())):   # GUARD: a connected folder never overlaps where the agent writes
        raise ValueError("that is the agent's own folder")
    if any(s["kind"] == "host" and Path(s["path"]) == p for s in load().values()):
        raise ValueError("that folder is already connected")
    return p


def add_host(by, path, name="", access="exec-only", notes_access="staff", project="", notes=True) -> dict:
    """Connect a folder on this machine. Nothing in it is copied, moved or changed."""
    p = check_host_path(by, path)
    check_level(by, access); check_level(by, notes_access); tags.check_project(project)
    with core.LOCK:
        sid = new_id()
        _save(sid, id=sid, kind="host", name=(name or p.name).strip()[:80], host=this_host(), path=str(p), access=access, notes_access=notes_access, project=project or "",
              notes=bool(notes), added_by=by["id"], added=core.now_iso())
    core.audit(by["id"], "source.add", f"{sid} host {p}")
    return public(refresh(sid))


def places(by) -> list:
    """Where a folder can be mounted from, for the pickers: this machine, each server set up for SSH, and Google Drive (shown by the page, which knows its state)."""
    return [{"id": "here", "label": this_host(), "ready": True}] + remote.status()


def add_ssh(by, server, path, name="", access="exec-only", notes_access="staff", project="", notes=True) -> dict:
    """Connect a folder on a named server. Nothing is copied there or changed; the server's own helper decides what may be looked at."""
    _need_exec(by)
    c = remote.get(server)
    check_level(by, access); check_level(by, notes_access); tags.check_project(project)
    path = "/" + "/".join(x for x in str(path).strip().split("/") if x)
    if path == "/" or ".." in path.split("/"):
        raise ValueError("choose a folder inside it, not the whole machine")
    remote.call(server, "dirs", path)                                   # the far side confirms it exists and may be shared
    if any(s["kind"] == "ssh" and s.get("server") == server and s["path"] == path for s in load().values()):
        raise ValueError("that folder is already connected")
    label = c.get("label") or server
    with core.LOCK:
        sid = new_id()
        _save(sid, id=sid, kind="ssh", server=server, name=(name or f"{path.rstrip('/').split('/')[-1]} on {label}").strip()[:80], host=label, path=path, access=access,
              notes_access=notes_access, project=project or "", notes=bool(notes), added_by=by["id"], added=core.now_iso())
    core.audit(by["id"], "source.add", f"{sid} ssh {server}:{path}")
    return public(refresh(sid))


def refresh_ssh(sid) -> dict:
    s = load()[sid]
    try:
        rows = remote.files(s["server"], s["path"])
        old, new = texts(sid), {}
        plain = sorted((r for r in rows if files.ext(r[0]) in ("txt", "md", "csv", "json") and r[1] <= 25_000_000), key=lambda r: -r[2])[:MAX_DOCS]
        need = [r[0] for r in plain if not (r[0] in old and old[r[0]]["m"] == r[2])]
        got = remote.texts(s["server"], s["path"], need) if need else {}
        for rel, size, mt, _ in plain:
            if rel in got and got[rel].strip():
                new[rel] = {"m": mt, "t": got[rel]}
            elif rel in old and old[rel]["m"] == mt:
                new[rel] = old[rel]
    except ValueError as e:
        return _save(sid, problem=str(e)[:200], checked=core.now_iso())
    fresh = [r for r, v in new.items() if r not in old or old[r]["m"] != v["m"]]
    store(sid, rows, new)
    if s.get("notes"):
        collect_notes(sid, {r: new[r]["t"] for r in fresh if files.ext(r) in ("md", "txt")})
    return load()[sid]


def refresh(sid) -> dict:
    """Look at a folder again: file list, readable documents, new meeting notes, and its card."""
    s = load()[sid]
    if s["kind"] == "drive":
        from . import drive
        return drive.refresh(sid)
    if s["kind"] == "ssh":
        return refresh_ssh(sid)
    if s["kind"] != "host":
        return s
    root = Path(s["path"])
    if not root.is_dir():
        return _save(sid, problem="the folder is not there any more", checked=core.now_iso())
    rows = _walk(root)
    old, new = texts(sid), {}
    docs = sorted((r for r in rows if files.ext(r[0]) in files.DOCS | {"las", "csv"} and r[1] <= 25_000_000), key=lambda r: -r[2])[:MAX_DOCS]
    for rel, size, mt, _ in docs:
        if rel in old and old[rel]["m"] == mt:
            new[rel] = old[rel]
            continue
        t, _why = files.read_text(root / rel, 20_000)
        if t:
            new[rel] = {"m": mt, "t": t}
    fresh = [r for r, v in new.items() if r not in old or old[r]["m"] != v["m"]]
    store(sid, rows, new)
    if s.get("notes"):
        collect_notes(sid, {r: (root / r).read_text(encoding="utf-8", errors="replace") for r in fresh if files.ext(r) in ("md", "txt")})
    return load()[sid]


def collect_notes(sid, found: dict, floor="", meta=None):
    """New meeting notes in a connected folder are copied to inbox/ and go through the normal meeting workflow. found: {path: text}"""
    s, floors = load()[sid], {}
    seen = dict(s.get("note_files") or {})                          # path in the folder -> name in inbox/, so an edited note updates its meeting
    for rel, text in found.items():
        nm = files.clean_name(rel)
        if not is_note(text, nm):
            continue
        box = core.vault() / "inbox"
        if rel not in seen and (box / nm).exists():
            if (box / nm).read_text(encoding="utf-8", errors="replace") == text:
                continue
            nm = f"{sid} {nm}"
        nm = seen.setdefault(rel, nm)
        write_atomic(box / nm, text)
        floors[nm] = floor or s.get("notes_access", "staff")
    _save(sid, note_files=seen)
    if not floors:
        return None
    from . import bots
    if not bots.ingest_on():                                        # GUARD: meeting-notes bot is off, so the notes wait in inbox/ until it is on
        ingest.hold(floors, meta)
        return None
    r = ingest.run_once(floors=floors, meta=meta)
    bots.notes_found(r, (meta or {}).get("series") or s.get("name") or s.get("host") or "a connected folder")
    return r


def store(sid, rows, text=None, problem="") -> dict:
    """Save a file list and write the folder's card."""
    rows = [r for r in rows if not files.is_private_name(r[0].split("/")[-1])][:MAX_FILES]
    save_json(_listing_file(sid), rows)
    if text is not None:
        save_json(_listing_file(sid, "text"), text)
    types = Counter(files.ext(r[0]) or "other" for r in rows)
    newest = max((r[2] for r in rows), default=0)
    s = _save(sid, files=len(rows), bytes=sum(r[1] for r in rows), types=types.most_common(6), readable=len(texts(sid)), checked=core.now_iso(), problem=problem,
              latest=datetime.fromtimestamp(newest).date().isoformat() if newest else "")
    top = Counter(r[0].split("/")[0] + "/" for r in rows if "/" in r[0])
    lines = [f"- `{k}` {v:,} files" for k, v in top.most_common(40)] + [f"- `{r[0]}`" for r in [r for r in rows if "/" not in r[0]][:40]]
    d = core.vault() / "knowledge" / "cards"
    with core.LOCK:
        f = d / f"{s['card']}.md" if s.get("card") else None
        if f and f.exists():
            fm = load_md(f)[0]
        else:
            rid = next_id("dst", d)
            f = d / f"{rid}.md"
            fm = {"id": rid, "title": "", "type": "dataset", "location": {}, "owner": s["added_by"], "date": core.now_iso()[:10], "project": "", "related": [], "confidence": "high",
                  "added_by": s["added_by"], "topics": tags.suggest_topics(re.sub(r"[/\\_-]", " ", s["name"] + " " + s["path"] + " " + " ".join(top))), "source_id": sid}
            s = _save(sid, card=rid, topics=fm["topics"])
        fm.update(title=s["name"], location={"kind": {"drive": "gdrive", "browser": "computer"}.get(s["kind"], "server"), "host": s.get("host"), "path": s["path"]},
                  project=s.get("project", ""), access=s["access"], last_verified=core.now_iso()[:10],
                  summary=f"{len(rows):,} files, {files.size(s['bytes'])} ({', '.join(f'.{k} x{v:,}' for k, v in types.most_common(4))})" + (f"; newest {s['latest']}" if newest else ""))
        dump_md(f, fm, "## What is inside\n\n" + "\n".join(lines) + f"\n\nEvery sub-folder and the kinds of file in it: wiki/locations/{sid}.md")
    directory.rebuild(s, rows)
    indexes.rebuild("cards"); indexes.rebuild("topics")
    return s


def update(by, sid, d) -> dict:
    _need_exec(by)
    s, kw = get_for(by, sid), {}
    if (d.get("name") or "").strip():
        kw["name"] = d["name"].strip()[:80]
    for k in ("access", "notes_access"):
        if k in d:
            kw[k] = check_level(by, d[k])
    if "project" in d:
        kw["project"] = tags.check_project(d["project"])
    if "notes" in d:
        kw["notes"] = bool(d["notes"])
    s = _save(sid, **kw)
    core.audit(by["id"], "source.update", f"{sid} {json.dumps(kw)}")
    f = core.vault() / "knowledge" / "cards" / f"{s.get('card')}.md"
    if f.exists():
        fm, body = load_md(f)
        fm.update(title=s["name"], access=s["access"], project=s.get("project", ""))
        dump_md(f, fm, body)
        indexes.rebuild("cards"); indexes.rebuild("topics")
    return public(s)


def remove(by, sid) -> None:
    """Disconnect: the agent forgets the folder. The folder itself is not touched."""
    _need_exec(by)
    s = get_for(by, sid)
    with core.LOCK:
        rest = load()
        rest.pop(sid)
        save_json(_file(), rest)
        for what in ("files", "text"):
            _listing_file(sid, what).unlink(missing_ok=True)
        (core.vault() / "knowledge" / "cards" / f"{s.get('card')}.md").unlink(missing_ok=True)
    directory.forget(sid)
    indexes.rebuild("cards"); indexes.rebuild("topics")
    core.audit(by["id"], "source.remove", sid)


def read_file(p, sid, rel, limit=12_000) -> dict:
    """The text of one file in a connected folder. Only files in the saved list can be opened, so a made-up path opens nothing."""
    s = get_for(p, sid)
    row = next((r for r in listing(sid) if r[0] == rel), None)
    if not row:
        raise KeyError(f"{sid}:{rel}")
    meta = {"id": f"{sid}:{rel}", "kind": "file", "title": rel.split("/")[-1], "where": f"{s.get('host') or ''} {s['path'].rstrip('/')}/{rel}".strip(), "size": files.size(row[1]),
            "date": datetime.fromtimestamp(row[2]).date().isoformat() if row[2] else "", "link": row[3], "source": s["name"], "access": s["access"]}
    if s["kind"] == "host":
        root = Path(s["path"]).resolve()
        full = (root / rel).resolve()
        if root not in full.parents:
            raise KeyError(rel)
        text, why = files.read_text(full, limit)
    elif s["kind"] == "drive":
        from . import drive
        text, why = drive.read(sid, rel, limit)
    elif s["kind"] == "ssh":
        text = texts(sid).get(rel, {}).get("t", "")[:limit]
        why = "" if text else f"only its name, size and date are known here. The file itself is on {s.get('host')}"
    else:
        text = texts(sid).get(rel, {}).get("t", "")[:limit]
        why = "" if text else f"only its name, size and date are known here. The file itself is on {s.get('host') or 'that computer'}"
    return meta | {"text": text, "problem": why}


def original(p, iid):
    """The file itself, for downloading: an uploaded document, a meeting note, or a file in a connected folder on this machine. None if we do not hold it."""
    from . import search
    iid = str(iid)
    if iid.startswith("src-") and ":" in iid:
        sid, rel = iid.split(":", 1)
        try:
            s = get_for(p, sid)
        except KeyError:
            return None
        if s["kind"] != "host" or not any(r[0] == rel for r in listing(sid)):
            return None
        base = Path(s["path"]).resolve()
    else:
        it = search.item(p, iid)
        raw = (it or {}).get("raw") or {}
        loc = raw.get("location") or {}
        rel = it["where"] if it and it["kind"] == "meeting" else loc.get("path", "") if loc.get("kind") == "vault" else ""
        if not str(rel).startswith("inbox/"):
            return None
        base, rel = (core.vault() / "inbox").resolve(), rel[6:]
    full = (base / rel).resolve()
    return full if base in full.parents and full.is_file() else None


def refresh_due() -> list:
    """Called by the scheduler: look again at folders on this machine and at Drive, every half hour."""
    done, now = [], datetime.now()
    for sid, s in load().items():
        if s["kind"] in ("host", "drive", "ssh") and s.get("checked") and (now - datetime.fromisoformat(s["checked"])).total_seconds() >= REFRESH:
            try:
                refresh(sid)
                done.append(sid)
            except Exception as e:  # noqa: BLE001 - one bad folder must not stop the rest
                _save(sid, problem=str(e)[:160], checked=core.now_iso())
    return done


# ---- a folder on someone's own computer, picked in the browser ----
def _rows(raw) -> list:
    out = []
    for r in (raw or [])[:MAX_FILES]:
        rel = re.sub(r"[\x00-\x1f]", "", str(r[0]).replace("\\", "/").strip("/"))[:400]
        if rel and ".." not in rel.split("/") and not any(files.is_private_name(x) for x in rel.split("/")):
            out.append([rel, max(0, int(r[1] or 0)), max(0, min(int(r[2] or 0), 4102444800)), ""])
    return out


def add_browser(by, d) -> dict:
    """The browser sends the list of names, sizes and dates. Documents follow one by one through add_browser_doc."""
    if not pp.can(by, "add_record"):
        raise PermissionError("only project leads and the C-suite can add folders")
    access, name = check_level(by, d.get("access", "staff")), files.clean_name(d.get("name") or "Folder")
    rows = _rows(d.get("files"))
    if not rows:
        raise ValueError("that folder is empty")
    with core.LOCK:
        old = next((s for s in load().values() if s["kind"] == "browser" and s["added_by"] == by["id"] and s["name"] == name), None)
        sid = old["id"] if old else new_id()
        _save(sid, id=sid, kind="browser", name=name, host=f"{by['name']}'s computer", path=name, access=access, notes_access=access, project=tags.check_project(d.get("project", "")),
              notes=True, added_by=by["id"], added=core.now_iso())
    core.audit(by["id"], "source.add", f"{sid} browser {name}")
    return public(store(sid, rows, texts(sid)))


def add_browser_doc(by, sid, rel, tmp: Path) -> dict:
    """One document from that folder: its text is kept so it can be searched and read. The file itself is not."""
    s = get_for(by, sid)
    if s["kind"] != "browser" or s["added_by"] != by["id"] or not any(r[0] == rel for r in listing(sid)):
        raise KeyError(sid)
    named = tmp.with_name(secrets.token_hex(4) + "-" + files.clean_name(rel))
    shutil.move(tmp, named)
    try:
        text, why = files.read_text(named)
    finally:
        named.unlink(missing_ok=True)
    if not text:
        return {"ok": False, "why": why}
    with core.LOCK:
        t = texts(sid)
        t[rel] = {"m": 0, "t": text[:20_000]}
        save_json(_listing_file(sid, "text"), t)
        _save(sid, readable=len(t))
    r = collect_notes(sid, {rel: text}) if files.ext(rel) in ("md", "txt") else None
    return {"ok": True, "note": bool(r and r["meetings"])}


# ---- a folder on another server: a one-time code, then a key that can do one thing (send that folder's file list) ----
def pair_start(by, access="exec-only", name="") -> dict:
    _need_exec(by)
    check_level(by, access)
    code = "-".join(secrets.token_hex(2) for _ in range(3))
    with _guard:
        for k in [k for k, v in _codes.items() if v["until"] < time.time()]:
            _codes.pop(k)
        _codes[code] = {"by": by["id"], "access": access, "name": name.strip()[:80], "until": time.time() + 900}
    core.audit(by["id"], "source.pair-code", "valid 15 minutes")
    return {"code": code, "minutes": 15}


def pair_claim(code, host, path) -> dict:
    with _guard:
        c = _codes.pop(str(code), None)
    if not c or c["until"] < time.time():
        raise PermissionError("that code has expired or was already used. Make a new one on the Add data page")
    host, path = re.sub(r"[^\w .-]", "", str(host))[:60] or "another server", re.sub(r"[\x00-\x1f]", "", str(path))[:300]
    key = core.new_key()
    with core.LOCK:
        sid = next((s["id"] for s in load().values() if s["kind"] == "computer" and s["host"] == host and s["path"] == path), None) or new_id()
        _save(sid, id=sid, kind="computer", name=c["name"] or f"{path.rstrip('/').split('/')[-1]} on {host}", host=host, path=path, access=c["access"], notes_access=c["access"],
              project="", notes=False, added_by=c["by"], added=core.now_iso(), key_hash=core.hash_key(key))
    core.audit(c["by"], "source.paired", f"{sid} {host}:{path}")
    return {"source": sid, "key": key}


def push(key, d) -> dict:
    h = core.hash_key(key or "")
    s = next((s for s in load().values() if s.get("key_hash") and secrets.compare_digest(s["key_hash"], h)), None)
    if not s:
        raise PermissionError("this helper is not connected any more")
    return {"ok": True, "files": store(s["id"], _rows(d.get("files")))["files"]}
