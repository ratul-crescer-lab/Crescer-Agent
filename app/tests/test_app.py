"""Checks for chat, adding data, connecting agents, and what each person and each AI may see.
Run from app/:  python -I -m unittest discover -s tests
Uses a real web server on this machine and a stand-in AI server that answers what the test tells it to. Nothing goes to the internet."""
import http.client, json, os, re, subprocess, sys, threading, time, unittest, urllib.error, urllib.request, zipfile
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_phase1 import APP, Base  # noqa: E402


class FakeAI(BaseHTTPRequestHandler):
    """Speaks the OpenAI-style protocol the company model server speaks. `script` holds the next replies."""
    script, seen = [], []

    def _out(self, obj, code=200):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_GET(self): self._out({"data": [{"id": "test-model"}]})

    def do_POST(self):
        FakeAI.seen.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        r = FakeAI.script.pop(0) if FakeAI.script else "Nothing scripted."
        if isinstance(r, str) and r.startswith("SLOW:"):                 # a model that is still starting up
            time.sleep(float(r[5:])); r = "late"
        self._out({"choices": [{"message": {"content": r}}]} if r is not None else {"error": {"message": "overloaded"}}, 200 if r is not None else 503)

    def log_message(self, *a): pass


def note_with(task):
    """The sample Gemini note with one task line swapped, so it does not merge with the sample tasks."""
    t = next((APP / "sample-notes").glob("*Review*Gemini.md")).read_text(encoding="utf-8")
    return re.sub(r"Run ground classification baseline:[^\n]*", task + ": Use the small boat and log every pass.", t)


def serve(handler):
    from handoff.server import Server
    s = Server(("127.0.0.1", 0), handler)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return s, f"http://127.0.0.1:{s.server_address[1]}"


class App(Base):
    ai_on = True

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from handoff import core, engines, server
        FakeAI.script, FakeAI.seen = [], []
        cls.ai, cls.ai_url = serve(FakeAI)
        conf = core.config() | {"allowed_endpoints": [cls.ai_url] if cls.ai_on else []}
        cls._conf = core.config
        core.config = lambda: conf
        engines._seen.clear()
        server.H.log_message = lambda *a: None
        cls.srv, cls.url = serve(server.H)
        cls.data = cls.tmp / "survey"
        (cls.data / "reports").mkdir(parents=True)
        (cls.data / "lines").mkdir()
        (cls.data / "reports" / "harbour plan.md").write_text("# Harbour plan\nThe dredging starts at berth seven in March.", encoding="utf-8")
        (cls.data / "lines" / "L001_20261003.xtf").write_bytes(b"\0" * 5000)
        (cls.data / ".env").write_text("SECRET=abc", encoding="utf-8")
        (cls.data / "id_rsa").write_text("PRIVATE", encoding="utf-8")
        os.environ["HANDOFF_BROWSE"] = str(cls.tmp)
        cls.key = {}
        for who in ("geoff", "ratul", "pratyaksh"):
            cls.key[who] = cls.pp.reset_key(cls.by["geoff"], who)
        pid, cls.key["lab"] = cls.pp.add(cls.by["geoff"], "Lee Label", "labeller")

    @classmethod
    def tearDownClass(cls):
        cls.core.config = cls._conf
        os.environ.pop("HANDOFF_BROWSE", None)
        cls.srv.shutdown(); cls.ai.shutdown()
        cls.srv.server_close(); cls.ai.server_close()
        super().tearDownClass()

    def raw(self, who, method, path, body=None):
        """A request whose reply is not JSON: (status, bytes, headers)."""
        c = http.client.HTTPConnection(*self.srv.server_address)
        c.request(method, path, body, {"X-Key": self.key[who]})
        r = c.getresponse(); out = (r.status, r.read(), r.headers); c.close()
        return out

    def call(self, who, method, path, body=None, raw=None, headers=None, base="/api/"):
        data = raw if raw is not None else json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.url + base + path, data, {"X-Key": self.key.get(who, who), **(headers or {})}, method=method)
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                t = r.read()
                return r.status, json.loads(t) if t else None
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def ok(self, *a, **k):
        code, out = self.call(*a, **k)
        self.assertEqual(code, 200, out)
        return out

    def say(self, who, text, script=(), chat=None, **kw):
        FakeAI.script[:] = script
        cid = chat or self.ok(who, "POST", "chats", {})["id"]
        req = urllib.request.Request(f"{self.url}/api/chats/{cid}/send", json.dumps({"text": text, **kw}).encode(), {"X-Key": self.key[who]}, method="POST")
        with urllib.request.urlopen(req, timeout=60) as r:
            ev = [json.loads(x) for x in r.read().splitlines()]
        done = [e for e in ev if e["type"] == "done"]
        self.assertTrue(done, ev)
        return cid, done[0]["message"], ev


class TestChat(App):
    def test_answers_with_sources_and_live_steps(self):
        cid, m, ev = self.say("geoff", "What about the ground classification baseline?", ['{"action": "tasks.list", "args": {"status": "all"}}', "The baseline run is done [task-0001]."])
        self.assertIn("[task-0001]", m["text"])
        self.assertEqual(m["sources"][0]["id"], "task-0001")
        self.assertTrue(any("Looked at all tasks" in s["say"] for s in m["steps"]))
        self.assertIn("step", [e["type"] for e in ev])
        sent = FakeAI.seen[-2]["messages"]
        self.assertIn("Never invent", sent[0]["content"])                              # the rules come from workflows/chat/CONTEXT.md
        self.assertIn("Possibly related", sent[-1]["content"])                         # it is given related items even if it never asks
        self.assertEqual(self.ok("geoff", "GET", f"chats/{cid}")["messages"][-1]["text"], m["text"])

    def test_stop_works_while_the_model_is_still_thinking(self):
        FakeAI.script[:] = ["SLOW:8"]
        cid = self.ok("geoff", "POST", "chats", {})["id"]
        out, began = [], time.time()
        t = threading.Thread(target=lambda: out.append(self.say("geoff", "what is going on", ["SLOW:8"], chat=cid)))
        t.start(); time.sleep(1.5)
        self.assertTrue(self.ok("geoff", "GET", f"chats/{cid}")["running"] is not None)
        self.ok("geoff", "POST", f"chats/{cid}/stop", {})
        t.join(5)
        self.assertFalse(t.is_alive()); self.assertLess(time.time() - began, 6)
        self.assertEqual(out[0][1]["text"], "Stopped.")
        self.assertIsNone(self.ok("geoff", "GET", f"chats/{cid}").get("running"))             # the chat is free again at once

    def test_chats_are_private(self):
        cid, _, _ = self.say("geoff", "hello there", ["Hi."])
        self.assertEqual(self.call("ratul", "GET", f"chats/{cid}")[0], 404)
        self.assertNotIn(cid, [c["id"] for c in self.ok("ratul", "GET", "chats")])
        self.assertFalse([f for f in self.root.rglob("c-*.json")])                     # never in the shared folder

    def test_task_from_chat_and_undo(self):
        cid, m, _ = self.say("geoff", "Ask Sachin to check the tide tables by Friday", ['{"action":"task.add","args":{"title":"Check the tide tables","owner":"Sachin","due":"Friday"}}', "Done. I gave it to Sachin."])
        step = next(s for s in m["steps"] if s["undo"])
        t = next(t for t in self.ok("geoff", "GET", "tasks") if t["title"] == "Check the tide tables")
        self.assertEqual(t["owner"], "sachin"); self.assertTrue(t["due"])
        self.assertEqual(self.call("ratul", "POST", f"undo/{step['undo']}", {})[0], 404)          # someone else cannot undo it
        self.ok("geoff", "POST", f"chats/{cid}/undo/{step['undo']}", {})
        self.assertFalse([t for t in self.ok("geoff", "GET", "tasks") if t["title"] == "Check the tide tables"])

    def test_undo_refused_after_someone_changed_it(self):
        _, m, _ = self.say("geoff", "task", ['{"action":"task.add","args":{"title":"Edited later","owner":"me"}}', "ok"])
        t = next(t for t in self.ok("geoff", "GET", "tasks") if t["title"] == "Edited later")
        self.ok("geoff", "PATCH", f"tasks/{t['id']}", {"status": "done"})
        code, out = self.call("geoff", "POST", f"undo/{m['steps'][-1]['undo']}", {})
        self.assertEqual(code, 400); self.assertIn("changed since", out["error"])

    def test_member_cannot_do_more_through_chat(self):
        _, m, _ = self.say("ratul", "give Geoff a task", ['{"action":"task.add","args":{"title":"Sneaky","owner":"Geoff"}}', '{"action":"folder.add","args":{"path":"/"}}', "I could not."])
        self.assertTrue(all(not s["ok"] for s in m["steps"] if s["say"].startswith("Could not")))
        self.assertEqual(sum("Could not do" in s["say"] for s in m["steps"]), 2)
        self.assertFalse([t for t in self.ok("geoff", "GET", "tasks") if t["title"] == "Sneaky"])

    def test_restricted_never_reaches_a_member_prompt(self):
        FakeAI.seen.clear()
        _, m, _ = self.say("ratul", "compensation bands salary hiring analyst", ['{"action":"find","args":{"query":"compensation bands"}}', "I could not find that."])
        blob = json.dumps(FakeAI.seen)
        self.assertNotIn("compensation bands for", blob.lower().replace("query", ""))
        self.assertNotIn("Q4 compensation", blob)
        _, m, _ = self.say("geoff", "compensation bands", ["x"])
        self.assertIn("Q4 compensation", json.dumps(FakeAI.seen[-1]))                              # an executive does get it, on the company model

    def test_confirm_is_needed_and_runs_once(self):
        from handoff import decisions
        dr = next(d for d in decisions.drafts_for(self.by["geoff"]) if d["title"] == "Run a baseline before tuning")
        cid, m, _ = self.say("geoff", "confirm the baseline decision", ['{"action":"decision.confirm","args":{"id":"%s","tags":"las-files"}}' % dr["id"], "Press Confirm if you agree."])
        card = m["cards"][0]
        self.assertEqual(card["state"], "waiting")
        self.assertEqual(self.ok("geoff", "GET", "decisions")["decisions"], [])                   # nothing recorded yet
        self.assertEqual(self.ok("geoff", "POST", f"chats/{cid}/cards/{card['id']}", {"yes": True})["state"], "done")
        self.assertEqual(len(self.ok("geoff", "GET", "decisions")["decisions"]), 1)
        self.assertEqual(self.call("geoff", "POST", f"chats/{cid}/cards/{card['id']}", {"yes": True})[0], 400)

    def test_made_up_ids_are_pointed_out(self):
        _, m, _ = self.say("geoff", "anything", ["See [task-9999] for that."])
        self.assertIn("there is no such item", m["text"])

    def test_still_works_when_the_ai_does_not_answer(self):
        _, m, _ = self.say("geoff", "Show my overdue tasks", [None])
        self.assertTrue(any("did not answer" in s["say"] for s in m["steps"]))
        self.assertIn("plain search", m["text"])

    def test_bad_input(self):
        cid = self.ok("geoff", "POST", "chats", {})["id"]
        self.assertEqual(self.call("geoff", "GET", "chats/..%2F..%2Fsettings")[0], 404)
        self.assertEqual(self.call("nokey", "GET", "chats")[0], 401)
        self.assertEqual(self.call("geoff", "POST", f"chats/{cid}/cards/none", {"yes": True})[0], 404)


class TestOutsideAI(App):
    """Claude and OpenAI get staff-level material only, whoever is asking, and nothing from earlier restricted talk."""
    def setUp(self):
        from handoff import core, net
        self.net, self.real, self.sent = net, net._open, []
        core.write_secret("engine-claude", {"api_key": "sk-test-1234567890"})
        core.update_settings(lambda s: s.setdefault("engines", {}).__setitem__("claude", {"on": True}))

        def fake(req, timeout=0):
            if "api.anthropic.com" not in req.full_url:
                return self.real(req, timeout=timeout)
            import io
            if req.full_url.endswith("/v1/messages"):
                self.sent.append(json.loads(req.data)); self.head = req.headers
                return io.BytesIO(b'{"content":[{"type":"text","text":"Answer."}],"stop_reason":"end_turn"}')
            return io.BytesIO(b'{"data":[{"id":"claude-opus-5-5","created_at":"2026-09-01"}]}')
        net._open = fake

    def tearDown(self):
        self.net._open = self.real

    def test_level_cap_and_history(self):
        cid, m, _ = self.say("geoff", "What are the compensation bands?", ["The bands are SECRET-BANDS [doc-0002]."])
        _, m2, _ = self.say("geoff", "And the compensation bands again?", chat=cid, engine="claude")
        self.assertEqual(m2["engine"], "Claude")
        blob = json.dumps(self.sent[-1])
        for leak in ("SECRET-BANDS", "Q4 compensation", "Draft compensation", "What are the compensation bands?"):
            self.assertNotIn(leak, blob)
        self.assertEqual(self.sent[-1]["model"], "claude-opus-5-5")
        self.assertEqual(self.sent[-1]["messages"][0]["role"], "user")
        self.assertNotIn("sk-test", json.dumps(self.ok("geoff", "GET", "connect")))

    def test_redirects_and_public_addresses_refused(self):
        self.assertFalse(self.net.is_private("http://8.8.8.8"))
        with self.assertRaises(self.net.NetError):
            self.net.request("http://8.8.8.8/v1/models")
        with self.assertRaises(self.net.NetError):
            self.net.request("https://evil.example/v1", hosts={"api.anthropic.com"})
        code, out = self.call("geoff", "PUT", "engines/local", {"url": "http://8.8.8.8:80"})
        self.assertEqual(code, 400); self.assertIn("own network", out["error"])

    def test_only_c_suite_connects_ai(self):
        self.assertEqual(self.call("ratul", "PUT", "engines/claude", {"api_key": "x", "agree": True})[0], 403)
        self.assertEqual(self.call("geoff", "PUT", "engines/claude", {"api_key": "x"})[0], 400)          # must agree first
        self.assertEqual(self.ok("geoff", "PUT", "engines/local", {"url": self.ai_url})["ready"], True)


class TestNoAI(App):
    ai_on = False

    def test_plain_rules(self):
        _, m, _ = self.say("geoff", "Add a task for Ratul to count the buoys by Friday")
        self.assertIn("Count the buoys", m["text"])
        _, m, _ = self.say("geoff", "Which tasks have no owner?")
        self.assertIn("Maria" if "Maria" in m["text"] else "task-", m["text"])
        _, m, _ = self.say("geoff", "LAS tile set")
        self.assertIn("LAS tile set", m["text"]); self.assertIn("No AI is connected", m["text"])
        note = "Title: Harbour sync\nDate: 2026-12-08\nAttendees: Geoff, Ratul\n\nSummary\nWe talked about the harbour survey and what is next for the team this week.\n\nNext steps\n- [Ratul] Send the harbour line plan by Friday\n- [Sachin] Check the sonar cable\n"
        _, m, _ = self.say("geoff", note)
        self.assertIn("2 new tasks", m["text"])
        _, m, _ = self.say("geoff", f"Please connect {self.data}")
        self.assertEqual(m["cards"][0]["action"], "folder.add")


class TestData(App):
    def up(self, who, name, data, **q):
        return self.call(who, "POST", "upload?" + "&".join(f"{k}={quote(str(v), safe='')}" for k, v in {"name": name, **q}.items()), raw=data)

    def test_upload_document_then_find_and_read_it(self):
        code, r = self.up("geoff", "Berth survey plan.txt", b"The berth survey covers the western quay and needs two LAS passes.")
        self.assertEqual(code, 200, r)
        self.assertTrue((self.root / "inbox" / "Berth survey plan.txt").exists())
        self.assertEqual(self.ok("ratul", "GET", "search?q=western%20quay")[0]["id"], r["id"])
        self.assertIn("western quay", self.ok("ratul", "GET", "item/" + r["id"])["text"])
        self.assertTrue(self.up("geoff", "copy.txt", b"The berth survey covers the western quay and needs two LAS passes.")[1]["already"])
        self.ok("geoff", "POST", "undo/" + r["undo"], {})
        self.assertFalse((self.root / "inbox" / "Berth survey plan.txt").exists())
        self.assertEqual(self.call("geoff", "GET", "item/" + r["id"])[0], 404)

    def test_office_files_are_read(self):
        f = self.tmp / "a.docx"
        with zipfile.ZipFile(f, "w") as z:
            z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>Mooring chain inspection</w:t></w:r></w:p></w:body></w:document>')
        r = self.up("pratyaksh", "chain.docx", f.read_bytes())[1]
        self.assertIn("Mooring chain", self.ok("geoff", "GET", "item/" + r["id"])["text"])

    def test_upload_rules(self):
        self.assertEqual(self.up("ratul", "x.txt", b"hi")[0], 403)
        self.assertEqual(self.up("geoff", "id_rsa", b"hi")[0], 400)
        self.assertEqual(self.up("pratyaksh", "x.txt", b"hello there", access="exec-only")[0], 403)      # not above their own level
        r = self.up("pratyaksh", "../../evil.txt", b"path trick about canals")[1]
        self.assertTrue((self.root / "inbox" / "evil.txt").exists())
        r = self.up("geoff", "pay.txt", b"The salary review is on Monday.")[1]
        self.assertTrue(r["restricted"])
        self.assertEqual(self.call("ratul", "GET", "item/" + r["id"])[0], 404)

    def test_meeting_note_upload_makes_tasks(self):
        src = note_with("Map the northern channel")
        r = self.up("geoff", "Channel review - 2026_12_09 10_00 - Notes by Gemini.md", src.encode())[1]
        self.assertEqual(r["kind"], "meeting", r)
        self.assertTrue(any(t["title"] == "Map the northern channel" for t in self.ok("ratul", "GET", "tasks")))
        self.ok("geoff", "POST", "undo/" + r["undo"], {})
        self.assertFalse(any(t["title"] == "Map the northern channel" for t in self.ok("ratul", "GET", "tasks")))

    def test_folder_on_this_machine(self):
        self.assertEqual(self.call("ratul", "GET", "browse")[0], 403)
        b = self.ok("geoff", "GET", "browse?path=" + quote(str(self.data)))
        self.assertEqual([d["name"] for d in b["dirs"]], ["lines", "reports"]); self.assertEqual(b["files"], 0)      # key files are not even counted
        for bad in ("/etc", str(APP), str(self.data / ".." / ".." / ".."), "relative"):
            self.assertEqual(self.call("geoff", "POST", "sources/host", {"path": bad})[0], 400, bad)
        self.assertEqual(self.call("geoff", "POST", "sources/host", {"path": str(self.core.data_dir())})[0], 400)
        before = sorted((p.name, p.stat().st_mtime_ns) for p in self.data.rglob("*"))
        s = self.ok("geoff", "POST", "sources/host", {"path": str(self.data), "access": "leads"})
        self.assertEqual((s["files"], s["readable"]), (2, 1))
        self.assertEqual(before, sorted((p.name, p.stat().st_mtime_ns) for p in self.data.rglob("*")))               # nothing in it was touched
        hit = self.ok("pratyaksh", "GET", "search?q=dredging%20berth")[0]
        self.assertEqual(hit["id"], f"{s['id']}:reports/harbour plan.md")
        self.assertIn("berth seven", self.ok("pratyaksh", "GET", "item/" + quote(hit["id"], safe=""))["text"])
        self.assertTrue(any(h["title"] == "L001_20261003.xtf" for h in self.ok("geoff", "GET", "search?q=xtf%20L001")))
        self.assertEqual(self.ok("ratul", "GET", "search?q=dredging%20berth"), [])                                   # members do not see a leads folder
        self.assertEqual(self.call("ratul", "GET", "item/" + quote(hit["id"], safe=""))[0], 404)
        for trick in ("../secret.txt", ".env", "id_rsa"):
            self.assertEqual(self.call("geoff", "GET", "item/" + quote(f"{s['id']}:{trick}", safe=""))[0], 404)
        self.assertNotIn("harbour", (self.root / "knowledge" / "cards" / "INDEX.md").read_text(encoding="utf-8").lower())
        self.ok("geoff", "PATCH", "sources/" + s["id"], {"access": "staff"})
        self.assertTrue(self.ok("ratul", "GET", "search?q=dredging%20berth"))
        self.ok("geoff", "DELETE", "sources/" + s["id"])
        self.assertTrue((self.data / "reports" / "harbour plan.md").exists())
        self.assertEqual(self.ok("geoff", "GET", "search?q=dredging%20berth"), [])

    def test_notes_dropped_in_a_connected_folder(self):
        d = self.tmp / "notes"; d.mkdir()
        s = self.ok("geoff", "POST", "sources/host", {"path": str(d), "access": "exec-only", "notes_access": "leads"})
        (d / "Jetty sync.txt").write_text("Title: Jetty sync\nDate: 2026-12-09\nAttendees: Geoff\n\nNext steps\n- [Ratul] Measure the jetty depth\n", encoding="utf-8")
        self.ok("geoff", "POST", f"sources/{s['id']}/refresh", {})
        t = next(t for t in self.ok("geoff", "GET", "tasks") if "jetty" in t["title"].lower())
        self.assertEqual(t["access"], "leads")                                                                       # the level chosen for notes is kept
        self.assertFalse([t for t in self.ok("ratul", "GET", "tasks") if "jetty" in t["title"].lower()])
        n = len(self.ok("geoff", "GET", "meetings"))
        (d / "Jetty sync.txt").write_text((d / "Jetty sync.txt").read_text() + "- [Sachin] Book the boat\n", encoding="utf-8")
        os.utime(d / "Jetty sync.txt", (2e9, 2e9))
        self.ok("geoff", "POST", f"sources/{s['id']}/refresh", {})
        self.assertEqual(n, len(self.ok("geoff", "GET", "meetings")))                                                # edited note updates its meeting
        self.assertTrue([t for t in self.ok("geoff", "GET", "tasks") if "boat" in t["title"].lower()])

    def test_folder_from_a_browser(self):
        s = self.ok("pratyaksh", "POST", "sources/browser", {"name": "Laptop docs", "access": "staff", "files": [["plans/anchor.md", 40, 1760000000], ["big/line.xtf", 9 * 10 ** 9, 1760000000], [".ssh/id_rsa", 1, 0], ["../up.txt", 1, 0]]})
        self.assertEqual(s["files"], 2)
        self.assertTrue(self.up("pratyaksh", "plans/anchor.md", b"Anchor spacing is forty metres.", source=s["id"])[1]["ok"])
        self.assertEqual(self.up("pratyaksh", "plans/other.md", b"x", source=s["id"])[0], 404)                         # only files that were listed
        self.assertTrue(self.ok("ratul", "GET", "search?q=anchor%20spacing"))

    def test_folder_from_another_server(self):
        self.assertEqual(self.call("pratyaksh", "POST", "sources/pair", {})[0], 403)
        code = self.ok("geoff", "POST", "sources/pair", {"access": "staff", "name": "Bali lines"})["code"]
        script = urllib.request.urlopen(self.url + "/connect.py").read()
        f = self.tmp / "helper.py"; f.write_bytes(script)
        r = subprocess.run([sys.executable, str(f), self.url, code, str(self.data), "--once"], capture_output=True, text=True, timeout=60)
        self.assertIn("sent 2 file names", r.stdout, r.stderr)
        s = next(s for s in self.ok("ratul", "GET", "sources")["sources"] if s["name"] == "Bali lines")
        self.assertEqual(s["files"], 2)
        r = subprocess.run([sys.executable, str(f), self.url, code, str(self.data), "--once"], capture_output=True, text=True, timeout=60)
        self.assertIn("already used", r.stderr)                                                                       # a code works once
        self.assertEqual(self.call("x", "POST", "push", {"files": []}, headers={"X-Source": "wrong"})[0], 403)
        self.assertNotIn("key_hash", json.dumps(self.ok("geoff", "GET", "sources")))


class TestDrive(App):
    def test_shared_folder_and_gemini_note(self):
        from handoff import drive, sources
        note = note_with("Chart the reef edge")
        items = [{"id": "F1", "name": "Field docs", "mimeType": drive.FOLDER}, {"id": "A1", "name": "Reef plan", "mimeType": "application/vnd.google-apps.document", "parents": ["F1"], "modifiedTime": "2026-12-01T00:00:00Z", "webViewLink": "https://docs.google.com/a"},
                 {"id": "N1", "name": "Reef sync - 2026_12_10 09_00 - Notes by Gemini", "mimeType": "application/vnd.google-apps.document", "parents": ["F1"], "modifiedTime": "2026-12-10T00:00:00Z"}]
        calls = []

        def fake(url, data=None, headers=None, raw=False, hosts=None, **k):
            calls.append(url); self.assertEqual(hosts, drive.HOSTS)
            if raw:
                return note.encode() if "/N1/" in url else b"The reef plan uses two boats."
            return {"files": items}
        real, tok = drive.request, drive._token
        drive.request, drive._token = fake, lambda sa: "T"
        try:
            key = json.dumps({"type": "service_account", "client_email": "agent@x.iam.gserviceaccount.com", "private_key": "-----BEGIN PRIVATE KEY-----x"})
            self.assertEqual(self.call("ratul", "PUT", "drive", {"key_file": key})[0], 403)
            self.assertEqual(self.call("geoff", "PUT", "drive", {"key_file": "{}"})[0], 400)
            st = self.ok("geoff", "PUT", "drive", {"key_file": key, "access": "staff"})
            self.assertEqual((st["email"], st["source"]["files"]), ("agent@x.iam.gserviceaccount.com", 2))
            self.assertNotIn("BEGIN", json.dumps(st))
            self.assertTrue(any(t["title"] == "Chart the reef edge" for t in self.ok("ratul", "GET", "tasks")))
            hit = next(h for h in self.ok("ratul", "GET", "search?q=reef%20plan") if h["kind"] == "file" and "plan" in h["title"].lower())
            self.assertIn("two boats", self.ok("ratul", "GET", "item/" + quote(hit["id"], safe=""))["text"])
            n = sum("/N1/" in c for c in calls)
            sources.refresh(st["source"]["id"])
            self.assertEqual(n, sum("/N1/" in c for c in calls))                         # the same version is fetched once
            self.ok("geoff", "DELETE", "drive")
            self.assertEqual(self.core.read_secret("google"), {})
        finally:
            drive.request, drive._token = real, tok


class TestOwnAgent(App):
    """A person's own Claude Code, Codex or Hermes, over MCP."""
    def rpc(self, key, method, params=None, **h):
        code, out = self.call("x", "POST", "mcp", {"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}, headers={"Authorization": "Bearer " + key, **h}, base="/")
        return code, (out or {}).get("result", out)

    def test_connect_search_and_limits(self):
        k = self.ok("geoff", "POST", "agents", {"label": "Claude Code"})
        code, r = self.rpc(k["key"], "initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
        self.assertEqual((code, r["protocolVersion"], r["serverInfo"]["name"]), (200, "2025-06-18", "crescer"))
        tools = {t["name"] for t in self.rpc(k["key"], "tools/list")[1]["tools"]}
        self.assertLessEqual({"find", "read", "tasks_list", "task_add"}, tools)
        self.assertFalse({"decision_confirm", "message_send", "folder_add", "bot_create"} & tools)            # those need a person in the app
        r = self.rpc(k["key"], "tools/call", {"name": "find", "arguments": {"query": "LAS tile set"}})[1]
        self.assertIn("[dst-0001]", r["content"][0]["text"])
        r = self.rpc(k["key"], "tools/call", {"name": "find", "arguments": {"query": "compensation bands"}})[1]
        self.assertNotIn("Q4 compensation", r["content"][0]["text"])                                           # even for an executive: staff level only
        self.assertTrue(self.rpc(k["key"], "tools/call", {"name": "message_send", "arguments": {"text": "x"}})[1]["isError"])
        self.assertEqual(self.rpc("crescer_wrong", "tools/list")[0], 401)
        self.assertEqual(self.rpc(k["key"], "tools/list", Origin="http://evil.example")[0], 403)
        self.assertNotIn(k["key"], (self.core.data_dir() / "agent-keys.json").read_text())
        self.assertEqual(self.call("ratul", "DELETE", "agents/" + k["id"])[0], 404)
        self.ok("geoff", "DELETE", "agents/" + k["id"])
        self.assertEqual(self.rpc(k["key"], "tools/list")[0], 401)
        self.assertEqual(self.call("lab", "POST", "agents", {})[0], 403)

    def test_notification_gets_no_body(self):
        k = self.ok("ratul", "POST", "agents", {"label": "Codex"})["key"]
        code, out = self.call("x", "POST", "mcp", {"jsonrpc": "2.0", "method": "notifications/initialized"}, headers={"Authorization": "Bearer " + k}, base="/")
        self.assertEqual((code, out), (202, None))


class TestServer(App):
    def test_static_files_are_limited(self):
        for p in ("/ui/../config.json", "/ui/%2e%2e/config.json", "/config.json", "/handoff/core.py"):
            c = http.client.HTTPConnection(*self.srv.server_address); c.request("GET", p)
            self.assertEqual(c.getresponse().status, 404, p); c.close()
        self.assertEqual(urllib.request.urlopen(self.url + "/").status, 200)

    def test_actions_page_matches_the_code(self):
        from handoff import actions
        doc = (APP.parent / "ACTIONS.md") if (APP.parent / "ACTIONS.md").exists() else Path(os.environ["HANDOFF_RULES"]) / "ACTIONS.md"
        rows = {m[1]: m[2] for m in re.finditer(r"^\| `([\w.]+)` \|.*\| ([^|]+) \|$", doc.read_text(encoding="utf-8"), re.M)}
        self.assertEqual(set(rows), set(actions.ACTIONS))
        for name, a in actions.ACTIONS.items():
            self.assertEqual("Confirm" in rows[name], a["confirm"], name)

    def test_messaging_needs_confirm_and_a_level(self):
        from handoff import channels
        sent = []
        real = channels.request
        channels.request = lambda url, data=None, headers=None, **k: sent.append(data) or {"ok": True}
        try:
            self.assertEqual(self.call("geoff", "PUT", "channels/slack", {"channel": "#x"})[0], 400)
            self.ok("geoff", "PUT", "channels/slack", {"token": "xoxb-123456789", "channel": "#general"})
            self.assertNotIn("xoxb-1234", json.dumps(self.ok("geoff", "GET", "connect")))
            self.assertEqual(channels.deliver("pay news", "exec-only", "digest"), [])
            cid, m, _ = self.say("geoff", "tell everyone lunch is at noon", ['{"action":"message.send","args":{"text":"Lunch is at noon"}}', "Press Confirm."])
            self.assertEqual(len(sent), 1)                                                                     # only the connection test so far
            self.ok("geoff", "POST", f"chats/{cid}/cards/{m['cards'][0]['id']}", {"yes": True})
            self.assertEqual(sent[-1]["text"], "Lunch is at noon")
        finally:
            channels.request = real

    def test_each_place_gets_a_brief_for_its_own_level(self):
        from handoff import bots, channels
        sent, real = [], channels.request
        channels.request = lambda url, data=None, headers=None, **k: sent.append(data) or {"ok": True}
        try:
            for level, sees in (("staff", False), ("exec-only", True)):
                self.ok("geoff", "PUT", "channels/slack", {"token": "xoxb-123456789", "channel": "#general", "max_access": level, "events": ["digest"]})
                self.ok("geoff", "POST", "tasks", {"title": "Settle the salary round " + level, "owner": "unassigned", "access": "exec-only"})
                self.assertEqual(bots.run(bots.get("morning-brief"))["status"], "ok")
                self.assertIn("open task", sent[-1]["text"])
                self.assertEqual("Settle the salary round" in sent[-1]["text"], sees)
        finally:
            self.ok("geoff", "DELETE", "channels/slack")
            channels.request = real

    def test_downloading_the_original(self):
        r = json.loads(self.raw("geoff", "POST", "/api/upload?name=tank%20plan.md&access=leads", b"# Tank plan\nFill it on Monday.")[1])
        st, body, head = self.raw("pratyaksh", "GET", "/api/file/" + r["id"])
        self.assertEqual((st, body[:11]), (200, b"# Tank plan"))
        self.assertIn("attachment", head["Content-Disposition"])
        self.assertEqual(self.raw("ratul", "GET", "/api/file/" + r["id"])[0], 404)                            # below the level it was filed at
        s = self.ok("geoff", "POST", "sources/host", {"path": str(self.data), "access": "staff"})
        self.assertEqual(self.raw("ratul", "GET", f"/api/file/{s['id']}:reports%2Fharbour%20plan.md")[1][:9], b"# Harbour"[:9])
        for bad in (".env", "..%2F..%2Fdata%2Fauth.json", "reports%2F..%2F.env", "nothing.txt"):
            self.assertEqual(self.raw("geoff", "GET", f"/api/file/{s['id']}:{bad}")[0], 404, bad)
        c = self.ok("geoff", "POST", "cards", {"title": "Sneaky", "type": "doc", "location": {"kind": "vault", "path": "inbox/../../data/auth.json"}})
        self.assertEqual(self.raw("geoff", "GET", "/api/file/" + c["id"])[0], 404)                            # a typed-in path cannot reach outside the inbox
        self.ok("geoff", "DELETE", "sources/" + s["id"])

    def test_lead_gives_out_unowned_tasks_and_labeller_sees_nobody(self):
        t = self.ok("geoff", "POST", "tasks", {"title": "Sort the cable drum", "owner": "unassigned"})
        self.assertEqual(self.call("ratul", "PATCH", "tasks/" + t["id"], {"owner": "ratul"})[0], 403)
        self.assertEqual(self.call("pratyaksh", "PATCH", "tasks/" + t["id"], {"owner": "geoff"})[0], 403)
        self.assertEqual(self.ok("pratyaksh", "PATCH", "tasks/" + t["id"], {"owner": "ratul"})["status"], "open")
        me = self.ok("lab", "GET", "me")
        self.assertEqual(([p["name"] for p in me["people"]], me["projects"], me["engines"], me["host"]), (["Lee Label"], [], [], ""))

    def test_bots_run_on_the_company_model_and_cannot_act(self):
        b = self.ok("geoff", "POST", "bots", {"name": "Buoy watcher", "job": "Reports on buoys", "enabled": True, "tasks": ["List buoy work"]})
        FakeAI.script[:] = ['{"action":"task.add","args":{"title":"Bot made this","owner":"Geoff"}}']
        self.assertEqual(self.ok("geoff", "POST", f"bots/{b['id']}/run", {})["status"], "ok")
        self.assertFalse([t for t in self.ok("geoff", "GET", "tasks") if t["title"] == "Bot made this"])
        self.assertEqual(self.call("ratul", "POST", "bots", {"name": "x", "job": "y"})[0], 403)


if __name__ == "__main__":
    unittest.main()
