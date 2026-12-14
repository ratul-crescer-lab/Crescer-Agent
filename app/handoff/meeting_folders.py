"""Meeting folders: one Google Drive folder per meeting (Iris, Bhumi, ...), set up by the C-suite once Drive is connected.
Kept apart from connected data folders: only real meeting notes are taken from them, each is filed under the folder's meeting name,
and the account-wide Drive reader leaves those files alone, so the meetings do not mix. Read-only, like all of Drive."""
import re

from . import core, drive, files, indexes, people as pp, sources, tags
from .extract import is_note
from .net import NetError
from .store import dump_md, load_json, load_md, save_json

LINK = re.compile(r"(?:/folders/|[?&]id=)([\w-]{10,})")
TEXT = ("md", "txt")
DEPTH, MAX_NEW = 5, 60


def _file():
    return core.data_dir() / "meeting-folders.json"


def load() -> dict:
    return load_json(_file(), {})


def _save(fid, **kw) -> None:
    with core.LOCK:
        every = load()
        if fid in every or "name" in kw:
            every[fid] = every.get(fid, {}) | kw
            save_json(_file(), every)


def _public(fid, f) -> dict:
    return {"id": fid} | {k: f.get(k) for k in ("name", "folder", "folder_name", "access", "checked", "problem", "notes", "skipped", "project")}


def list_for(by) -> dict:
    d = drive.status(by)
    return {"folders": [_public(i, f) for i, f in load().items() if core.level_of(f["access"]) <= pp.clearance(by)],
            "ready": d["ready"], "email": d["email"], "mode": d["mode"], "can_set_up": d["can_set_up"]}


def _need_exec(by):
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can set up meeting folders")


def _get(tok, url):
    return drive.request(url, headers={"Authorization": "Bearer " + tok}, hosts=drive.HOSTS, timeout=60)


def _resolve(tok, text) -> tuple:
    """(folder id, folder name) from a Drive folder link, its id, or a path of folder names such as Meetings/Iris."""
    text = text.strip()
    m = LINK.search(text)
    fid = m.group(1) if m else (text if re.fullmatch(r"[\w-]{20,}", text) else "")
    if fid:
        got = _get(tok, f"{drive.API}/{fid}?supportsAllDrives=true&fields=id,name,mimeType")
        if got.get("mimeType") != drive.FOLDER:
            raise ValueError("that link is not a folder the signed-in account can see")
        return fid, got["name"]
    parts = [p.strip() for p in text.split("/") if p.strip()]
    hits, name = [], ""
    for n, part in enumerate(parts):
        q = "name = '{}' and mimeType = '{}' and trashed=false".format(part.replace("\\", "\\\\").replace("'", "\\'"), drive.FOLDER)
        found = drive._list(tok, q)
        hits = [x for x in found if n == 0 or set(x.get("parents", [])) & set(hits)]
        if not hits:
            raise ValueError(f"the signed-in account cannot see a folder called “{part}”. Paste the folder's link instead")
        name, hits = hits[0]["name"], [x["id"] for x in hits]
    if len(hits) != 1:
        raise ValueError("several folders have that name. Paste the folder's link instead")
    return hits[0], name


def add(by, d) -> dict:
    _need_exec(by)
    name = " ".join(str(d.get("name") or "").split())[:60]
    where = str(d.get("folder") or "").strip()[:500]
    if not name or not where:
        raise ValueError("give the meeting a name and the folder's link")
    access = sources.check_level(by, d.get("access", "staff"))
    key = drive._key()
    if not key or not drive._source():
        raise ValueError("connect Google Drive first, on the Add data page")
    try:
        folder_id, folder_name = _resolve(drive._token(key), where)
    except NetError as e:
        raise ValueError(f"Google says: {e}. Check the link, and that {key['client_email']} can open the folder")
    every = load()
    if any(f["folder_id"] == folder_id for f in every.values()):
        raise ValueError("that folder is already set up")
    fid = "mf-" + core.new_key()[:8]
    project = core.slug(name) if core.slug(name) in tags.approved_projects() else ""
    _save(fid, name=name, folder=where, folder_id=folder_id, folder_name=folder_name, access=access, project=project,
          added_by=by["id"], added=core.now_iso(), seen={}, notes=0, skipped=0, problem="", checked="")
    core.audit(by["id"], "meeting-folder.add", f"{name} {folder_id}")
    core.log("setup", f"meeting folder {fid} added", by["id"])
    check(by, fid)
    return _public(fid, load()[fid])


def remove(by, fid) -> None:
    """Stop reading the folder. Meetings and tasks already filed from it stay."""
    _need_exec(by)
    with core.LOCK:
        every = load()
        if fid not in every:
            raise KeyError(fid)
        every.pop(fid)
        save_json(_file(), every)
    core.audit(by["id"], "meeting-folder.remove", fid)
    core.log("setup", f"meeting folder {fid} removed", by["id"])


def check(by, fid) -> dict:
    if not pp.can(by, "add_meeting"):
        raise PermissionError("only project leads and the C-suite can check a meeting folder")
    f = load().get(fid)
    if not f or core.level_of(f["access"]) > pp.clearance(by):
        raise KeyError(fid)
    key, src = drive._key(), drive._source()
    try:
        if not key or not src:
            raise NetError("Google Drive is not connected")
        _read(src["id"], drive._token(key), fid)
    except NetError as e:
        _save(fid, problem=str(e)[:160], checked=core.now_iso())
    return _public(fid, load()[fid])


def _listing(tok, folder_id) -> list:
    out, todo = [], [(folder_id, 0)]
    while todo and len(out) < drive.MAX_ITEMS:
        here, depth = todo.pop(0)
        for i in drive._list(tok, f"'{here}' in parents and trashed=false"):
            if i["mimeType"] == drive.FOLDER:
                if depth < DEPTH:
                    todo.append((i["id"], depth + 1))
            elif i["mimeType"] == "application/vnd.google-apps.document" or files.ext(i["name"]) in TEXT:
                out.append(i)
    return out


def _free(names, stem, meeting, iid) -> str:
    """An inbox name no other note has. Weekly notes often share a name across folders, so the meeting name is added only then."""
    taken = set(names.values())
    for rel in (files.clean_name(stem), files.clean_name(f"{meeting} - {stem}")):
        if rel not in taken and not (core.vault() / "inbox" / rel).exists():
            return rel
    return files.clean_name(f"{meeting} {iid[-6:]} - {stem}")


def _read(sid, tok, fid) -> None:
    """Fetch what is new or changed in one folder and file the real meeting notes under its meeting name."""
    f = load()[fid]
    seen = dict(f.get("seen", {}))
    mapping = load_json(drive._map_file(), {})
    names = mapping.setdefault("names", {})                           # one inbox name per Drive file, so it is never filed twice
    found, fetched = {}, 0
    for i in sorted(_listing(tok, f["folder_id"]), key=lambda i: i.get("modifiedTime", "")):
        old = seen.get(i["id"])
        if old and old[0] == i.get("modifiedTime", ""):
            continue
        if fetched >= MAX_NEW:
            break
        try:
            text = drive._fetch(tok, i["id"], i["mimeType"]).decode("utf-8", "replace")
        except NetError:
            continue                                                  # tried again at the next look
        fetched += 1
        stem = i["name"] if files.ext(i["name"]) in TEXT else i["name"] + ".md"
        rel = names.get(i["id"]) or _free(names, stem, f["name"], i["id"])
        note = is_note(text, rel)
        seen[i["id"]] = [i.get("modifiedTime", ""), rel if note else ""]
        if note:
            names[i["id"]] = rel
            found[rel] = text
    save_json(drive._map_file(), mapping)
    meta = {"series": f["name"], "project": f.get("project", "")}
    if found:
        sources.collect_notes(sid, found, floor=f["access"], meta=meta)
    stored = sources.load()[sid].get("note_files", {})
    _tag([stored.get(rel, files.clean_name(rel)) for _, rel in seen.values() if rel], meta)
    _save(fid, seen=seen, problem="", checked=core.now_iso(), notes=sum(1 for _, r in seen.values() if r), skipped=sum(1 for _, r in seen.values() if not r))


def _tag(inbox_names, meta) -> None:
    """A note read before its folder was set up is moved under the meeting name too."""
    links = {"inbox/" + n for n in inbox_names}
    moved = set()
    with core.LOCK:
        for p in (core.vault() / "meetings").glob("mtg-*.md"):
            fm, body = load_md(p)
            if fm.get("notes_link") not in links or fm.get("series") == meta["series"]:
                continue
            fm["series"] = meta["series"]
            fm["project"] = meta["project"] or fm.get("project", "")
            dump_md(p, fm, body)
            moved.add(fm["id"])
        if not moved:
            return
        if meta["project"]:                                          # its action items move with it
            for p in (core.vault() / "tasks").glob("task-*.md"):
                fm, body = load_md(p)
                if (fm.get("source") or {}).get("meeting") in moved and fm.get("project") != meta["project"]:
                    fm["project"] = meta["project"]
                    dump_md(p, fm, body)
        indexes.rebuild("meetings"); indexes.rebuild("tasks"); indexes.rebuild("topics")


def read_all(sid, tok) -> set:
    """Called when Drive is looked at. Returns the Drive file ids that belong to a meeting folder, for the general reader to leave alone."""
    for fid in load():
        try:
            _read(sid, tok, fid)
        except NetError as e:
            _save(fid, problem=str(e)[:160], checked=core.now_iso())
        except Exception as e:  # noqa: BLE001 - one bad folder must not stop the rest
            print("meeting folder failed:", fid, repr(e), flush=True)
            _save(fid, problem="could not be read", checked=core.now_iso())
    return {i for f in load().values() for i in f.get("seen", {})}
