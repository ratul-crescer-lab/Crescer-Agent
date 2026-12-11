"""Connects a folder on this machine to the company agent. Read-only: it sends file names, sizes and dates. It never opens, copies or changes a file.
    python3 connect.py ADDRESS CODE FOLDER [--once]
Stays running and sends the list again every 30 minutes. Stop it with Ctrl-C. Removing the folder on the Add data page cuts it off."""
import json, os, re, socket, sys, time, urllib.error, urllib.request

PRIVATE = re.compile(r"(^\.|^id_(rsa|dsa|ecdsa|ed25519)|\.(pem|key|p12|pfx|kdbx|ppk|keystore|jks)$|^(credentials?|secrets?|passwords?|tokens?)(\.[a-z0-9]+)?$|\.env(\.|$))", re.I)


def post(url, data, key=""):
    r = urllib.request.Request(url, json.dumps(data).encode(), {"Content-Type": "application/json", "X-Source": key})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(r, timeout=120) as f:
            return json.load(f)
    except urllib.error.HTTPError as e:
        sys.exit("Stopped: " + json.loads(e.read() or b"{}").get("error", str(e)))


def look(root):
    out = []
    for dp, dn, fn in os.walk(root, followlinks=False):
        dn[:] = sorted(d for d in dn if not PRIVATE.search(d) and not os.path.islink(os.path.join(dp, d)))
        for f in sorted(fn):
            p = os.path.join(dp, f)
            if PRIVATE.search(f) or os.path.islink(p):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            out.append([os.path.relpath(p, root).replace(os.sep, "/"), st.st_size, int(st.st_mtime)])
            if len(out) >= 200000:
                return out
    return out


def main():
    args = [a for a in sys.argv[1:] if a != "--once"]
    if len(args) != 3 or not os.path.isdir(args[2]):
        sys.exit("Use: python3 connect.py ADDRESS CODE FOLDER   (the folder must exist on this machine)")
    base, code, root = args[0].rstrip("/"), args[1], os.path.abspath(args[2])
    me = post(base + "/api/pair", {"code": code, "host": socket.gethostname(), "path": root})
    while True:
        r = post(base + "/api/push", {"files": look(root)}, me["key"])
        print(time.strftime("%H:%M"), "sent", r["files"], "file names from", root + ". Nothing was opened or changed.", flush=True)
        if "--once" in sys.argv:
            return
        try:
            time.sleep(1800)
        except KeyboardInterrupt:
            return


if __name__ == "__main__":
    main()
