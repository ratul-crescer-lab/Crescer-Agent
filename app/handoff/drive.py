"""Google Drive, read-only. Two ways in, both set up once by a C-suite member:

  account  A normal Google account signs in once (the agent's own address, or an executive's). By default the agent reads only the
           Gemini meeting notes that account can see, found by name wherever they are stored, so nobody needs to know the folder.
           For the agent's own account it can read everything shared with it instead.
  key      A service account (key file). It sees only folders shared with its address. It cannot be invited to a meeting, so it gets
           meeting notes only if someone shares the notes folder with it.

Either way it can read; it cannot change, move or delete."""
import base64, hashlib, json, os, subprocess, tempfile, time
from datetime import datetime
from urllib.parse import parse_qs, quote, urlencode, urlparse

from . import core, files, people as pp, sources
from .net import NetError, request
from .store import load_json, save_json

HOSTS = {"oauth2.googleapis.com", "www.googleapis.com"}
SCOPE = "https://www.googleapis.com/auth/drive.readonly"
TOKEN_URI = "https://oauth2.googleapis.com/token"
AUTH_URI = "https://accounts.google.com/o/oauth2/v2/auth"
# WHY: a "Desktop app" client may send the person back to their own machine. Nothing listens there, so the browser shows an error page;
# the person copies that page's address (it carries the one-time code) into the app. This needs no secure web address for the app.
REDIRECT = "http://127.0.0.1:8790/"
NOTES_Q = "name contains 'Notes by Gemini' and trashed=false"
API = "https://www.googleapis.com/drive/v3/files"
_pending = {}                                                          # sign-ins started but not finished: state -> details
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


def parse_client(text) -> dict:
    """The file Google gives for an OAuth client: {"installed": {...}} for a Desktop app, {"web": {...}} for a web app."""
    try:
        d = json.loads(text)
        c = d.get("installed") or d.get("web")
        if c["client_id"] and c["client_secret"]:
            return {"client_id": c["client_id"], "client_secret": c["client_secret"]}
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    raise ValueError("that is not the sign-in file. It is the .json file Google offers after you create an OAuth client of type Desktop app")


def _account(sa) -> bool:
    return bool(sa.get("refresh_token"))


def _token(sa) -> str:
    hit = _tok.get(sa["client_email"])
    if hit and hit[1] > time.time():
        return hit[0]
    now = int(time.time())
    if _account(sa):
        r = request(TOKEN_URI, {"grant_type": "refresh_token", "refresh_token": sa["refresh_token"], "client_id": sa["client_id"], "client_secret": sa["client_secret"]}, form=True, hosts=HOSTS)
        if "access_token" not in r:
            raise NetError("Google refused the sign-in. Sign in again")
        _tok[sa["client_email"]] = (r["access_token"], now + min(int(r.get("expires_in", 3600)), 3600) - 300)
        return r["access_token"]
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


def _list(tok, q="trashed=false") -> list:
    """Everything the account can see that matches q, with the folder each item sits in."""
    out, page = [], ""
    while len(out) < MAX_ITEMS:
        url = (f"{API}?q={quote(q)}&pageSize=1000&supportsAllDrives=true&includeItemsFromAllDrives=true"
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


def _reads(sa) -> str:
    """notes: only Gemini meeting notes. shared: everything shared with the account. A key file always reads what is shared with it."""
    return sa.get("reads", "notes") if _account(sa) else "shared"


def status(by) -> dict:
    s, k = _source(), _key()
    return {"ready": bool(k), "email": k.get("client_email", ""), "mode": ("account" if _account(k) else "key") if k else "", "reads": _reads(k) if k else "",
            "source": sources.public(s) if s and sources.visible(by, s) else None, "can_set_up": pp.can(by, "manage_bots")}


def _levels(by, d):
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can connect Google Drive")
    return sources.check_level(by, d.get("access", "exec-only")), sources.check_level(by, d.get("notes_access", "staff"))


def _connected(by, sa, access, notes) -> dict:
    core.write_secret("google", sa)
    _tok.clear()
    s = _source()
    sid = s["id"] if s else sources.new_id()
    where = f"meeting notes in {sa['client_email']}'s Drive" if _reads(sa) == "notes" else f"shared with {sa['client_email']}"
    sources._save(sid, id=sid, kind="drive", name="Google Drive", host="Google Drive", path=where, access=access, notes_access=notes, project="", notes=True,
                  added_by=by["id"], added=core.now_iso())
    core.audit(by["id"], "drive.connect", sa["client_email"] + " " + _reads(sa))
    refresh(sid)
    return status(by)


def connect(by, d) -> dict:
    """Key file: one step. Check the key with Google, then save it. Nothing is shared by doing this; people share folders afterwards."""
    access, notes = _levels(by, d)
    sa = parse_key(d.get("key_file") or "") if d.get("key_file") else _key()
    if not sa:
        raise ValueError("choose the key file")
    try:
        _token(sa)
    except NetError as e:
        raise ValueError(str(e))
    return _connected(by, sa, access, notes)


def sign_in(by, d) -> dict:
    """Account, first half: the address the person opens to sign in. Nothing is saved until they paste the address Google sends them back to."""
    access, notes = _levels(by, d)
    client = parse_client(d.get("client_file") or "")
    reads = d.get("reads", "notes")
    if reads not in ("notes", "shared"):
        raise ValueError("choose what the agent reads from this account")
    now = time.time()
    for k in [k for k, v in _pending.items() if now - v["at"] > 900]:
        del _pending[k]
    verifier, state = _b64(os.urandom(48)), _b64(os.urandom(18))
    _pending[state] = {"client": client, "verifier": verifier, "access": access, "notes": notes, "reads": reads, "by": by["id"], "at": now}
    q = {"client_id": client["client_id"], "redirect_uri": REDIRECT, "response_type": "code", "scope": SCOPE, "access_type": "offline", "prompt": "consent",
         "code_challenge": _b64(hashlib.sha256(verifier.encode()).digest()), "code_challenge_method": "S256", "state": state}
    return {"url": AUTH_URI + "?" + urlencode(q)}


def finish_sign_in(by, d) -> dict:
    """Account, second half: the pasted address carries a one-time code. Swap it for a lasting read-only sign-in."""
    if not pp.can(by, "manage_bots"):
        raise PermissionError("only the C-suite can connect Google Drive")
    got = (d.get("address") or "").strip()
    q = {k: v[0] for k, v in parse_qs(urlparse(got).query).items()} if "?" in got else {"code": got}
    if q.get("error"):
        raise ValueError("Google says: " + q["error"].replace("_", " ") + ". Start again")
    p = _pending.get(q.get("state", "")) or next((v for v in reversed(list(_pending.values())) if v["by"] == by["id"] and "state" not in q), None)
    if not p or p["by"] != by["id"] or time.time() - p["at"] > 900:
        raise ValueError("that sign-in has expired. Press Sign in with Google again")
    if not q.get("code"):
        raise ValueError("paste the whole address from the page Google opened. It starts with http://127.0.0.1")
    c = p["client"]
    try:
        r = request(TOKEN_URI, {"grant_type": "authorization_code", "code": q["code"], "client_id": c["client_id"], "client_secret": c["client_secret"],
                                "redirect_uri": REDIRECT, "code_verifier": p["verifier"]}, form=True, hosts=HOSTS)
        if not r.get("refresh_token"):
            raise NetError("Google did not give a lasting sign-in. Start again")
        me = request("https://www.googleapis.com/drive/v3/about?fields=user(emailAddress)", headers={"Authorization": "Bearer " + r["access_token"]}, hosts=HOSTS)
    except NetError as e:
        raise ValueError(str(e))
    _pending.pop(q.get("state", ""), None)
    for k in [k for k, v in _pending.items() if v is p]:
        del _pending[k]
    sa = {"client_id": c["client_id"], "client_secret": c["client_secret"], "refresh_token": r["refresh_token"], "client_email": me.get("user", {}).get("emailAddress", "the account"), "reads": p["reads"]}
    return _connected(by, sa, p["access"], p["notes"])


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
        items = _list(tok, NOTES_Q if _reads(sa) == "notes" else "trashed=false")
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
    save_json(_map_file(), {"files": where, "read": old.get("read", {}), "names": old.get("names", {})})
    sources.store(sid, sorted(rows), sources.texts(sid))
    from . import meeting_folders
    claimed = meeting_folders.read_all(sid, tok)                     # meeting folders first; their files are not read again below
    _notes(sid, tok, {rel: v for rel, v in where.items() if v[0] not in claimed}, old.get("read", {}))
    return sources.load()[sid]


def _notes(sid, tok, where, read):
    """Gemini meeting notes are fetched as Markdown and go through the normal meeting workflow. Each version once."""
    found, new = {}, dict(read)
    mapping = load_json(_map_file(), {})
    names = mapping.setdefault("names", {})
    for rel, (fid, mime, mod) in where.items():
        if "Notes by Gemini" in rel and mime in EXPORT and read.get(fid) != mod and len(found) < MAX_NOTES:
            try:
                found[names.setdefault(fid, files.clean_name(rel) + ".md")] = _fetch(tok, fid, mime).decode("utf-8", "replace")
                new[fid] = mod
            except NetError:
                continue                                              # tried again at the next look
    if found:
        sources.collect_notes(sid, found)
        save_json(_map_file(), mapping | {"read": new})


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
