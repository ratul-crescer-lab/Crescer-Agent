"""The web server: the screens, the JSON API behind them, /mcp for people's own agents, and the two addresses the folder helper uses.
People sign in with a personal key (header X-Key). Plain HTTP, so use it on a private network only (Tailscale encrypts the traffic).
    python -m handoff.server --bind <tailscale-ip> --port 8765"""
import argparse, json, os, re, sys, tempfile, time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from . import actions, bots, catalog, channels, chat, context, core, decisions, directory, drive, engines, gaps, indexes, ingest, intake, mcp, meeting_folders, people as pp, projects, prebrief, quicknotes, schedule as sch, scheduler, search, seed, sources, tags, tasks as tk, wiki
from .store import recording

UI = core.APP / "ui"
MIME = {"html": "text/html; charset=utf-8", "css": "text/css; charset=utf-8", "js": "text/javascript; charset=utf-8", "woff2": "font/woff2", "svg": "image/svg+xml"}
MAX_JSON, MAX_LIST, MAX_UPLOAD = 2_000_000, 40_000_000, 500_000_000
CSP = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
ROUTES = []


def route(method, pattern):
    """{x} matches one part of the path; the function gets (me, body, query, *parts)."""
    rx = re.compile("^" + re.sub(r"\{\w+\}", r"([^/]+)", pattern) + "$")

    def wrap(fn):
        ROUTES.append((method, rx, fn))
        return fn
    return wrap


# ---- who and what ----
@route("GET", "me")
def _me(me, d, q):
    t, worker = tags.load(), me["tier"] == "labeller"                         # a labeller is told about their own tasks and nothing else
    z = datetime.now().astimezone().strftime("%z")                            # saved times are this server's clock, with no zone on them
    return {"utc_offset": f"{z[:3]}:{z[3:]}", "person": pp.public(me), "can": sorted(pp.CAN[me["tier"]]), "clearance": pp.clearance(me), "tiers": core.TIER_LABEL, "levels": core.LEVEL_LABEL, "statuses": tk.STATUSES,
            "projects": [] if worker else sorted(t["projects"]), "topics": [] if worker else sorted(t["topics"]), "people": [pp.public(p) for p in pp.load() if not worker or p["id"] == me["id"]], "host": "" if worker else sources.this_host(),
            "engines": [{k: e[k] for k in ("id", "label", "external", "ready", "model")} for e in engines.all_status()] if not worker else [], "engine_default": engines.default() if not worker else "",
            "bots": [{"id": b["id"], "name": b["name"]} for b in bots.load_all() if b.get("kind", "llm") == "llm" and b.get("enabled") and bots.visible(me, b)]}


@route("GET", "me/security")
def _security(me, d, q): return {"password_set": pp.has_password(me["id"]), "min": pp.PW_MIN}


@route("POST", "me/password")
def _password(me, d, q): return {"token": pp.set_password(me, str(d.get("current", "")), str(d.get("new", "")))}


@route("GET", "home")
def _home(me, d, q): return chat.home(me)


@route("GET", "item/{id}")
def _item(me, d, q, iid):
    it = search.item(me, iid)
    if not it:
        raise KeyError(iid)
    names = [search.item(me, x) for x in dict.fromkeys(it.get("links", []))]
    return it | {"links": [{"id": x["id"], "title": x["title"], "kind": x["kind"]} for x in names if x], "text": (it.get("text") or "")[:20000], "file": not it.get("page") and bool(sources.original(me, it["id"]))}


@route("GET", "search")
def _search(me, d, q): return search.find(me, q.get("q", ""), min(int(q.get("n") or 12), 40))


@route("GET", "wiki")
def _wiki(me, d, q): return wiki.index(me, q.get("q", "")[:300])


@route("GET", "wiki/{id}")
def _wiki_page(me, d, q, iid): return wiki.page(me, iid)


def _not_labeller(me):
    if me["tier"] == "labeller":
        raise PermissionError("the index, log and gaps are for members and above")


@route("GET", "index")
def _index(me, d, q):
    _not_labeller(me)
    return catalog.index()


@route("GET", "gaps")
def _gaps(me, d, q):
    _not_labeller(me)
    return list(reversed(gaps.all_gaps()))


@route("GET", "log")
def _log(me, d, q):
    _not_labeller(me)
    return catalog.history(me)


# ---- chat ----
@route("GET", "chats")
def _chats(me, d, q): return chat.list_for(me)


@route("POST", "chats")
def _chat_new(me, d, q): return chat.create(me, d.get("bot", ""))


@route("GET", "chats/{id}")
def _chat_get(me, d, q, cid): return chat.get(me, cid)


@route("PATCH", "chats/{id}")
def _chat_name(me, d, q, cid): return chat.rename(me, cid, d.get("title", ""))


@route("DELETE", "chats/{id}")
def _chat_del(me, d, q, cid): return chat.delete(me, cid) or {"ok": True}


@route("POST", "chats/{id}/stop")
def _chat_stop(me, d, q, cid): return chat.stop(me, cid) or {"ok": True}


@route("POST", "chats/{id}/cards/{card}")
def _chat_card(me, d, q, cid, card): return chat.decide(me, cid, card, bool(d.get("yes")))


@route("POST", "chats/{id}/file/{index}")
def _chat_file(me, d, q, cid, index):
    if not index.isdigit():
        raise KeyError("message")
    return chat.file_answer(me, cid, int(index))


@route("POST", "chats/{id}/undo/{uid}")
def _chat_undo(me, d, q, cid, uid): return chat.undo(me, cid, uid)


@route("POST", "undo/{uid}")
def _undo(me, d, q, uid): return actions.undo(me, uid)


# ---- people ----
@route("POST", "people")
def _p_add(me, d, q):
    pid, key = pp.add(me, d.get("name", "").strip(), d.get("tier", "member"), d.get("title", ""), d.get("email", ""), d.get("projects"))
    return {"id": pid, "key": key}


@route("PATCH", "people/{id}")
def _p_edit(me, d, q, pid): return pp.update(me, pid, d)


@route("POST", "people/{id}/reset-key")
def _p_key(me, d, q, pid): return {"id": pid, "key": pp.reset_key(me, pid)}


# ---- tasks, meetings, decisions, knowledge ----
@route("GET", "tasks")
def _tasks(me, d, q): return tk.list_for(me)


@route("POST", "tasks")
def _t_add(me, d, q): return tk.create(me, d)


@route("PATCH", "tasks/{id}")
def _t_edit(me, d, q, tid): return tk.update(me, tid, d)


@route("DELETE", "tasks/{id}")
def _t_del(me, d, q, tid): return tk.delete(me, tid) or {"ok": True}


@route("GET", "meetings")
def _meetings(me, d, q):
    live = {t["id"] for t in tk.list_for(me) if t["status"] not in ("done", "dropped")}
    waiting = {x["id"] for x in decisions.drafts_for(me)}
    return sorted((m | {"name": catalog.meeting_name(m), "open_tasks": sum(t in live for t in m.get("tasks_extracted", [])),
                        "waiting_decisions": sum(x in waiting for x in m.get("decisions_drafted", []))} for m in catalog.meetings(me)),
                  key=lambda m: (m.get("date") or "", m["id"]), reverse=True)


@route("POST", "notes")
def _note(me, d, q):
    if not pp.can(me, "add_meeting"):
        raise PermissionError("only project leads and the C-suite can add meeting notes")
    access = sources.check_level(me, d.get("access", "staff"))
    if not (d.get("text") or "").strip():
        raise ValueError("paste the note first")
    with recording() as ch:
        name = ingest.add_pasted_note(d.get("title") or "Pasted meeting", d["text"])
        m = next((m for m in ingest.run_once(floors={name: access}, only={name})["meetings"] if sources._links(m["meeting"], name)), None)
    if not m:
        raise ValueError("that does not look like a meeting note. It needs a Next steps or Action items part")
    return {"id": m["meeting"], "title": m["title"], "text": sources.note_report(m), "undo": actions.keep_undo(me, m["title"], ch)}


@route("GET", "meeting-folders")
def _folders(me, d, q):
    _not_labeller(me)
    return meeting_folders.list_for(me)


@route("POST", "meeting-folders")
def _folder_add(me, d, q): return meeting_folders.add(me, d)


@route("POST", "meeting-folders/{id}/check")
def _folder_check(me, d, q, fid): return meeting_folders.check(me, fid)


@route("DELETE", "meeting-folders/{id}")
def _folder_remove(me, d, q, fid): return meeting_folders.remove(me, fid) or {"ok": True}


@route("GET", "quick-notes")
def _qn(me, d, q):
    _not_labeller(me)
    return {"notes": quicknotes.list_for(me), "meeting_names": quicknotes.meeting_names(me), "subprojects": quicknotes.subprojects(me)}


@route("POST", "quick-notes")
def _qn_add(me, d, q): return quicknotes.add(me, d)


@route("PATCH", "quick-notes/{id}")
def _qn_edit(me, d, q, nid): return quicknotes.update(me, nid, d)


@route("DELETE", "quick-notes/{id}")
def _qn_del(me, d, q, nid): return quicknotes.delete(me, nid) or {"ok": True}


@route("GET", "pre-brief")
def _brief(me, d, q): return prebrief.build(me, q["key"]) if q.get("key") else {"choices": prebrief.choices(me)}


@route("GET", "decisions")
def _decisions(me, d, q): return {"decisions": decisions.list_for(me), "drafts": [x | {"mine": decisions.may_confirm(me, x)} for x in decisions.drafts_for(me)]}


@route("GET", "needs")
def _needs(me, d, q): return chat.needs_you(me)


@route("POST", "library/proposals/approve")
def _library_approve_many(me, d, q):
    from . import librarian
    if not isinstance(d.get("ids"), list):
        raise ValueError("say which proposals")
    return librarian.approve_many(me, d["ids"])


@route("POST", "library/proposals/{id}/review")
def _library_review(me, d, q, pid):
    from . import librarian
    if type(d.get("approve")) is not bool:
        raise ValueError("choose to approve or dismiss")
    return librarian.review(me, pid, d["approve"], d.get("feedback", ""))


# ---- projects, meeting settings, the transcript minutes, and the Ingest button ----
@route("GET", "projects")
def _projects(me, d, q): return projects.view(me)


@route("POST", "projects")
def _project_add(me, d, q): return projects.add(me, d)


@route("POST", "projects/answer")
def _project_answer(me, d, q):
    if type(d.get("approve")) is not bool:
        raise ValueError("choose to approve or not")
    return projects.answer(me, str(d.get("name", "")), d["approve"])


@route("POST", "projects/{id}/hide")
def _project_hide(me, d, q, slug): return projects.hide(me, slug, bool(d.get("on")))


@route("GET", "meeting-rules")
def _meeting_rules(me, d, q): return projects.settings(me)


@route("POST", "meeting-rules")
def _meeting_rules_save(me, d, q): return projects.save_settings(me, d)


@route("GET", "retag")
def _retag_preview(me, d, q): return projects.preview(me)


@route("POST", "retag")
def _retag(me, d, q): return projects.apply(me, d)


@route("GET", "meetings/{id}/said")
def _said(me, d, q, mid):
    stamps = [x for x in str(q.get("at") or "").split(",") if re.fullmatch(r"\d\d:\d\d:\d\d", x)]
    return context.said(me, mid, stamps)


@route("GET", "ingest")
def _ingest_status(me, d, q):
    if pp.clearance(me) < core.TIERS["member"]:
        raise PermissionError("only team members can see this")
    return intake.status()


@route("POST", "ingest")
def _ingest_start(me, d, q): return intake.start(me)


@route("GET", "library/history")
def _library_history(me, d, q):
    from . import librarian
    return librarian.history(me)


@route("POST", "library/history/{id}/undo")
def _library_undo(me, d, q, rid):
    from . import librarian
    return librarian.undo_publish(me, rid)


@route("POST", "library/auto")
def _library_auto(me, d, q):
    from . import librarian
    if type(d.get("on")) is not bool:
        raise ValueError("choose on or off")
    return librarian.set_auto(me, d["on"])


@route("POST", "decisions")
def _d_add(me, d, q): return decisions.draft(me, d)


@route("POST", "decisions/{id}/confirm")
def _d_ok(me, d, q, did): return decisions.confirm(me, did, d)


@route("POST", "decisions/{id}/replace")
def _d_rep(me, d, q, did): return decisions.replace(me, did, d)


@route("GET", "cards")
def _cards(me, d, q): return [{k: v for k, v in r.items() if k != "body"} for r in catalog.records(me)]


@route("POST", "cards")
def _c_add(me, d, q):
    r = catalog.add_record(me, d)
    indexes.rebuild("cards"); indexes.rebuild("topics")
    return r


@route("PATCH", "cards/{id}")
def _c_edit(me, d, q, rid):
    r = catalog.update_record(me, rid, d)
    indexes.rebuild("cards"); indexes.rebuild("topics")
    return r


@route("DELETE", "cards/{id}")
def _c_del(me, d, q, rid):
    catalog.delete_record(me, rid)
    indexes.rebuild("cards"); indexes.rebuild("topics")
    return {"ok": True}


@route("GET", "graph")
def _graph(me, d, q): return catalog.graph(me, q.get("focus"))


@route("GET", "topics")
def _topics(me, d, q): return [t | {"meaning": tags.load()["topics"].get(t["topic"], {}).get("meaning", "")} for t in catalog.all_topics(me)]


@route("POST", "tags")
def _tag(me, d, q): return {"tag": tags.approve(me, d.get("tag", ""), d.get("meaning", ""), d.get("keywords", []), d.get("kind", "topic"))}


# ---- add data ----
@route("GET", "sources")
def _src(me, d, q): return {"sources": sources.list_for(me), "drive": drive.status(me), "places": sources.places(me) if pp.can(me, "manage_bots") else []}


@route("GET", "browse")
def _browse(me, d, q): return sources.browse(me, q.get("path", ""), q.get("server", ""))


@route("POST", "sources/host")
def _s_host(me, d, q): return sources.add_host(me, d.get("path", ""), d.get("name", ""), d.get("access", "exec-only"), d.get("notes_access", "staff"), d.get("project", ""), d.get("notes", True))


@route("POST", "sources/ssh")
def _s_ssh(me, d, q): return sources.add_ssh(me, d.get("server", ""), d.get("path", ""), d.get("name", ""), d.get("access", "exec-only"), d.get("notes_access", "staff"), d.get("project", ""), d.get("notes", True))


@route("POST", "sources/browser")
def _s_browser(me, d, q): return sources.add_browser(me, d)


@route("POST", "sources/pair")
def _s_pair(me, d, q): return sources.pair_start(me, d.get("access", "exec-only"), d.get("name", ""))


@route("POST", "sources/{id}/refresh")
def _s_again(me, d, q, sid):
    sources.get_for(me, sid)
    if not pp.can(me, "add_record"):
        raise PermissionError("only project leads and the C-suite can do this")
    return sources.public(sources.refresh(sid))


@route("PATCH", "sources/{id}")
def _s_edit(me, d, q, sid): return sources.update(me, sid, d)


@route("DELETE", "sources/{id}")
def _s_del(me, d, q, sid): return sources.remove(me, sid) or {"ok": True}


@route("GET", "sources/{id}/files")
def _s_files(me, d, q, sid):
    sources.get_for(me, sid)
    want, rows = search.words(q.get("q", "")), sources.listing(sid)
    if want:
        rows = [r for r in rows if set(want) <= set(search.words(r[0]))]
    rows = sorted(rows, key=lambda r: -r[2])
    return {"total": len(rows), "files": [{"id": f"{sid}:{r[0]}", "path": r[0], "size": sources.files.size(r[1]), "date": datetime.fromtimestamp(r[2]).date().isoformat() if r[2] else "", "link": r[3]} for r in rows[:200]]}


@route("PUT", "drive")
def _drive_on(me, d, q): return drive.connect(me, d)


@route("DELETE", "drive")
def _drive_off(me, d, q): return drive.disconnect(me)


@route("POST", "drive/signin")
def _drive_signin(me, d, q): return drive.sign_in(me, d)


@route("POST", "drive/signin/finish")
def _drive_signin_done(me, d, q): return drive.finish_sign_in(me, d)


# ---- connect ----
@route("GET", "connect")
def _connect(me, d, q):
    boss = pp.can(me, "manage_bots")
    return {"agents": mcp.tokens_of(me), "engines": engines.all_status(fresh=bool(q.get("fresh"))) if boss else [], "default": engines.default(), "channels": channels.all_status(me) if boss else [],
            "channel_events": channels.EVENTS, "notes_ai": core.settings().get("extraction", "rules") == "model"}


@route("POST", "agents")
def _a_add(me, d, q): return mcp.create(me, d.get("label", ""))


@route("DELETE", "agents/{id}")
def _a_del(me, d, q, kid): return mcp.remove(me, kid) or {"ok": True}


@route("PUT", "engines/{id}")
def _e_on(me, d, q, e): return engines.connect(me, e, d)


@route("DELETE", "engines/{id}")
def _e_off(me, d, q, e): return engines.disconnect(me, e)


@route("POST", "engines/{id}/default")
def _e_def(me, d, q, e): return engines.set_default(me, e)


@route("POST", "notes-ai")
def _notes_ai(me, d, q):
    if not pp.can(me, "manage_bots"):
        raise PermissionError("only the C-suite can change this")
    core.update_settings(lambda s: s.__setitem__("extraction", "model" if d.get("on") else "rules"))
    core.audit(me["id"], "settings.notes-ai", str(bool(d.get("on"))))
    return {"on": bool(d.get("on"))}


@route("PUT", "channels/{id}")
def _ch_on(me, d, q, n): return channels.connect(me, n, d)


@route("DELETE", "channels/{id}")
def _ch_off(me, d, q, n): return channels.disconnect(me, n)


# ---- bots ----
@route("GET", "bots")
def _bots(me, d, q):
    last, out = bots.last_runs(), []
    for b in bots.load_all():
        if bots.visible(me, b):
            ok, why = bots.ready(b)
            lr = last.get(b["id"])
            show = lr and core.level_of(lr.get("audience", "staff")) <= pp.clearance(me)
            out.append(b | {"ready": ok, "why": why, "schedules": [s | {"words": _words(s["spec"])} for s in b.get("schedules", [])],
                            "last": {"started": lr["started"], "status": lr["status"], "text": (lr.get("output") or lr.get("error") or "")[:4000]} if show else None,
                            "checked": max([s["last_run"] for s in b.get("schedules", []) if s.get("last_run")] + [bots.checked(b["id"]) or ""], default="") or None,
                            "file": f"bots/{b['id']}/BOT.md", "text": bots._file(b["id"]).read_text(encoding="utf-8").split("---", 2)[-1].strip()})
    return out


def _words(spec):
    try:
        return sch.describe(spec)
    except ValueError:
        return spec


@route("POST", "bots")
def _b_add(me, d, q): return bots.create(me, d)


@route("PATCH", "bots/{id}")
def _b_edit(me, d, q, bid): return bots.update(me, bid, d)


@route("DELETE", "bots/{id}")
def _b_del(me, d, q, bid): return bots.delete(me, bid) or {"ok": True}


@route("POST", "bots/{id}/run")
def _b_run(me, d, q, bid):
    b = bots.get(bid)
    if not b or not bots.visible(me, b):
        raise KeyError(bid)
    if not pp.can(me, "run_bot"):
        raise PermissionError("you cannot run bots")
    return bots.run(b, d.get("task", ""), trigger="manual", role=me["tier"], level=pp.clearance(me))


@route("GET", "bots/{id}/runs")
def _b_runs(me, d, q, bid): return bots.runs(me, bid, 15)


@route("POST", "bots/{id}/schedules")
def _b_s_add(me, d, q, bid): return bots.set_schedule(me, bid, d)


@route("PATCH", "bots/{id}/schedules/{sid}")
def _b_s_edit(me, d, q, bid, sid): return bots.set_schedule(me, bid, d, sid)


@route("DELETE", "bots/{id}/schedules/{sid}")
def _b_s_del(me, d, q, bid, sid): return bots.delete_schedule(me, bid, sid) or {"ok": True}


@route("GET", "schedule")
def _sched(me, d, q):
    t, out = datetime.now(), []
    for _ in range(3):
        t = sch.next_run(q.get("spec", ""), t)
        if not t:
            break
        out.append(t.isoformat(timespec="minutes"))
    return {"words": sch.describe(q.get("spec", "")), "next": out}


class H(BaseHTTPRequestHandler):
    protocol_version, server_version, sys_version = "HTTP/1.1", "handoff", ""
    timeout = 900                                                             # a stalled connection is dropped, not kept for ever

    def _send(self, code, obj=None, raw=None, ctype="application/json; charset=utf-8", extra=()):
        body = raw if raw is not None else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        for k, v in (("Content-Type", ctype), ("Content-Length", str(len(body))), ("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Content-Security-Policy", CSP),
                     ("Cache-Control", "max-age=86400" if ctype == "font/woff2" else "no-store")) + tuple(extra):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _length(self, limit):
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if not 0 <= n <= limit:
            self.close_connection = True                                      # the body is not read, so this connection cannot be reused
            raise ValueError(f"too large (the limit is {limit // 1_000_000} MB)")
        return n

    def _body(self, limit=MAX_JSON):
        n = self._length(limit)
        d = json.loads(self.rfile.read(n) or b"{}") if n else {}
        if not isinstance(d, dict):
            raise ValueError("expected a JSON object")
        return d

    def _to_file(self) -> Path:
        n = self._length(MAX_UPLOAD)
        if not n:
            raise ValueError("that file is empty")
        fd, tmp = tempfile.mkstemp(prefix="upload-", dir=core.data_dir())
        with os.fdopen(fd, "wb") as f:
            while n > 0:
                part = self.rfile.read(min(n, 1 << 20))
                if not part:
                    break
                f.write(part)
                n -= len(part)
        if n > 0:
            os.unlink(tmp)
            self.close_connection = True
            raise ValueError("the upload was cut off. Try again")
        return Path(tmp)

    def _static(self, path):
        name = "index.html" if path == "/" else path[4:] if path.startswith("/ui/") else ""
        f = core.APP / "helper" / "connect.py" if path == "/connect.py" else UI / name
        if path != "/connect.py" and not re.fullmatch(r"[a-z0-9-]+\.(html|css|js|woff2|svg)", name) or not f.is_file():
            return self._send(404, {"error": "not found"})
        self._send(200, raw=f.read_bytes(), ctype="text/plain; charset=utf-8" if path == "/connect.py" else MIME[f.suffix[1:]])

    def _mcp(self, method):
        origin = self.headers.get("Origin")
        if origin and urlparse(origin).netloc != self.headers.get("Host"):     # a web page elsewhere must not be able to talk to this address
            return self._send(403, {"error": "not allowed from another site"})
        who = mcp.authenticate(self.headers.get("Authorization"))
        if not who:
            time.sleep(0.4)
            self.close_connection = True
            return self._send(401, {"error": "this connection key is missing or was removed"}, extra=(("WWW-Authenticate", "Bearer"),))
        if method != "POST":
            return self._send(405, {"error": "use POST"}, extra=(("Allow", "POST"),))
        try:
            msg = json.loads(self.rfile.read(self._length(MAX_JSON)) or b"null")
        except ValueError as e:
            return self._send(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": str(e)}})
        out = [r for r in (mcp.handle(*who, m) for m in msg) if r] if isinstance(msg, list) else mcp.handle(*who, msg)
        return self._send(200, out) if out else self._send(202, raw=b"")

    def _stream_chat(self, me, cid):
        """Progress as it happens: one JSON object per line. If the person closes the page, the answer is still finished and saved."""
        d = self._body()
        chat.get(me, cid)
        self.send_response(200)
        for k, v in (("Content-Type", "application/x-ndjson; charset=utf-8"), ("Cache-Control", "no-store"), ("X-Content-Type-Options", "nosniff"), ("Connection", "close")):
            self.send_header(k, v)
        self.end_headers()
        self.close_connection = True

        def emit(e):
            try:
                self.wfile.write(json.dumps(e, ensure_ascii=False).encode() + b"\n")
                self.wfile.flush()
            except OSError:
                pass
        try:
            chat.send(me, cid, d.get("text"), d.get("attached"), d.get("engine", ""), emit)
        except (ValueError, PermissionError) as e:
            emit({"type": "error", "error": str(e)})
        except Exception as e:  # noqa: BLE001
            print("ERROR chat", repr(e), flush=True)
            emit({"type": "error", "error": "Something went wrong. Please try again."})

    def _download(self, me, iid):
        """The original file, always as a download and never shown inside the app, so nothing in it can run here."""
        f = sources.original(me, iid)
        if not f:
            raise KeyError(iid)
        core.audit(me["id"], "file.download", iid[:200])
        with f.open("rb") as fh:
            n = os.fstat(fh.fileno()).st_size
            self.send_response(200)
            for k, v in (("Content-Type", "application/octet-stream"), ("Content-Length", str(n)), ("Content-Disposition", "attachment; filename*=UTF-8''" + quote(f.name)), ("X-Content-Type-Options", "nosniff"), ("Cache-Control", "no-store")):
                self.send_header(k, v)
            self.end_headers()
            while n > 0:
                part = fh.read(min(n, 1 << 20))
                if not part:
                    self.close_connection = True
                    break
                self.wfile.write(part)
                n -= len(part)

    def _upload(self, me, q):
        if not pp.can(me, "add_record"):
            self.close_connection = True
            raise PermissionError("only project leads and the C-suite can add files. Ask one of them to add it")
        tmp = self._to_file()
        try:
            if q.get("source"):
                return sources.add_browser_doc(me, q["source"], q.get("name", ""), tmp)
            with recording() as ch:
                r = sources.add_file(me, q.get("name", "file"), tmp, q.get("access", "staff"), q.get("project", ""))
            return r | {"undo": None if r.get("already") else actions.keep_undo(me, "Added " + r["title"], ch)}
        finally:
            tmp.unlink(missing_ok=True)

    def _go(self, method):
        u = urlparse(self.path)
        try:
            if u.path == "/mcp":
                return self._mcp(method)
            if not u.path.startswith("/api/"):
                return self._static(u.path) if method == "GET" else self._send(405, {"error": "not allowed"})
            path, q = u.path[5:], {k: v[0] for k, v in parse_qs(u.query).items()}
            if method == "POST" and path in ("pair", "push"):                 # the folder helper: a one-time code, or its own narrow key
                d = self._body(MAX_LIST)
                return self._send(200, sources.pair_claim(d.get("code", ""), d.get("host", ""), d.get("path", "")) if path == "pair" else sources.push(self.headers.get("X-Source", ""), d))
            if method == "POST" and path == "login":                           # a name and password; answered with a session
                d = self._body(MAX_JSON)
                try:
                    return self._send(200, {"token": pp.login(str(d.get("who", "")), str(d.get("secret", "")))})
                except ValueError as e:
                    time.sleep(0.6)
                    return self._send(401, {"error": str(e)})
                except PermissionError as e:
                    return self._send(429, {"error": str(e)})
            me = pp.authenticate(self.headers.get("X-Key", ""))
            if method == "POST" and path == "logout":
                pp.end_session(self.headers.get("X-Key", ""))
                return self._send(200, {"ok": True})
            if not me:
                time.sleep(0.4)
                self.close_connection = True
                return self._send(401, {"error": "please sign in"})
            if method == "POST" and path == "upload":
                return self._send(200, self._upload(me, q))
            m = re.fullmatch(r"chats/([^/]+)/send", path)
            if method == "POST" and m:
                return self._stream_chat(me, m[1])
            m = re.fullmatch(r"file/([^/]+)", path)
            if method == "GET" and m:
                return self._download(me, unquote(m[1]))
            for meth, rx, fn in ROUTES:
                hit = rx.match(path) if meth == method else None
                if hit:
                    d = self._body(MAX_LIST if path == "sources/browser" else MAX_JSON) if method != "GET" else {}
                    return self._send(200, fn(me, d, q, *map(unquote, hit.groups())))
            raise KeyError(path)
        except PermissionError as e:
            self._send(403, {"error": str(e)[:1].upper() + str(e)[1:]})
        except KeyError:
            self._send(404, {"error": "That is not here, or you may not see it"})
        except ValueError as e:
            self._send(400, {"error": str(e)[:1].upper() + str(e)[1:]})
        except (ConnectionError, TimeoutError):
            self.close_connection = True                                      # the browser went away
        except Exception as e:  # noqa: BLE001
            print("ERROR", method, u.path, repr(e), flush=True)
            self._send(500, {"error": "Something went wrong on the server"})

    def do_GET(self): self._go("GET")
    def do_POST(self): self._go("POST")
    def do_PATCH(self): self._go("PATCH")
    def do_PUT(self): self._go("PUT")
    def do_DELETE(self): self._go("DELETE")

    def log_message(self, fmt, *a):
        print(self.log_date_time_string(), self.address_string(), re.sub(r"\?\S*", "", fmt % a), flush=True)      # no search words or file names in the log


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        if not isinstance(sys.exc_info()[1], OSError):                         # a browser closing a connection is not an error
            super().handle_error(request, client_address)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bind", required=True)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-scheduler", action="store_true")
    a = ap.parse_args()
    for f in core.data_dir().glob("upload-*"):                                # left over from an interrupted upload
        f.unlink(missing_ok=True)
    seed.run()
    directory.ensure()
    if not a.no_scheduler:
        scheduler.start()
    srv = Server((a.bind, a.port), H)
    print(f"Handoff on http://{a.bind}:{a.port}/  data: {core.data_dir()}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
