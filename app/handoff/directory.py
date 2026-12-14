"""The directory: where things are, made from the file lists of connected folders. No AI anywhere in it.
Each connected folder gets a page, wiki/locations/<source id>.md: which kinds of file it holds and in which sub-folders.
"Where are the S7K files?" is answered from these lists by plain rules, so the answer is only ever what the lists say.
The pages are generated (a fresh file list rewrites them) and can be deleted and rebuilt at any time."""
import re
from collections import Counter
from datetime import datetime

from . import core, files
from .store import dump_md, load_json, load_md, save_json, write_atomic

TOP, PAGE_FOLDERS = 6, 300
# ASSUMPTION: these words never name a file type or a folder in a "where is" question
QUIET = set("""where whereabouts which what who is are was were the a an our we us i me my can could do does did have has any all some of in on at to for from
find found locate located location kept keep stored store saved live lives sit sits put files file folder folders directory dir data dataset datasets
server servers drive drives copy copies thing things stuff look show list tell please there them it its that this these those latest new old""".split())
WHERE = re.compile(r"\b(where(?:'s|\s+(?:is|are|do|does|did|can|would|might|should)|abouts)|which\s+(?:folder|server|drive|machine|directory)|in\s+what\s+folder|locate)\b", re.I)


def _dir():
    return core.vault() / "wiki" / "locations"


def _dirs_file(sid):
    return core.data_dir() / "sources" / f"{sid}.dirs.json"


def _when(ts) -> str:
    return datetime.fromtimestamp(ts).date().isoformat() if ts else ""


def summarize(rows) -> dict:
    """{folder inside the connected folder ("" = top): [files directly in it, {type: count}, newest modified time]}"""
    out = {}
    for rel, size, mt, *_ in rows:
        folder = rel.rsplit("/", 1)[0] if "/" in rel else ""
        d = out.setdefault(folder, [0, Counter(), 0])
        d[0] += 1
        d[1][files.ext(rel) or "other"] += 1
        d[2] = max(d[2], int(mt or 0))
    return {k: [n, dict(t), m] for k, (n, t, m) in out.items()}


def where_label(s) -> str:
    host = s.get("host") or {"drive": "Google Drive"}.get(s["kind"], "")
    return f"{host}: {s['path']}" if host else s["path"]


def rebuild(s, rows) -> None:
    """Write one folder's page and its folder summary. Called whenever its file list is saved."""
    dirs = summarize(rows)
    save_json(_dirs_file(s["id"]), dirs)
    types = Counter()
    for n, t, m in dirs.values():
        types.update(t)
    lines = ["## What kinds of file, and where", "", "| type | files | main folders |", "|---|---|---|"]
    for e, n in types.most_common(25):
        main = sorted(_collapse({f: t[e] for f, (_, t, _) in dirs.items() if e in t}, 4).items(), key=lambda x: -x[1])
        lines.append(f"| .{e} | {n:,} | " + ", ".join(f"`{f or '(top)'}` ({c:,})" for f, c in main) + " |")
    lines += ["", "## Folders", "", "| folder | files | kinds | newest |", "|---|---|---|---|"]
    for f in sorted(dirs)[:PAGE_FOLDERS]:
        n, t, m = dirs[f]
        lines.append(f"| `{f or '(top)'}` | {n:,} | " + ", ".join(f".{e} {c}" for e, c in Counter(t).most_common(3)) + f" | {_when(m)} |")
    if len(dirs) > PAGE_FOLDERS:
        lines.append(f"\n{len(dirs) - PAGE_FOLDERS:,} more folders are not listed here; the app has the full list.")
    fm = {"id": s["id"], "title": s["name"], "where": where_label(s), "kind": s["kind"], "server": s.get("server") or s.get("host") or "", "path": s["path"],
          "access": s.get("access", "exec-only"), "project": s.get("project", ""), "card": s.get("card", ""), "files": len(rows),
          "types": [f".{e}" for e, _ in types.most_common(8)], "checked": core.now_iso()[:16]}
    head = f"# {s['name']}\n\nGenerated from the folder's file list. Do not edit by hand.\n\nWhere: `{where_label(s)}`. {len(rows):,} files.\n\n"
    with core.LOCK:
        _dir().mkdir(parents=True, exist_ok=True)
        dump_md(_dir() / f"{s['id']}.md", fm, head + "\n".join(lines))
    _index()


def forget(sid) -> None:
    _dirs_file(sid).unlink(missing_ok=True)
    (_dir() / f"{sid}.md").unlink(missing_ok=True)
    _index()


def _index() -> None:
    """INDEX.md for anyone opening the folder. Like every index, folders above staff level are left out."""
    rows = []
    for f in sorted(_dir().glob("src-*.md")):
        fm, _ = load_md(f)
        if fm.get("id") and core.level_of(fm.get("access", "exec-only")) <= core.LEVELS["staff"]:
            rows.append(f"| {fm['id']} | {fm['title']} | `{fm['where']}` | {fm['files']:,} | {', '.join(fm.get('types', [])[:5])} |")
    write_atomic(_dir() / "INDEX.md", "# Locations index\n\nGenerated. Do not edit by hand. One line per connected folder. Folders above staff level are not listed here.\n\n"
                 "| id | name | where | files | main kinds |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")


def ensure() -> None:
    """Pages for connected folders that were listed before the directory existed."""
    from . import sources
    for sid, s in sources.load().items():
        if not _dirs_file(sid).exists() and sources.listing(sid):
            rebuild(s, sources.listing(sid))


# ---- answering "where is ..." ----
def is_where(text) -> bool:
    return bool(WHERE.search(text or ""))


def _collapse(hits: dict, k=TOP) -> dict:
    """Many matching sub-folders become their parents, deepest first, until there are only a few lines to show."""
    hits = dict(hits)
    while len(hits) > k:
        depth = max(f.count("/") + 1 if f else 0 for f in hits)
        if depth == 0:
            break
        merged = {}
        for f, n in hits.items():
            if (f.count("/") + 1 if f else 0) == depth:
                f = f.rsplit("/", 1)[0] if "/" in f else ""
            merged[f] = merged.get(f, 0) + n
        hits = merged
    return hits


def find(by, text) -> list:
    """Folders matching a question: by file type first (".s7k"), otherwise by folder name. Only folders this person may see."""
    from . import sources
    words = [w.lower().lstrip(".") for w in re.findall(r"\.?[A-Za-z0-9][A-Za-z0-9_-]*", text or "")]
    words = [w for w in words if w not in QUIET and len(w) >= 2]
    seen = [(s, load_json(_dirs_file(sid), {})) for sid, s in sources.load().items() if sources.visible(by, s)]
    have = {e for _, dirs in seen for _, t, _ in dirs.values() for e in t}
    want = {w if w in have else w[:-1] for w in words if w in have or (w.endswith("s") and w[:-1] in have)} - {"other"}
    out = []
    for s, dirs in seen:
        hits, how = {}, ""
        if want:
            how = "type"
            for f, (n, t, m) in dirs.items():
                c = sum(t.get(e, 0) for e in want)
                if c:
                    hits[f] = hits.get(f, 0) + c
        else:
            names = [w for w in words if len(w) >= 3]
            if not names:
                continue
            how = "name"
            if any(w in s["name"].lower() for w in names):
                hits[""] = sum(n for n, _, _ in dirs.values())
            else:
                for f, (n, t, m) in dirs.items():
                    parts = f.split("/") if f else []
                    i = next((i for i, p in enumerate(parts) if any(w in p.lower() for w in names)), None)
                    if i is not None:
                        key = "/".join(parts[:i + 1])
                        hits[key] = hits.get(key, 0) + n
        if hits:
            places = sorted(_collapse(hits).items(), key=lambda x: -x[1])
            newest = max((m for f, (n, t, m) in dirs.items() if any(not h or f == h or f.startswith(h + "/") for h, _ in places) and (not want or want & set(t))), default=0)
            out.append({"source": s, "how": how, "names": [w for w in words if len(w) >= 3] if how == "name" else [], "kinds": sorted(e for e in want if any(e in t for _, t, _ in dirs.values())), "total": sum(hits.values()), "places": places, "newest": _when(newest)})
    return sorted(out, key=lambda x: -x["total"])


def answer(by, text, asked=False):
    """A plain answer to "where is ...", or None when this is not such a question or the lists hold nothing on it (then the chat carries on as usual).
    asked: the "where" action was used, so the wording does not have to be a question."""
    if not asked and not is_where(text):
        return None
    got = find(by, text)
    if not got:
        return None
    kinds = sorted({k for g in got for k in g["kinds"]})
    names = sorted({w for g in got for w in g["names"]})
    # GUARD: a name match is only a name match; say which words matched so a look-alike folder is not taken for the real thing
    what = (", ".join(f".{k}" for k in kinds) + " files") if kinds else "folders whose names contain " + " or ".join(f"“{w}”" for w in names)
    lines = [f"From the directory (the file lists of connected folders), {what} are in {len(got)} place{'s' * (len(got) != 1)}:", ""]
    for g in got[:6]:
        s = g["source"]
        inside = ", ".join(f"`{f or '(top of the folder)'}` ({n:,})" for f, n in g["places"])
        lines.append(f"- **{s['name']}**, `{where_label(s)}`: {g['total']:,} {'files' if g['how'] == 'type' else 'files in matching folders'}" + (f", newest {g['newest']}" if g["newest"] else "")
                     + f". Inside it: {inside}" + f" [{s['card']}]" * bool(s.get("card")))
    checked = sorted({(g["source"].get("checked") or "")[:10] for g in got if g["source"].get("checked")})
    lines += ["", f"Lists last checked {checked[0] if len(checked) == 1 else ', '.join(checked)}. Only connected folders you can see are included; folders nobody connected are not known to me."]
    return {"text": "\n".join(lines), "ids": [g["source"]["card"] for g in got if g["source"].get("card")], "places": len(got)}
