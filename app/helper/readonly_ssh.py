"""The only thing the agent's SSH key can do on this server: list folders, list files, read the start of plain-text files. Read-only.
Install once, as the forced command of the agent's key in ~/.ssh/authorized_keys (one line):
    restrict,command="python3 /path/to/readonly_ssh.py /folder/one /folder/two" ssh-ed25519 AAAA... crescer-agent
The folders after the script name are the only ones it will look into. Everything else is refused, whatever the app asks.
It asks for: dirs PATH | files PATH | read PATH   (paths and lists arrive base64-encoded, so no shell ever sees them)."""
import base64, json, os, re, sys

PRIVATE = re.compile(r"(^\.|^id_(rsa|dsa|ecdsa|ed25519)|\.(pem|key|p12|pfx|kdbx|ppk|keystore|jks)$|^(credentials?|secrets?|passwords?|tokens?|service[-_]?account.*)(\.[a-z0-9]+)?$|bootstrap-keys|^authorized_keys$|^known_hosts$|\.env(\.|$)|^auth\.json$)", re.I)
SYSTEM = ("/etc", "/proc", "/sys", "/dev", "/run", "/boot", "/root", "/var", "/usr", "/bin", "/sbin", "/lib", "/lib64", "/snap", "/opt", "/tmp")
PLAIN = {"txt", "md", "csv", "json"}
MAX_FILES, MAX_READ, MAX_ONE = 200_000, 400, 20_000


def refuse(why):
    sys.stderr.write("refused: " + why + "\n")
    sys.exit(3)


def roots():
    out = [os.path.realpath(r) for r in sys.argv[1:] if r]
    if not out:
        refuse("no folders are shared from this server")
    return out


def inside(p, r):
    return p == r or p.startswith(r.rstrip("/") + "/")


def checked(raw, rs):
    """A path from the app, made real (links followed) and checked against the shared folders."""
    try:
        p = base64.b64decode(raw, validate=True).decode("utf-8")
    except Exception:  # noqa: BLE001
        refuse("bad path")
    if not p.startswith("/") or "\x00" in p or "\n" in p:
        refuse("give a full path")
    p = os.path.realpath(p)
    if not any(inside(p, r) for r in rs):
        refuse("that folder is not shared from this server")
    if any(inside(p, s) for s in SYSTEM if not any(inside(r, s) for r in rs)) or any(PRIVATE.search(x) for x in p.split("/")[1:]):
        refuse("system, hidden or private folder")
    return p


def dirs(p):
    out = []
    with os.scandir(p) as it:
        for e in it:
            if e.is_dir(follow_symlinks=False) and not PRIVATE.search(e.name):
                out.append(e.name)
    n = 0
    with os.scandir(p) as it:
        n = sum(1 for e in it if e.is_file(follow_symlinks=False) and not PRIVATE.search(e.name))
    return {"dirs": sorted(out, key=str.lower)[:500], "files": n}


def files(p):
    out = []
    for dp, dn, fn in os.walk(p, followlinks=False):
        dn[:] = sorted(d for d in dn if not PRIVATE.search(d) and d not in ("node_modules", "__pycache__") and not os.path.islink(os.path.join(dp, d)))
        for f in sorted(fn):
            full = os.path.join(dp, f)
            if PRIVATE.search(f) or os.path.islink(full):
                continue
            try:
                st = os.stat(full)
            except OSError:
                continue
            out.append([os.path.relpath(full, p).replace(os.sep, "/"), st.st_size, int(st.st_mtime)])
            if len(out) >= MAX_FILES:
                return out
    return out


def read(p, rest):
    """rest[0]: base64 JSON list of file paths inside the folder. Plain-text files only, the first 20,000 characters of each."""
    try:
        rels = json.loads(base64.b64decode(rest[0], validate=True))[:MAX_READ]
    except Exception:  # noqa: BLE001
        refuse("bad list")
    out = {}
    for rel in rels:
        full = os.path.join(p, str(rel))
        real = os.path.realpath(full)
        name = os.path.basename(real)
        if not inside(real, p) or os.path.islink(full) or PRIVATE.search(name) or any(PRIVATE.search(x) for x in str(rel).split("/")) or name.rsplit(".", 1)[-1].lower() not in PLAIN:
            continue
        try:
            if not os.path.isfile(real) or os.path.getsize(real) > 25_000_000:
                continue
            with open(real, "rb") as f:
                b = f.read(MAX_ONE * 4)
        except OSError:
            continue
        if b"\x00" in b[:4000]:
            continue
        out[str(rel)] = b.decode("utf-8", "replace")[:MAX_ONE]
    return out


def main():
    cmd = (os.environ.get("SSH_ORIGINAL_COMMAND") or "").split()
    if len(cmd) < 2 or cmd[0] not in ("dirs", "files", "read"):
        refuse("this key can only list and read, not run commands")
    rs = roots()
    if cmd[1] == "-":                                                  # "what is shared": the folders themselves, for the first click
        sys.stdout.write(json.dumps({"roots": rs})); return
    p = checked(cmd[1], rs)
    if not os.path.isdir(p):
        refuse("there is no folder at that path")
    sys.stdout.write(json.dumps(dirs(p) if cmd[0] == "dirs" else files(p) if cmd[0] == "files" else read(p, cmd[2:])))


if __name__ == "__main__":
    main()
