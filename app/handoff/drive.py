"""Google Drive, read-only. The agent has its own Google address (a service account). It sees nothing until a person shares a folder with that
address as Viewer, exactly as they would share with a colleague, so the owner of each folder decides. It can read; it cannot change, move or delete.
Set up once by whoever looks after the company's Google account: one key file. Nobody else ever deals with it."""
import base64, json, os, subprocess, tempfile, time
from datetime import datetime
from urllib.parse import quote

from . import core, files, people as pp, sources
from .net import NetError, request
from .store import load_json, save_json

HOSTS = {"oauth2.googleapis.com", "www.googleapis.com"}
SCOPE = "https://www.googleapis.com/auth/drive.readonly"
TOKEN_URI = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/drive/v3/files"
FOLDER = "application/vnd.google-apps.folder"
EXPORT = {"application/vnd.google-apps.document": ("text/markdown", "md"), "application/vnd.google-apps.spreadsheet": ("text/csv", "csv"), "application/vnd.google-apps.presentation": ("text/plain", "txt")}
MAX_ITEMS, MAX_NOTES = 20_000, 60
_tok = {}


def _b64(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _key() -> dict:
    return core.read_secret("google")


def parse_key(text) -> dict:
    try:
        sa = json.loads(text)
        if sa.get("type") == "service_account" and sa["client_email"] and "BEGIN" in sa["private_key"]:
            return {"client_email": sa["client_email"], "private_key": sa["private_key"]}
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise ValueError("that is not the key file. It is the .json file Google downloads when you press Create key")


def _token(sa) -> str:
    hit = _tok.get(sa["client_email"])
    if hit and hit[1] > time.time():
        return hit[0]
    now = int(time.time())
    inp = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode()) + "." + _b64(json.dumps({"iss": sa["client_email"], "scope": SCOPE, "aud": TOKEN_URI, "iat": now, "exp": now + 3000}).encode())
    fd, path = tempfile.mkstemp(dir=core._secrets_dir())              # owner-only temp file, removed at once
    try:
        with os.fdopen(fd, "w") as f:
            f.write(sa["private_key"])
        sig = subprocess.run(["openssl", "dgst", "-sha256", "-sign", path], input=inp.encode(), capture_output=True, timeout=20)
    except FileNotFoundError:
        raise NetError("the openssl program is missing on this machine")
    finally:
        os.unlink(path)
    if sig.returncode:
        raise NetError("the key file is damaged. Create a new key and try again")
    r = request(TOKEN_URI, {"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer", "assertion": inp + "." + _b64(sig.stdout)}, form=True, hosts=HOSTS)
    if "access_token" not in r:
        raise NetError("Google refused the key")
    _tok[sa["client_email"]] = (r["access_token"], now + 2700)
    return r["access_token"]


def _list(tok) -> list:
    """Everything shared with the agent's address, with the folder each item sits in."""
    out, page = [], ""
    while len(out) < MAX_ITEMS:
        url = (f"{API}?q={quote('trashed=false')}&pageSize=1000&supportsAllDrives=true&includeItemsFromAllDrives=true"
               f"&fields={quote('nextPageToken,files(id,name,mimeType,modifiedTime,size,parents,webViewLink)')}" + (f"&pageToken={quote(page)}" if page else ""))
        r = request(url, headers={"Authorization": "Bearer " + tok}, hosts=HOSTS, timeout=60)
        out += r.get("files", [])
        page = r.get("nextPageToken")
        if not page:
            break
    return out


def _map_file():
    return core.data_dir() / "sources" / "drive-map.json"


def _source():
    return next((s for s in sources.load().values() if s["kind"] == "drive"), None)


def status(by) -> dict:
    s, k = _source(), _key()
    return {"ready": bool(k), "email": k.get("client_email", ""), "source": sources.public(s) if s and sources.visible(by, s) else None, "can_set_up": pp.can(by, "manage_bots")}


def connect(by, d) -> dict:
    """One step: check the key with Google, then save it. Nothing is shared by doing this; people share folders afterwards."""
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can connect Google Drive")
    access, notes = sources.check_level(by, d.get("access", "exec-only")), sources.check_level(by, d.get("notes_access", "staff"))
    sa = parse_key(d.get("key_file") or "") if d.get("key_file") else _key()
    if not sa:
        raise ValueError("choose the key file")
    try:
        _token(sa)
    except NetError as e:
        raise ValueError(str(e))
    core.write_secret("google", sa)
    s = _source()
    sid = s["id"] if s else sources.new_id()
    sources._save(sid, id=sid, kind="drive", name="Google Drive", host="Google Drive", path="shared with the agent", access=access, notes_access=notes, project="", notes=True,
                  added_by=by["id"], added=core.now_iso())
    core.audit(by["id"], "drive.connect", sa["client_email"])
    refresh(sid)
    return status(by)


def disconnect(by) -> dict:
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can disconnect Google Drive")
    core.delete_secret("google")
    _tok.clear()
    _map_file().unlink(missing_ok=True)
    s = _source()
    if s:
        sources.remove(by, s["id"])
    core.audit(by["id"], "drive.disconnect")
    return status(by)


def refresh(sid) -> dict:
    sa = _key()
    try:
        if not sa:
            raise NetError("not set up")
        tok = _token(sa)
        items = _list(tok)
    except NetError as e:
        return sources._save(sid, problem=str(e), checked=core.now_iso())
    by_id = {i["id"]: i for i in items}

    def path(i, depth=0):
        up = by_id.get((i.get("parents") or [""])[0])
        name = i["name"].replace("/", "-")
        return (path(up, depth + 1) + "/" if up and depth < 20 else "") + name
    rows, where = [], {}
    for i in items:
        if i["mimeType"] == FOLDER:
            continue
        rel = path(i)
        if rel in where:
            rel = f"{rel} ({i['id'][:5]})"
        t = int(datetime.fromisoformat(i["modifiedTime"].replace("Z", "+00:00")).timestamp()) if i.get("modifiedTime") else 0
        rows.append([rel, int(i.get("size") or 0), t, i.get("webViewLink", "")])
        where[rel] = [i["id"], i["mimeType"], i.get("modifiedTime", "")]
    old = load_json(_map_file(), {})
    save_json(_map_file(), {"files": where, "read": old.get("read", {})})
    sources.store(sid, sorted(rows), sources.texts(sid))
    _notes(sid, tok, where, old.get("read", {}))
    return sources.load()[sid]


def _notes(sid, tok, where, read):
    """Gemini meeting notes are fetched as Markdown and go through the normal meeting workflow. Each version once."""
    found, new = {}, dict(read)
    for rel, (fid, mime, mod) in where.items():
        if "Notes by Gemini" in rel and mime in EXPORT and read.get(fid) != mod and len(found) < MAX_NOTES:
            try:
                found[files.clean_name(rel) + ".md"] = _fetch(tok, fid, mime).decode("utf-8", "replace")
                new[fid] = mod
            except NetError:
                continue                                              # tried again at the next look
    if found:
        sources.collect_notes(sid, found)
        save_json(_map_file(), {"files": where, "read": new})


def _fetch(tok, fid, mime, limit=5_000_000) -> bytes:
    url = f"{API}/{fid}/export?mimeType={quote(EXPORT[mime][0])}" if mime in EXPORT else f"{API}/{fid}?alt=media&supportsAllDrives=true"
    return request(url, headers={"Authorization": "Bearer " + tok}, hosts=HOSTS, timeout=60, raw=True, limit=limit)


def read(sid, rel, limit) -> tuple:
    """Text of one Drive file, fetched when someone asks for it. Not kept."""
    hit = load_json(_map_file(), {}).get("files", {}).get(rel)
    if not hit:
        return "", "not found on Drive any more"
    fid, mime, _ = hit
    e = EXPORT[mime][1] if mime in EXPORT else files.ext(rel)
    if e not in files.READABLE:
        return "", "this type of file is recorded, not read. Open it with the link"
    fd, tmp = tempfile.mkstemp(suffix="." + e, dir=core.data_dir())
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(_fetch(_token(_key()), fid, mime, files.MAX_READ))
        return files.read_text(tmp, limit)
    except NetError as ex:
        return "", str(ex)
    finally:
        os.unlink(tmp)
