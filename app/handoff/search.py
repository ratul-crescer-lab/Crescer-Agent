"""Find anything: cards, meetings, tasks, decisions, the text of filed documents, and file names in connected folders.
No AI and no index to maintain: it reads the files. Every result is checked against what the person may see before it is scored."""
import math, re

from . import catalog, context, core, decisions, library, people as pp, quicknotes, sources, tasks as tk

WORD = re.compile(r"[a-z0-9]+")
STOP = set("a an the to of for and or in on at by with from is are was were be been it its this that these those we i you me my our your us what which who whom where when how why do does did can could should "
           "would will have has had about any all there here please show tell give find get list know need want file files folder data".split())
ID = re.compile(rf"\[(src-\d+:[^\]\n]{{1,400}}|{library.PAGE_ID.pattern})\]|\b((?:task|mtg|dr|doc|exp|dst|rpt|cod|oth|ans|note)-\d{{4}}|D-\d{{3,}}|src-\d+)\b")


def ids(text) -> list:
    """Item ids mentioned in a text, in order, once each. File ids may hold spaces, so those count only inside square brackets."""
    return list(dict.fromkeys(a or b for a, b in ID.findall(str(text))))


def words(s) -> list:
    out = []
    for w in WORD.findall(str(s).lower().replace("_", " ")):
        if w not in STOP and len(w) > 1:
            out.append(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w)
    return out


def _where(loc) -> str:
    return f"{catalog.KINDS.get(loc.get('kind'), '')} {loc.get('host') or ''} {loc.get('path') or ''}".replace("  ", " ").strip() if loc else ""


def _docs(p):
    """(id, kind, title, tags and names, text, date, where) for everything this person may see."""
    names = {x["id"]: x["name"] for x in pp.load()}
    for r in catalog.records(p):
        yield r["id"], "card", r["title"], f"{' '.join(r.get('topics', []))} {r.get('project', '')} {r.get('type', '')} {names.get(r.get('owner'), '')}", \
            f"{r.get('summary', '')} {sources.card_text(r['id'])[:60000] or r.get('body', '')} {_where(r.get('location'))}", r.get("date") or "", _where(r.get("location")), r.get("summary", "")
    for m in catalog.meetings(p):
        yield m["id"], "meeting", m["title"], f"{' '.join(m.get('topics', []))} {m.get('project', '')} {' '.join(names.get(a, a) for a in m.get('attendees', []))}", m.get("summary", ""), m.get("date") or "", "", m.get("summary", "")
    for t in tk.list_for(p):
        yield t["id"], "task", t["title"], f"{' '.join(t.get('topics', []))} {t.get('project', '')} {names.get(t['owner'], t['owner'])} {t['status']}", f"{t.get('description', '')} {t.get('quote', '')}", \
            t.get("due") or "", "", f"{t['status']}, {names.get(t['owner'], 'no owner')}" + (f", due {t['due']}" if t.get("due") else "")
    for d in decisions.list_for(p):
        yield d["id"], "decision", d["title"], f"{' '.join(d['tags'])} {d['project']} {d['decided_by']} decision decided", f"{d['decision']} {d['reasons']} {d['context']}", d["date"], "", f"{d['status']}. {d['decision']}"
    for d in decisions.drafts_for(p):
        yield d["id"], "draft decision", d["title"], f"{' '.join(d.get('tags', []))} {d.get('project', '')} decision draft", d["body"], d["date"], "", "not confirmed yet"
    for n in quicknotes.list_for(p):
        yield n["id"], "note", n["title"], f"{' '.join(n.get('topics', []))} {n.get('project', '')} {n.get('subproject', '')} {n.get('series', '')} {names.get(n.get('author'), '')} note", n["text"], n.get("date") or "", "", n["text"]
    for node, body in library.documents(p):
        yield node["id"], node["type"], node["label"], node["type"], body, "", "", ""


def _excerpt(text, want, width=180) -> str:
    low = text.lower()
    at = min((i for i in (low.find(w) for w in want) if i >= 0), default=0)
    start = max(0, at - 40)
    return ("..." if start else "") + " ".join(text[start:start + width].split()) + ("..." if len(text) > start + width else "")


def find(p, query, limit=8, kinds=None) -> list:
    q = list(dict.fromkeys(words(query)))
    if not q:
        return []
    rows = [(d, set(words(d[2])), set(words(d[3])), words(d[4])) for d in _docs(p) if not kinds or d[1] in kinds]
    for s in sources.list_for(p) if not kinds or "file" in kinds else []:
        for rel, v in sources.texts(s["id"]).items():
            rows.append(((f"{s['id']}:{rel}", "file", rel.split("/")[-1], s["name"], v["t"], "", f"{s['host'] or ''} {s['path'].rstrip('/')}/{rel}".strip(), ""), set(words(rel)), set(words(s["name"])), words(v["t"])))
    n = len(rows) + 1
    df = {w: sum(1 for _, a, b, c in rows if w in a or w in b or w in c) for w in q}
    out = []
    for d, title, meta, body in rows:
        score, hit = 0.0, 0
        for w in q:
            tf = body.count(w)
            part = 3 * (w in title) + 2 * (w in meta) + (tf / (tf + 2) if tf else 0) * 1.5
            if part:
                hit += 1
                score += part * math.log(1 + n / (1 + df[w]))
        if score:
            out.append({"id": d[0], "kind": d[1], "title": d[2], "date": d[5], "where": d[6], "note": d[7][:160] or _excerpt(d[4], q), "score": score * (0.4 + 0.6 * hit / len(q))})
    if not kinds or "file" in kinds:
        out += _file_names(p, q, {o["id"] for o in out})
    out.sort(key=lambda o: (-o["score"], o["id"]))
    floor = out[0]["score"] * 0.15 if out else 0
    return [{k: v for k, v in o.items()} for o in out[:limit] if o["score"] >= floor]


def _file_names(p, q, have) -> list:
    """File names in connected folders. Large folders have many near-identical names, so at most five per folder."""
    out = []
    for s in sources.list_for(p):
        hits = []
        for rel, size, mt, link in sources.listing(s["id"]):
            got = len(set(q) & set(words(rel)))
            if got and f"{s['id']}:{rel}" not in have:
                hits.append((-got, -mt, rel))
        for got, mt, rel in sorted(hits)[:5]:
            out.append({"id": f"{s['id']}:{rel}", "kind": "file", "title": rel.split("/")[-1], "date": "", "where": f"{s['host'] or ''} {s['path'].rstrip('/')}/{rel}".strip(),
                        "note": f"in {s['name']}" + (f" ({len(hits):,} files match)" if len(hits) > 5 else ""), "score": -got * 1.2 * (0.4 + 0.6 * -got / len(q))})
    return out


def item(p, iid):
    """One item in full, or None if it does not exist or this person may not see it. Both look the same on purpose."""
    iid = str(iid).strip().strip("[]`.,")
    if library.PAGE_ID.fullmatch(iid):
        return library.item(p, iid)
    names = {x["id"]: x["name"] for x in pp.load()}
    try:
        if iid.startswith("src-") and ":" in iid:
            f = sources.read_file(p, *iid.split(":", 1))
            return f | {"body": f["text"], "facts": [["Folder", f["source"]], ["Where", f["where"]], ["Size", f["size"]], ["Date", f["date"]]], "note": f["problem"]}
        if iid.startswith("src-"):
            s = sources.public(sources.get_for(p, iid))
            iid = s["card"]
        if iid.startswith("note-"):
            n = next((n for n in quicknotes.list_for(p) if n["id"] == iid), None)
            return n and {"id": iid, "kind": "note", "title": n["title"], "access": n["access"], "body": n["text"], "raw": n, "links": [x for x in [n.get("meeting")] if x],
                          "facts": [["Project", n.get("project", "")], ["Sub-project", n.get("subproject", "")], ["Tags", ", ".join(n.get("topics", []))], ["Meeting", n.get("series", "")],
                                    ["Written by", names.get(n.get("author"), n.get("author", ""))], ["Date", n.get("date", "")]]}
        if iid.startswith("task-"):
            t = next((t for t in tk.list_for(p) if t["id"] == iid), None)
            return t and {"id": iid, "kind": "task", "title": t["title"], "access": t["access"], "raw": t, "body": t.get("description") or t.get("quote", ""),
                          "facts": [["Owner", names.get(t["owner"], "nobody yet")], ["Status", t["status"]], ["Due", t.get("due") or t.get("due_text") or "not stated"], ["Project", t.get("project") or "none"],
                                    ["From", t["source"].get("meeting") or "added by hand"]], "links": [x for x in [t["source"].get("meeting")] if x] + t.get("related_decisions", []), "history": t.get("history", []),
                          "context": context.for_task(p, t)}
        if iid.startswith("mtg-"):
            m = next((m for m in catalog.meetings(p) if m["id"] == iid), None)
            return m and {"id": iid, "kind": "meeting", "title": m["title"], "access": m["access"], "body": m.get("summary", ""), "where": m.get("notes_link", ""),
                          "facts": [["Date", m.get("date") or "not stated"], ["People", ", ".join(names.get(a, a) for a in m.get("attendees", [])) or "not stated"], ["Project", m.get("project") or "none"],
                                    ["Topics", ", ".join(m.get("topics", [])) or "none"]], "links": m.get("tasks_extracted", []) + m.get("decisions_drafted", []) + [n["id"] for n in quicknotes.list_for(p) if n.get("meeting") == iid],
                          "discussed": context.discussed(p, iid)}
        if iid.startswith("D-"):
            d = next((d for d in decisions.list_for(p) if d["id"] == iid), None)
            return d and {"id": iid, "kind": "decision", "title": d["title"], "access": d["access"], "facts": [["Status", d["status"]], ["Date", d["date"]], ["Decided by", d["decided_by"]], ["Project", d["project"]], ["Tags", ", ".join(d["tags"])]],
                          "body": "\n\n".join(f"**{decisions.LABELS[k]}.** {d[k]}" for k in decisions.FIELDS if d.get(k)), "links": ids(f"{d['task']} {d['source']} {d['replaces']}")}
        if iid.startswith("dr-"):
            d = next((d for d in decisions.drafts_for(p) if d["id"] == iid), None)
            return d and {"id": iid, "kind": "draft decision", "title": d["title"], "access": d["access"], "facts": [["Status", "waiting for confirmation"], ["Date", d["date"]], ["Project", d.get("project") or "none"]], "body": d["body"],
                          "links": ids(f"{d.get('task', '')} {d.get('source', '')}")}
        r = next((r for r in catalog.records(p) if r["id"] == iid), None)
        return r and {"id": iid, "kind": "card", "title": r["title"], "access": r["access"], "where": _where(r.get("location")), "raw": {k: v for k, v in r.items() if k != "body"}, "links": r.get("related", []),
                      "body": (r.get("summary", "") + "\n\n" + (r.get("body") or "")).strip(), "text": sources.card_text(iid),
                      "facts": [["Type", r["type"]], ["Where", _where(r.get("location"))], ["Owner", names.get(r.get("owner"), r.get("owner") or "unknown")], ["Topics", ", ".join(r.get("topics", [])) or "none"], ["Checked", r.get("last_verified", "")]]}
    except (KeyError, ValueError):
        return None
