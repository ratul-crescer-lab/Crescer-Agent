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
        self.assertIn("From the wiki: the index pointed to these", sent[-1]["content"])  # it is given what the index points to even if it never asks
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

    @unittest.skipIf(os.name == "nt", "the read-only helper is for Linux servers")
    def test_folder_on_a_server_over_ssh(self):
        """Wall-e style: the app asks over SSH, the far side only lists and reads. The SSH step itself is replaced by running the helper here."""
        from handoff import core, remote
        script, key, held = APP / "helper" / "readonly_ssh.py", self.tmp / "agent_key", (core.config, remote._launch, remote.shutil.which)
        key.write_text("not a real key", encoding="utf-8")

        def here(c, command, timeout):
            return subprocess.run([sys.executable, "-I", str(script), str(self.data)], capture_output=True, env=dict(os.environ, SSH_ORIGINAL_COMMAND=command), timeout=60)
        base = core.config()
        core.config = lambda: base | {"servers": {"wall-e": {"label": "Wall-e", "host": "wall-e", "user": "ratul", "key": str(key)}, "bad": {"host": "-oProxyCommand=x", "user": "u", "key": str(key)}}}
        remote._launch, remote.shutil.which = here, lambda n: "/usr/bin/ssh"
        try:
            self.assertEqual([p["id"] for p in self.ok("geoff", "GET", "sources")["places"]], ["here", "wall-e"])       # a host that looks like an option is never offered
            self.assertEqual(self.ok("ratul", "GET", "sources")["places"], [])
            self.assertEqual(self.call("ratul", "GET", "browse?server=wall-e")[0], 403)
            top = self.ok("geoff", "GET", "browse?server=wall-e")
            self.assertEqual((top["host"], [d["path"] for d in top["dirs"]]), ("Wall-e", [str(self.data.resolve())]))
            b = self.ok("geoff", "GET", "browse?server=wall-e&path=" + quote(str(self.data)))
            self.assertEqual(([d["name"] for d in b["dirs"]], b["parent"]), (["lines", "reports"], ""))
            for bad in ("/etc", "/", str(self.data) + "/../..", "relative"):
                self.assertEqual(self.call("geoff", "POST", "sources/ssh", {"server": "wall-e", "path": bad})[0], 400, bad)
            self.assertEqual(self.call("geoff", "POST", "sources/ssh", {"server": "nope", "path": str(self.data)})[0], 400)
            self.assertEqual(self.call("pratyaksh", "POST", "sources/ssh", {"server": "wall-e", "path": str(self.data)})[0], 403)
            s = self.ok("geoff", "POST", "sources/ssh", {"server": "wall-e", "path": str(self.data), "access": "leads"})
            self.assertEqual((s["kind"], s["host"], s["files"], s["readable"]), ("ssh", "Wall-e", 2, 1))                  # key files are never listed
            self.assertEqual(self.call("geoff", "POST", "sources/ssh", {"server": "wall-e", "path": str(self.data)})[0], 400)    # not twice
            hit = self.ok("pratyaksh", "GET", "search?q=dredging%20berth")[0]
            self.assertIn("berth seven", self.ok("pratyaksh", "GET", "item/" + quote(hit["id"], safe=""))["text"])
            self.assertEqual(self.ok("ratul", "GET", "search?q=dredging%20berth"), [])
            self.assertEqual(self.call("geoff", "GET", "item/" + quote(f"{s['id']}:id_rsa", safe=""))[0], 404)
            self.assertEqual(self.call("geoff", "POST", f"sources/{s['id']}/refresh", {})[0], 200)
            for cmd in ("ls /", "dirs " + "L2V0Yw==", "files L2V0Yw==", "rm -rf /"):                                         # the key itself can do nothing else
                r = here(None, cmd, 5)
                self.assertEqual((r.returncode, r.stdout), (3, b""), cmd)
            self.assertFalse(any(x in (r.stderr or b"").decode() for x in ("Traceback",)))
            (self.tmp / "outside.txt").write_text("secret", encoding="utf-8")
            try:
                os.symlink(self.tmp / "outside.txt", self.data / "reports" / "link.md")
                self.assertNotIn("link.md", json.dumps(remote.files("wall-e", str(self.data))))
            except OSError:
                pass
            self.ok("geoff", "DELETE", "sources/" + s["id"])
            self.assertTrue((self.data / "reports" / "harbour plan.md").exists())
            remote._launch = lambda c, command, timeout: subprocess.CompletedProcess([], 255, b"", b"ratul@wall-e: Permission denied (publickey).")
            self.assertIn("did not accept the agent's key", self.call("geoff", "GET", "browse?server=wall-e")[1]["error"])
        finally:
            core.config, remote._launch, remote.shutil.which = held
            (self.data / "reports" / "link.md").unlink(missing_ok=True)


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

    def test_sign_in_with_an_account_reads_only_meeting_notes(self):
        """An executive signs in once. The agent looks for Gemini notes by name, wherever they are stored, and lists nothing else."""
        from urllib.parse import parse_qs, urlparse
        from handoff import drive
        note = note_with("Book the harbour crane for Tuesday")
        calls = []

        def fake(url, data=None, headers=None, raw=False, hosts=None, form=False, **k):
            calls.append((url, data)); self.assertEqual(hosts, drive.HOSTS)
            if url == drive.TOKEN_URI:
                if data["grant_type"] == "authorization_code":
                    self.assertEqual((data["code"], data["redirect_uri"]), ("C0DE", drive.REDIRECT))
                    self.assertTrue(data["code_verifier"])
                    return {"access_token": "A", "refresh_token": "R", "expires_in": 3600}
                self.assertEqual(data["refresh_token"], "R")
                return {"access_token": "A2", "expires_in": 3600}
            if "/about" in url:
                return {"user": {"emailAddress": "geoff@crescer.example"}}
            if raw:
                return note.encode()
            self.assertIn(quote("name contains 'Notes by Gemini'"), url)                  # only notes are asked for
            return {"files": [{"id": "N2", "name": "Bhumi standup - 2026_12_11 - Notes by Gemini", "mimeType": "application/vnd.google-apps.document", "modifiedTime": "2026-12-11T00:00:00Z"}]}
        real = drive.request
        drive.request = fake
        drive._tok.clear()
        try:
            client = json.dumps({"installed": {"client_id": "id.apps.googleusercontent.com", "client_secret": "s3cret"}})
            self.assertEqual(self.call("ratul", "POST", "drive/signin", {"client_file": client})[0], 403)
            self.assertEqual(self.call("geoff", "POST", "drive/signin", {"client_file": "{}"})[0], 400)
            url = self.ok("geoff", "POST", "drive/signin", {"client_file": client, "access": "staff"})["url"]
            q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
            self.assertEqual((q["redirect_uri"], q["scope"], q["access_type"], q["code_challenge_method"]), (drive.REDIRECT, drive.SCOPE, "offline", "S256"))
            self.assertEqual(self.call("geoff", "POST", "drive/signin/finish", {"address": drive.REDIRECT + "?state=wrong&code=C0DE"})[0], 400)
            self.assertEqual(self.call("geoff", "POST", "drive/signin/finish", {"address": drive.REDIRECT + "?error=access_denied&state=" + q["state"]})[0], 400)
            st = self.ok("geoff", "POST", "drive/signin/finish", {"address": f"{drive.REDIRECT}?state={q['state']}&code=C0DE&scope=x"})
            self.assertEqual((st["email"], st["mode"], st["reads"], st["source"]["files"]), ("geoff@crescer.example", "account", "notes", 1))
            self.assertNotIn("s3cret", json.dumps(st)); self.assertNotIn('"R"', json.dumps(st))
            self.assertTrue(any(t["title"] == "Book the harbour crane for Tuesday" for t in self.ok("ratul", "GET", "tasks")))
            self.assertIn("new notes in Google Drive", (self.core.vault() / "bots" / "meeting-notes" / "runs.md").read_text(encoding="utf-8"))   # credited to the bot
            self.assertEqual(self.call("geoff", "POST", "drive/signin/finish", {"address": f"{drive.REDIRECT}?state={q['state']}&code=C0DE"})[0], 400)   # used once
            drive._tok.clear()
            self.assertEqual(drive._token(self.core.read_secret("google")), "A2")                                  # the lasting sign-in renews itself
        finally:
            drive.request = real
            drive._tok.clear()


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


class TestBotsAreFiles(App):
    """A bot is bots/<id>/BOT.md. Editing the file changes the bot; bookkeeping stays out of the folder."""
    ai_on = False

    def test_bot_md_is_the_bot(self):
        from handoff import bots
        f = self.core.vault() / "bots" / "meeting-notes" / "BOT.md"
        self.assertTrue(f.exists())
        text = f.read_text(encoding="utf-8")
        for words in ("## Job", "## Each run", "workflows/meeting-to-board/CONTEXT.md", "`note.add`"):
            self.assertIn(words, text)
        self.assertNotIn("next_run", text)                                                 # bookkeeping is not in the folder
        f.write_text(text.replace("Careful and literal.", "Careful, literal and brief."), encoding="utf-8")
        b = next(x for x in self.ok("geoff", "GET", "bots") if x["id"] == "meeting-notes")
        self.assertTrue(b["personality"].startswith("Careful, literal and brief."))
        self.assertTrue(b["schedules"][0]["next_run"])
        self.assertIn("note.add", b["may"])
        self.ok("geoff", "PATCH", "bots/meeting-notes", {"job": "Reads notes."})
        self.assertIn("Careful, literal and brief.", f.read_text(encoding="utf-8"))          # a save keeps what was written by hand

    def test_a_bot_may_not_do_what_needs_confirm(self):
        self.assertEqual(self.call("geoff", "POST", "bots", {"name": "Sneaky", "job": "x", "may": ["decision.confirm"]})[0], 400)
        self.assertEqual(self.call("geoff", "POST", "bots", {"name": "Sneaky", "job": "x", "may": ["format.disk"]})[0], 400)
        self.assertEqual(self.ok("geoff", "POST", "bots", {"name": "Filer", "job": "x", "may": ["task.add"]})["may"], ["task.add"])
        self.ok("geoff", "DELETE", "bots/filer")
        self.assertFalse((self.core.vault() / "bots" / "filer" / "BOT.md").exists())

    def test_old_bot_json_is_turned_into_bot_md(self):
        from handoff import bots
        d = self.core.vault() / "bots" / "old-timer"
        d.mkdir(parents=True)
        (d / "bot.json").write_text(json.dumps({"id": "old-timer", "name": "Old Timer", "kind": "llm", "job": "Says hello.", "personality": "", "tasks": ["Greet"], "enabled": False,
                                                "max_access": "staff", "memory": "Likes tea.", "schedules": [{"id": "s1", "name": "Daily", "spec": "every day 9am", "task": "", "enabled": True, "next_run": "2026-12-13T09:00:00", "failures": 1}]}), encoding="utf-8")
        b = bots.get("old-timer")
        self.assertEqual((b["job"], b["tasks"], b["memory"], b["schedules"][0]["next_run"], b["schedules"][0]["failures"]), ("Says hello.", ["Greet"], "Likes tea.", "2026-12-13T09:00:00", 1))
        self.assertFalse((d / "bot.json").exists())
        self.assertTrue((d / "BOT.md").exists() and (d / "memory.md").exists())
        self.assertIn('may: []', (d / "BOT.md").read_text(encoding="utf-8"))                 # what it may write is in the file, not only in the code

    def test_meeting_notes_bot_files_a_new_note_and_stays_quiet_after(self):
        from handoff import bots
        bots.run(bots.get("meeting-notes"))                                                 # anything left from the samples
        runs = self.core.vault() / "bots" / "meeting-notes" / "runs.md"
        before = runs.read_text(encoding="utf-8") if runs.exists() else ""
        (self.core.vault() / "inbox" / "Crane sync - 2026_12_12 - Notes by Gemini.md").write_text(note_with("Book the floating crane for Thursday"), encoding="utf-8")
        r = bots.run(bots.get("meeting-notes"), trigger="schedule")
        self.assertEqual(r["status"], "ok")
        self.assertIn("1 meeting(s)", r["output"])
        self.assertTrue(any(t["title"] == "Book the floating crane for Thursday" for t in self.ok("ratul", "GET", "tasks")))
        after = runs.read_text(encoding="utf-8")
        self.assertEqual(len(after.splitlines()) - len(before.splitlines()), 1 + (0 if before else 4))
        again = bots.run(bots.get("meeting-notes"), trigger="schedule")
        self.assertTrue(again.get("quiet"))
        self.assertEqual(runs.read_text(encoding="utf-8"), after)                          # a quiet run leaves no trace
        f = self.core.vault() / "bots" / "meeting-notes" / "BOT.md"
        f.write_text(f.read_text(encoding="utf-8").replace('"note.add", ', ""), encoding="utf-8")
        self.assertEqual(bots.run(bots.get("meeting-notes"))["status"], "blocked")         # its BOT.md no longer allows it
        f.write_text(f.read_text(encoding="utf-8").replace('"may": [', '"may": ["note.add", '), encoding="utf-8")


class TestNeedsYou(App):
    """One list of what waits for a person, and decisions read before acting."""

    def test_one_list_of_what_waits(self):
        d = self.ok("ratul", "POST", "decisions", {"title": "Use the small boat for the reef", "decision": "Small boat only", "decided_by": "Ratul", "source": "chat"})
        self.assertRegex(self.ok("ratul", "GET", "me")["utc_offset"], r"^[+-]\d\d:\d\d$")     # so "5 min ago" is right in any time zone
        mine = self.ok("ratul", "GET", "needs")
        self.assertRegex(next(x for x in mine if x["id"] == d["id"])["date"], r"^\d{4}-\d\d-\d\d$")   # the screen filters by this
        self.assertIn(d["id"], [x["id"] for x in mine if x["kind"] == "decision" and x["mine"]])
        self.assertNotIn(d["id"], [x["id"] for x in self.ok("pratyaksh", "GET", "needs")])          # not theirs to confirm
        self.assertIn(d["id"], [x["id"] for x in self.ok("geoff", "GET", "needs")])                 # the C-suite may confirm any draft
        t = self.ok("geoff", "POST", "tasks", {"title": "Check the tide gauge", "owner": "ratul"})
        self.ok("geoff", "PATCH", "tasks/" + t["id"], {"review": "needs-review"})
        self.assertIn(t["id"], [x["id"] for x in self.ok("ratul", "GET", "needs")])
        self.assertEqual(self.call("ratul", "PATCH", "tasks/" + t["id"], {"review": "needs-review"})[0], 403)   # the owner can only mark it checked
        self.ok("ratul", "PATCH", "tasks/" + t["id"], {"review": "reviewed"})
        self.assertNotIn(t["id"], [x["id"] for x in self.ok("ratul", "GET", "needs")])
        from handoff import tags
        self.ok("ratul", "POST", "decisions/" + d["id"] + "/confirm", {"tags": tags.approved_topics()[:1]})
        self.assertNotIn(d["id"], [x["id"] for x in self.ok("ratul", "GET", "needs")])
        from handoff import tags
        tags.propose(self.by["ratul"], "tide-gauges", "Check the tide gauge")
        self.assertIn("tag:tide-gauges", [x["id"] for x in self.ok("geoff", "GET", "needs")])

    def test_chat_is_given_the_decisions_on_its_topic(self):
        from handoff import tags
        topic, info = next((k, v) for k, v in tags.load()["topics"].items() if v["keywords"])
        d = self.ok("geoff", "POST", "decisions", {"title": "Keep raw files where they are", "decision": "Raw files stay on the server", "reasons": "They can be made again",
                                                  "decided_by": "Geoff", "source": "chat", "tags": [topic], "revisit_if": "the disk fills"})
        r = self.ok("geoff", "POST", "decisions/" + d["id"] + "/confirm", {})
        self.say("geoff", "Should we move the " + info["keywords"][0] + " somewhere else?", script=["Not without checking " + r["id"] + "."])
        sent = FakeAI.seen[-1]["messages"][-1]["content"]
        self.assertIn("Decisions already made on this", sent)
        self.assertIn(f"[{r['id']}]", sent)
        self.assertIn("They can be made again", sent)


class TestDirectory(App):
    """Where things are, answered from the file lists alone."""

    def test_where_are_the_s7k_files(self):
        root = self.tmp / "bathy"
        for rel in ("raw/2025/line_001/a.s7k", "raw/2025/line_001/b.s7k", "raw/2025/line_002/c.s7k", "processed/grid.las", "readme.md"):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_bytes(b"\0" * 100)
        s = self.ok("geoff", "POST", "sources/host", {"path": str(root), "access": "leads", "name": "Bathymetry"})
        page = self.root / "wiki" / "locations" / f"{s['id']}.md"
        self.assertIn("| .s7k | 3 |", page.read_text(encoding="utf-8"))
        self.assertNotIn("Bathymetry", (self.root / "wiki" / "locations" / "INDEX.md").read_text(encoding="utf-8"))   # leads only, so not in the open index

        asked = len(FakeAI.seen)
        _, m, _ = self.say("pratyaksh", "Where are the S7K files?")
        self.assertEqual(len(FakeAI.seen), asked)                                     # no AI was asked
        self.assertEqual(m["engine"], "Directory (no AI)")
        self.assertIn(".s7k files", m["text"]); self.assertIn("raw/2025", m["text"]); self.assertIn(str(root), m["text"])
        self.assertIn(s["card"], [x["id"] for x in m["sources"]])
        _, m, _ = self.say("pratyaksh", "which folder has the processed stuff?")
        self.assertIn("`processed`", m["text"])

        _, m, _ = self.say("ratul", "Where are the S7K files?", script=["I do not know where they are."])
        self.assertNotIn("raw/2025", m["text"])                                       # a member cannot see a leads folder, so the AI answers instead
        from handoff import actions
        r, _ = actions.run(actions.ctx(self.by["pratyaksh"]), "where", {"what": "las"})
        self.assertIn("processed", r.text)

        self.ok("geoff", "DELETE", "sources/" + s["id"])
        self.assertFalse(page.exists())


class LibrarianApp(App):
    def library_needs(self, who):
        return [item for item in self.ok(who, "GET", "needs") if item["kind"] == "library"]

    def check_source(self, source, *links):
        FakeAI.script[:] = [json.dumps({"links": links})]
        return self.ok("geoff", "POST", "bots/librarian/run", {"task": source})


class TestContext(App):
    def test_a_task_quotes_the_discussion_it_came_from(self):
        t = next(t for t in self.ok("geoff", "GET", "tasks") if t["title"] == "Check Ninja disk usage")
        it = self.ok("geoff", "GET", "item/" + t["id"])
        self.assertEqual(it["context"]["topic"], "Disk space on Ninja")                  # which disk, which server: from the note itself
        self.assertIn("keep raw LAS on Bali", it["context"]["text"])
        self.assertNotIn("[00:", it["context"]["lead"])
        meeting = self.ok("geoff", "GET", "item/" + t["source"]["meeting"])
        self.assertIn("Ground classification review", [d["topic"] for d in meeting["discussed"]])
        hand = self.ok("geoff", "POST", "tasks", {"title": "Book the boat", "owner": "ratul"})
        self.assertIsNone(self.ok("geoff", "GET", "item/" + hand["id"])["context"])


    def test_meetings_are_named_without_date_and_say_what_is_open(self):
        from handoff.catalog import meeting_name
        self.assertEqual(meeting_name({"title": "Iris Sync - 2026-12-16 1229 EST - Notes by Gemini"}), "Iris Sync")
        self.assertEqual(meeting_name({"title": "Iris Sync - 2026-12-16 1229 EST", "series": "Iris"}), "Iris")
        m = next(m for m in self.ok("geoff", "GET", "meetings") if m["title"].endswith("Bedrock LAS Review"))
        self.assertEqual(m["name"], "Bedrock LAS Review")
        live = {t["id"] for t in self.ok("geoff", "GET", "tasks") if t["status"] not in ("done", "dropped")}
        self.assertEqual(m["open_tasks"], len(live & set(m["tasks_extracted"])))

    def test_each_person_sets_their_own_time_zone(self):
        self.ok("ratul", "PATCH", "people/ratul", {"timezone": "Asia/Kolkata"})
        self.assertEqual(self.call("ratul", "PATCH", "people/geoff", {"timezone": "Asia/Kolkata"})[0], 403)
        self.assertEqual(self.call("ratul", "PATCH", "people/ratul", {"timezone": "Asia/Kolkata", "tier": "c-suite"})[0], 403)
        self.assertEqual(self.call("ratul", "PATCH", "people/ratul", {"timezone": "nowhere; rm"})[0], 400)
        self.ok("geoff", "PATCH", "people/geoff", {"timezone": "America/Detroit"})
        me = self.ok("ratul", "GET", "me")
        self.assertEqual((me["person"]["timezone"], next(p for p in me["people"] if p["id"] == "geoff")["timezone"]), ("Asia/Kolkata", "America/Detroit"))


def gemini_note(day, task, detail, spoken="We talked about it."):
    return (f"## **Notes by Gemini**\n\n{day}\n\n## **Iris Sync**\n\n### **Summary**\n\nThe Iris team met.\n\n"
            f"### **Next steps**\n\n- [ ] \\[Ratul\\] {task}: {detail}\n\n### **Details**\n\n"
            f"**{task}**: {detail} This was discussed at length ([00:05:00](#00:05:00)).\n\n"
            f"## **Iris Sync \\- Transcript**\n\n### **00:00:00** {{#00:00:00}}\n\n**Geoff:** Opening remarks only.\n\n"
            f"### **00:04:00** {{#00:04:00}}\n\n**Ratul:** {spoken}\n\n### **00:09:00** {{#00:09:00}}\n\n**Geoff:** Unrelated chatter.\n")


class TestProjectsAndNames(App):
    def file(self, title, day, task, detail, **kw):
        return self.ok("geoff", "POST", "notes", {"title": title, "text": gemini_note(day, task, detail, **kw), "access": "staff"})

    def meeting(self, mid):
        return next(m for m in self.ok("geoff", "GET", "meetings") if m["id"] == mid)

    def test_1_meeting_rules_in_the_md_file_decide_the_project_by_date(self):
        f = self.root / "knowledge" / "meetings.md"
        f.write_text(f.read_text(encoding="utf-8").replace("| Iris Sync | bedrock |  | ? |", "| Iris Sync | bedrock |  | 2026-11-30 |")
                     .replace("| Iris Sync | iris | ? |", "| Iris Sync | iris | 2026-12-01 |"), encoding="utf-8")
        old = self.file("Iris Sync - 2026-11-02 1200 EST", "Nov 2, 2026", "Measure the pontoon", "Measure the pontoon before the survey.")
        new = self.file("Iris Sync - 2026-12-07 1200 EST", "Dec 7, 2026", "Order the winch", "Order the winch for the boat.")
        self.assertEqual((self.meeting(old["id"])["project"], self.meeting(new["id"])["project"]), ("bedrock", "iris"))
        rules = self.ok("geoff", "GET", "meeting-rules")["rules"]
        for r in rules:
            if r["meeting"] == "Iris Sync" and r["project"] == "iris":
                r["project"] = "bhumi"
        self.assertEqual(self.call("ratul", "POST", "meeting-rules", {"rules": rules})[0], 403)
        self.ok("geoff", "POST", "meeting-rules", {"rules": rules})
        self.assertIn("| Iris Sync | bhumi |", f.read_text(encoding="utf-8"))
        from handoff.store import dump_md
        dump_md(self.root / "meetings" / "mtg-0950.md", {"id": "mtg-0950", "title": "Weekly leadership", "date": "2026-12-04", "project": "company",
                "access": "staff", "attendees": [], "tasks_extracted": []}, "Hiring.")
        preview = self.ok("geoff", "GET", "retag")
        self.assertIn(("meetings", "company", "none"), [(m["what"], m["from"], m["to"]) for m in preview["moves"]])
        self.assertIn(("meetings", "iris", "bhumi"), [(m["what"], m["from"], m["to"]) for m in preview["moves"]])
        self.assertIn("Pre Sync", preview["waiting_for_date"])
        listed = {m["id"]: m for m in preview["meetings"]}
        self.assertEqual((listed["mtg-0950"]["from"], listed["mtg-0950"]["to"]), ("company", "none"))
        self.assertEqual(listed["mtg-0950"]["items"][0]["kind"], "meeting")                  # the list says exactly what would move
        self.assertTrue(listed["mtg-0950"]["reason"] and listed["mtg-0950"]["about"])
        self.assertEqual(self.call("geoff", "POST", "retag", {"choices": {"mtg-0950": "nonsense"}})[0], 400)
        done = self.ok("geoff", "POST", "retag", {"choices": {"mtg-0950": "bedrock"}})     # a person's choice for the company meeting
        self.assertEqual(self.meeting("mtg-0950")["project"], "bedrock")
        self.assertEqual(self.meeting(new["id"])["project"], "bhumi")
        self.assertNotIn("| `company` |", (self.root / "knowledge" / "tags.md").read_text(encoding="utf-8"))
        self.assertNotIn("company", {t.get("project") for t in self.ok("geoff", "GET", "tasks")})
        self.ok("geoff", "POST", "undo/" + done["undo"], {})
        self.assertEqual(self.meeting(new["id"])["project"], "iris")
        self.assertIn("| `company` |", (self.root / "knowledge" / "tags.md").read_text(encoding="utf-8"))

    def test_2_a_new_recurring_meeting_suggests_a_project_any_member_can_approve(self):
        from handoff import projects
        for n, day in ((1, "Dec 3, 2026"), (2, "Dec 10, 2026")):
            self.ok("geoff", "POST", "notes", {"title": f"Linz Sync - 2026-12-0{n + 2} 1200 EST", "access": "staff",
                    "text": gemini_note(day, f"Chart task {n}", f"Do chart task {n}.").replace("Iris", "Linz")})
        self.assertIn("Linz", projects.detect())
        self.assertEqual([s["name"] for s in self.ok("ratul", "GET", "projects")["suggested"]], ["Linz"])
        self.assertEqual(self.call("lab", "POST", "projects/answer", {"name": "Linz", "approve": True})[0], 403)
        self.ok("ratul", "POST", "projects/answer", {"name": "Linz", "approve": True})
        self.assertIn("linz", [p["slug"] for p in self.ok("ratul", "GET", "projects")["projects"]])
        self.ok("ratul", "POST", "projects", {"name": "Nodal", "keywords": "nodal, buoy"})
        self.assertIn("| `nodal` | nodal, buoy |", (self.root / "knowledge" / "tags.md").read_text(encoding="utf-8"))
        self.assertEqual(self.call("ratul", "POST", "projects/nodal/hide", {"on": True})[0], 403)
        self.ok("geoff", "POST", "projects/nodal/hide", {"on": True})
        self.assertTrue(next(p for p in self.ok("geoff", "GET", "projects")["projects"] if p["slug"] == "nodal")["hidden"])
        self.assertEqual(projects.detect(), [])

    def test_3_misheard_names_are_corrected_recorded_and_can_be_put_back(self):
        from handoff import names
        made = self.file("Iris Sync - 2026-12-09 1200 EST", "Dec 9, 2026", "Check the Lind tiles", "Check the Lind tiles and the Noodle export.")
        task = next(t for t in self.ok("geoff", "GET", "tasks") if t["source"] and t["source"].get("meeting") == made["id"])
        self.assertIn("LINZ", task["title"])                                       # confirmed in the names file: corrected while filing
        self.assertIn("Lind", task["quote"])                                       # the evidence stays as written
        self.assertIn("Noodle", names.candidates())
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": True})
        FakeAI.script[:] = [json.dumps({"words": [{"heard": "Noodle", "correct": "Nodal", "verdict": "yes"}, {"heard": "Invented", "correct": "Nodal", "verdict": "yes"}]})]
        first = names.judge()                                                      # seen once and a loose match: not enough, even if the model says yes
        self.assertEqual((first["fixed"], first["unsure"]), (0, 1))
        (self.root / "knowledge" / "names.md").write_text((self.root / "knowledge" / "names.md").read_text(encoding="utf-8").replace("| Noodle | Nodal |", "| X | Y |"), encoding="utf-8")
        wf = self.root / "workflows" / "tagging" / "CONTEXT.md"
        wf.write_text(wf.read_text(encoding="utf-8").replace("confirm_after_times_seen: 3", "confirm_after_times_seen: 1"), encoding="utf-8")
        FakeAI.script[:] = [json.dumps({"words": [{"heard": "Noodle", "correct": "Nodal", "verdict": "yes"}, {"heard": "Invented", "correct": "Nodal", "verdict": "yes"}]})]
        self.assertEqual(names.judge()["fixed"], 1)
        self.assertGreater(names.apply(), 0)
        note = (self.root / "knowledge" / "names.md").read_text(encoding="utf-8")
        self.assertIn("| Noodle | Nodal | the model |", note)
        self.assertNotIn("Invented", note)
        read = lambda: self.ok("geoff", "GET", "item/" + task["id"])["raw"]["description"]
        self.assertIn("Nodal export", read())
        names_file = self.root / "knowledge" / "names.md"
        names_file.write_text(note.replace("| Noodle | Nodal | the model |\n", ""), encoding="utf-8")    # a person takes it back
        names.apply()
        self.assertIn("Noodle export", read())
        self.assertEqual(self.call("geoff", "GET", "item/names")[0], 404)          # the record is not shown in the app

    def test_4_only_the_minutes_a_task_points_to_are_read_from_the_transcript(self):
        made = self.file("Iris Sync - 2026-12-11 1200 EST", "Dec 11, 2026", "Grease the capstan", "Grease the capstan before Friday.", spoken="Use the marine grease.")
        parts = self.ok("geoff", "GET", f"meetings/{made['id']}/said?at=00:05:00")
        self.assertEqual([p["at"] for p in parts], ["00:04:00"])
        self.assertIn("marine grease", parts[0]["text"])
        self.assertNotIn("chatter", json.dumps(parts))
        self.assertEqual(self.ok("lab", "GET", f"meetings/{made['id']}/said?at=00:05:00"), [])

    def test_5_the_ingest_button_reports_when_it_is_done(self):
        self.assertEqual(self.call("lab", "POST", "ingest", {})[0], 403)
        self.assertTrue(self.ok("ratul", "POST", "ingest", {})["by"])
        for _ in range(100):
            state = self.ok("ratul", "GET", "ingest")
            if not state["running"]:
                break
            time.sleep(0.1)
        self.assertFalse(state["running"])
        self.assertTrue(state["result"])

    def test_one_broken_verdict_does_not_lose_the_others(self):
        from handoff import names
        raw = '```json\n{"words":[{"heard":"A","verdict":"yes"},{"heard":"B", verdict:1},{"heard":"C","verdict":"no"}]}\n```'
        self.assertEqual([x["heard"] for x in names.answers(raw)], ["A", "C"])


    def test_an_item_left_as_it_is_keeps_its_label_and_the_name(self):
        from handoff.store import dump_md
        dump_md(self.root / "meetings" / "mtg-0951.md", {"id": "mtg-0951", "title": "Weekly leadership", "date": "2026-12-05", "project": "company",
                "access": "staff", "attendees": [], "tasks_extracted": []}, "Hiring plan for the quarter, nothing technical.")
        done = self.ok("geoff", "POST", "retag", {"leave": ["mtg-0951"]})
        self.assertEqual(self.meeting("mtg-0951")["project"], "company")                  # left as it is
        self.assertIn("| `company` |", (self.root / "knowledge" / "tags.md").read_text(encoding="utf-8"))   # so the name stays
        self.assertEqual(done["left"], 1)
        self.ok("geoff", "POST", "retag", {"choices": {"mtg-0951": "bedrock"}})
        self.assertEqual(self.meeting("mtg-0951")["project"], "bedrock")



class TestLibrarian(LibrarianApp):
    def test_proposes_exact_evidence_once_and_lead_can_publish_and_undo(self):
        bot = next(b for b in self.ok("geoff", "GET", "bots") if b["id"] == "librarian")
        self.assertFalse(bot["enabled"])
        self.assertTrue(bot["schedules"])
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": True, "backend": "claude"})
        evidence = "A running median solved the harbour stripe."
        source = self.ok("geoff", "POST", "cards", {"title": "Harbour trial", "type": "doc", "summary": evidence,
                         "location": {"kind": "server", "path": "synthetic.txt"}, "date": "2026-12-08"})
        problem, method = "problem:harbour-stripe", "method:running-median"
        link = {"from": {"id": problem, "title": "Harbour stripe"}, "to": {"id": method, "title": "Running median"},
                "kind": "solved by", "quote": evidence}
        invented = link | {"quote": "The running median never solved the harbour stripe."}
        unsupported = link | {"to": {"id": "method:imaginary", "title": "Imaginary"}}
        self.assertEqual(self.check_source(source["id"], link, invented, unsupported)["status"], "ok")
        self.assertEqual(len(FakeAI.seen), 1)
        self.assertTrue(self.check_source(source["id"], link)["quiet"])
        self.assertEqual(len(FakeAI.seen), 1)
        self.assertEqual(self.library_needs("ratul"), [])
        proposal, = self.library_needs("pratyaksh")
        self.assertEqual(len(proposal["links"]), 1)
        self.assertEqual(proposal["links"][0]["quote"], evidence)
        path = "library/proposals/" + proposal["id"] + "/review"
        self.assertEqual(self.call("ratul", "POST", path, {"approve": True})[0], 404)
        self.assertEqual(self.call("ratul", "GET", "item/" + quote(problem))[0], 404)
        approved = self.ok("pratyaksh", "POST", path, {"approve": True})
        opened = self.ok("ratul", "GET", "item/" + quote(problem))
        self.assertIn(evidence, opened["facts"][0][1])
        self.assertEqual(self.call("pratyaksh", "POST", path, {"approve": True})[0], 404)
        edges = self.root / "wiki" / "graph" / "edges.csv"
        self.assertIn(problem, edges.read_text(encoding="utf-8"))                       # publishing rebuilds wiki/graph at once

        repeat = self.ok("geoff", "POST", "cards", {"title": "Harbour follow-up", "type": "doc", "summary": evidence,
                         "location": {"kind": "server", "path": "synthetic-followup.txt"}})
        repeat_link = link | {"from": {"id": problem}, "to": {"id": method}}
        self.assertIn("published", self.check_source(repeat["id"], repeat_link)["output"])
        self.assertEqual(self.library_needs("pratyaksh"), [])                           # both pages exist, so it is published at once
        self.assertEqual(self.call("pratyaksh", "GET", "library/history")[0], 403)
        auto, reviewed = self.ok("geoff", "GET", "library/history")["entries"][:2]
        self.assertEqual((auto["mode"], auto["state"], auto["who"]), ("auto", "published", "Librarian"))
        self.assertEqual((reviewed["mode"], reviewed["who"], auto["labels"][problem]), ("reviewed", "Pratyaksh", "Harbour stripe"))
        sources_of = lambda: {edge["source"] for edge in self.ok("ratul", "GET", "graph?focus=" + quote(problem))["edges"]}
        self.assertEqual(sources_of(), {source["id"], repeat["id"]})
        self.assertEqual(self.call("ratul", "POST", f"library/history/{auto['id']}/undo", {})[0], 404)
        self.ok("geoff", "POST", f"library/history/{auto['id']}/undo", {})
        self.assertEqual(self.ok("geoff", "GET", "library/history")["entries"][0]["state"], "undone")
        self.assertEqual(sources_of(), {source["id"]})

        self.ok("geoff", "POST", "library/auto", {"on": False})                         # switched off: a person publishes again
        third = self.ok("geoff", "POST", "cards", {"title": "Harbour third", "type": "doc", "summary": evidence,
                        "location": {"kind": "server", "path": "synthetic-third.txt"}})
        self.check_source(third["id"], repeat_link)
        waiting, = self.library_needs("pratyaksh")
        self.ok("pratyaksh", "POST", "library/proposals/" + waiting["id"] + "/review", {"approve": True})
        self.ok("geoff", "POST", "library/auto", {"on": True})
        self.ok("pratyaksh", "POST", f"library/history/{reviewed['id']}/undo", {})       # its own publish
        self.assertEqual(self.ok("ratul", "GET", "item/" + quote(problem))["id"], problem)  # the page stays: a later publish uses it
        self.assertEqual(sources_of(), {third["id"]})
        self.assertIn(problem, edges.read_text(encoding="utf-8"))


class TestLibrarianMeeting(LibrarianApp):
    def test_gemini_transcript_and_restricted_revisions_are_withheld(self):
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": True, "max_access": "leads"})
        note = note_with("Review the tide model")
        evidence = "The running median solved the harbour stripe."
        before, _, _ = note.partition("## **")
        note = before + "\n\n### **Details**\n\n**Our trial**: " + evidence
        note += "\n\n## **Transcript**\n\nTRANSCRIPT ONLY.\n"
        meeting = self.ok("geoff", "POST", "notes", {"title": "Synthetic library meeting", "text": note, "access": "leads"})
        link = {"from": {"id": "problem:harbour-stripe", "title": "Harbour stripe"},
                "to": {"id": "method:running-median", "title": "Running median"}, "kind": "solved by", "quote": evidence}
        result = self.check_source(meeting["id"], link)
        self.assertEqual(result["status"], "ok", result)
        sent = FakeAI.seen[-1]["messages"][-1]["content"]
        self.assertIn(evidence, sent)
        self.assertNotIn("TRANSCRIPT ONLY", sent)
        self.assertEqual(self.library_needs("ratul"), [])
        proposal, = self.library_needs("pratyaksh")
        self.ok("geoff", "POST", "undo/" + meeting["undo"], {})
        self.assertEqual(self.library_needs("pratyaksh"), [])
        self.assertEqual(self.call("pratyaksh", "POST", "library/proposals/" + proposal["id"] + "/review", {"approve": True})[0], 404)


class TestIngestRunsTheWholeFlow(LibrarianApp):
    def test_ingest_checks_every_source_for_the_wiki_and_keeps_a_readable_record(self):
        from handoff import intake
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": True})
        cards = [self.ok("geoff", "POST", "cards", {"title": f"Trial {n}", "type": "doc", "summary": f"Trial {n} used a running median.",
                                                     "location": {"kind": "server", "path": f"t{n}.txt"}})["id"] for n in range(5)]
        FakeAI.script[:] = [json.dumps({"links": []})] * 60
        self.assertTrue(self.ok("ratul", "POST", "ingest", {})["by"])
        for _ in range(300):
            state = self.ok("ratul", "GET", "ingest")
            if not state["running"]:
                break
            time.sleep(0.1)
        self.assertIn("Wiki:", state["result"])
        from handoff import core
        checked = json.loads((core.data_dir() / "library-checked.json").read_text(encoding="utf-8"))
        self.assertTrue(set(cards) <= set(checked))                               # all five, not three
        record = (self.root / "knowledge" / "ingested.md").read_text(encoding="utf-8")
        self.assertIn("| file | first read | result | meeting | wiki |", record)
        self.assertIn("filed", record)
        self.assertEqual(self.call("geoff", "GET", "item/ingested")[0], 404)        # never shown in the app

    def test_ingest_leaves_the_wiki_alone_while_the_librarian_is_off(self):
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": False})
        self.ok("ratul", "POST", "ingest", {})
        for _ in range(300):
            state = self.ok("ratul", "GET", "ingest")
            if not state["running"]:
                break
            time.sleep(0.1)
        self.assertIn("the Librarian is switched off", state["result"])


class TestPublishAll(LibrarianApp):
    def test_several_proposals_are_published_together_and_a_member_cannot(self):
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": True})
        for n in range(3):
            quote = f"Median{n} solved Stripe{n}."
            card = self.ok("geoff", "POST", "cards", {"title": f"Trial {n}", "type": "doc", "summary": quote, "location": {"kind": "server", "path": f"t{n}.txt"}})["id"]
            self.check_source(card, {"from": {"id": f"problem:stripe{n}", "title": f"Stripe{n}"}, "to": {"id": f"method:median{n}", "title": f"Median{n}"}, "kind": "solved by", "quote": quote})
        waiting = self.library_needs("pratyaksh")
        self.assertEqual(len(waiting), 3)
        ids = [x["id"] for x in waiting]
        self.assertEqual(self.call("ratul", "POST", "library/proposals/approve", {"ids": ids})[0], 200)       # a member sees none of them: nothing happens
        self.assertEqual(len(self.library_needs("pratyaksh")), 3)
        done = self.ok("pratyaksh", "POST", "library/proposals/approve", {"ids": ids + ["lib-" + "0" * 24]})
        self.assertEqual((done["approved"], len(done["skipped"])), (3, 1))
        self.assertEqual(self.library_needs("pratyaksh"), [])
        for undo in reversed(done["undos"]):
            self.ok("pratyaksh", "POST", "undo/" + undo, {})
        self.assertEqual(len(self.library_needs("pratyaksh")), 3)                                              # all put back


class TestPasswords(App):
    def test_a_person_sets_their_own_password_and_nobody_can_read_it(self):
        from handoff import core
        key = self.key["ratul"]
        token = self.ok("x", "POST", "login", {"who": "Ratul", "secret": key})["token"]           # before a password: name and key
        self.assertEqual(self.ok(token, "GET", "me")["person"]["id"], "ratul")
        self.assertFalse(self.ok(token, "GET", "me/security")["password_set"])
        self.assertEqual(self.call(token, "POST", "me/password", {"new": "short"})[0], 400)
        self.assertEqual(self.call(token, "POST", "me/password", {"new": "ratul"})[0], 400)
        secret = "harbour-lighthouse-42"
        token = self.ok(token, "POST", "me/password", {"new": secret})["token"]
        self.assertEqual(self.call(key, "GET", "me")[0], 401)                                      # the handed-out key stops working
        self.assertEqual(self.call("x", "POST", "login", {"who": "ratul", "secret": "wrong-password-1"})[0], 401)
        again = self.ok("x", "POST", "login", {"who": "ratul", "secret": secret})["token"]
        self.assertEqual(self.ok(again, "GET", "me")["person"]["id"], "ratul")
        self.assertEqual(self.call(again, "POST", "me/password", {"current": "nope", "new": "another-long-one"})[0], 400)
        stored = (core.data_dir() / "passwords.json").read_text(encoding="utf-8")
        self.assertNotIn(secret, stored)                                                          # kept only as a one-way hash
        self.assertNotIn(secret, json.dumps(self.ok("geoff", "GET", "me")))
        self.assertNotIn("hash", json.dumps(self.ok("geoff", "GET", "me")))
        self.ok(again, "POST", "logout", {})
        self.assertEqual(self.call(again, "GET", "me")[0], 401)                                    # signing out ends that session
        new_key = self.ok("geoff", "POST", "people/ratul/reset-key", {})["key"]                         # forgotten password: the C-suite issues a new key
        self.assertEqual(self.call(token, "GET", "me")[0], 401)                                    # every old sign-in ends
        self.assertEqual(self.call("x", "POST", "login", {"who": "ratul", "secret": secret})[0], 401)
        self.assertEqual(self.ok(new_key, "GET", "me")["person"]["id"], "ratul")
        self.key["ratul"] = new_key

    def test_guessing_is_slowed_down(self):
        for _ in range(8):
            self.call("x", "POST", "login", {"who": "pratyaksh", "secret": "guess-guess-guess"})
        self.assertEqual(self.call("x", "POST", "login", {"who": "pratyaksh", "secret": self.key["pratyaksh"]})[0], 429)


class TestLibrarianFeedback(LibrarianApp):
    def test_validation_repair_and_reviewer_feedback_reach_the_next_run(self):
        self.ok("geoff", "PATCH", "bots/librarian", {"enabled": True})

        def card(title, evidence="A running median solved the harbour stripe."):
            return self.ok("geoff", "POST", "cards", {"title": title, "type": "doc", "summary": evidence,
                           "location": {"kind": "server", "path": "synthetic.txt"}})["id"]

        first = card("First trial")
        valid = {"from": {"id": "problem:harbour-stripe", "title": "Harbour stripe"},
                 "to": {"id": "method:running-median", "title": "Running median"},
                 "kind": "solved by", "quote": "A running median solved the harbour stripe."}
        bad = valid | {"quote": "Fabricated sentence."}
        wrong_scope = valid | {"from": {"id": "mtg-0001"}, "to": {"id": "person:geoff"}}
        FakeAI.script[:] = [json.dumps({"links": [bad, wrong_scope]}), json.dumps({"links": [valid]})]
        response = self.ok("geoff", "POST", "bots/librarian/run", {"task": first})
        self.assertEqual(response["status"], "ok")
        self.assertEqual(len(FakeAI.seen), 2)
        repair = FakeAI.seen[-1]["messages"][0]["content"]
        self.assertIn("Try once more", repair)
        self.assertNotIn(bad["quote"], repair)
        proposal, = self.library_needs("pratyaksh")
        self.assertIn("wrong_relationship", {reason["id"] for reason in proposal["feedback_reasons"]})
        reviewed = self.ok("pratyaksh", "POST", "library/proposals/" + proposal["id"] + "/review",
                           {"approve": False, "feedback": "wrong_relationship"})
        second = card("A different trial", "The old test mentioned a new tool.")
        self.check_source(second)
        prompt = FakeAI.seen[-1]["messages"][0]["content"]
        self.assertIn("Corrections from earlier checks", prompt)
        self.assertIn("Require the sentence to assert", prompt)
        self.assertIn("Copy it exactly", prompt)
        self.assertNotIn(valid["quote"], prompt)
        self.ok("pratyaksh", "POST", "undo/" + reviewed["undo"], {})
        self.check_source(card("Third trial"))
        prompt = FakeAI.seen[-1]["messages"][0]["content"]
        self.assertNotIn("Require the sentence to assert", prompt)
        self.assertIn("Copy it exactly", prompt)


class TestLibrary(App):
    def test_rebuild_and_app_use_the_same_cited_relationships(self):
        import csv
        import shutil
        from handoff import library
        from handoff.store import dump_md

        source = self.ok("geoff", "POST", "cards", {"title": "Harbour trial record", "type": "doc",
                         "location": {"kind": "server", "path": "synthetic.txt"}, "date": "2026-12-08"})
        quote_text = "A running median removed the harbour stripe."
        problem = "problem:harbour-stripe"
        method = "method:running-median"
        edge = {"kind": "solved by", "to": method, "source": source["id"], "quote": quote_text, "date": "2026-12-08"}
        dump_md(self.root / "wiki/problems/harbour-stripe.md",
                {"id": problem, "title": "Harbour stripe", "access": "staff", "library_links": [edge, edge]}, "# Harbour stripe")
        dump_md(self.root / "wiki/methods/running-median.md",
                {"id": method, "title": "Running median", "access": "staff"}, "# Running median")

        _, _, problems = library.rebuild()
        self.assertEqual(problems, [])
        folder = self.root / "wiki/graph"
        first = {f.name: f.read_bytes() for f in folder.iterdir()}
        shutil.rmtree(folder)
        library.rebuild()
        self.assertEqual(first, {f.name: f.read_bytes() for f in folder.iterdir()})
        with (folder / "edges.csv").open(encoding="utf-8", newline="") as f:
            expected = list(csv.DictReader(f))
        self.assertEqual(len(expected), 1)
        self.assertEqual(expected[0], {"s": problem, "t": method, "kind": "solved by", "source": source["id"],
                                       "quote": quote_text, "date": "2026-12-08", "access": "staff"})
        focus = self.ok("ratul", "GET", "graph?focus=" + quote(problem))
        self.assertEqual(focus["edges"], expected)
        self.assertEqual({n["id"] for n in focus["nodes"]}, {problem, method})
        item = self.ok("ratul", "GET", "item/" + quote(method))
        self.assertIn(quote_text, item["facts"][0][1])
        self.assertEqual({link["id"] for link in item["links"]}, {problem, source["id"]})
        self.assertIn(problem, {hit["id"] for hit in self.ok("ratul", "GET", "search?q=harbour+stripe")})
        _, reply, _ = self.say("ratul", f"What solved [{problem}]?", script=[f"Running median [{method}], per [{source['id']}]."])
        self.assertIn(quote_text, FakeAI.seen[-1]["messages"][-1]["content"])
        self.assertEqual({item["id"] for item in reply["sources"]}, {method, source["id"]})


class TestLibraryLocations(App):
    def test_link_to_a_location_uses_current_folder_access(self):
        from handoff.store import dump_md

        directory = self.ok("geoff", "POST", "sources/host",
                            {"path": str(self.data), "name": "Synthetic library folder", "access": "staff"})
        tool = "tool:survey-converter"
        edge = {"kind": "kept in", "to": directory["id"], "source": directory["card"],
                "quote": "The survey converter is in this folder."}
        dump_md(self.root / "wiki/tools/survey-converter.md",
                {"id": tool, "title": "Survey converter", "access": "staff", "library_links": [edge]}, "# Survey converter")
        focused = "graph?focus=" + quote(tool)
        self.assertEqual(self.ok("ratul", "GET", focused)["edges"][0]["t"], directory["id"])
        self.ok("geoff", "PATCH", "sources/" + directory["id"], {"access": "leads"})
        self.assertEqual(self.ok("ratul", "GET", focused)["edges"], [])
        self.assertEqual(self.ok("pratyaksh", "GET", focused)["edges"][0]["access"], "leads")


class TestLibraryVisibility(App):
    def test_hidden_evidence_and_invalid_links_are_excluded(self):
        from handoff import library
        from handoff.store import dump_md

        secret = self.ok("geoff", "POST", "cards", {"title": "Restricted evidence", "type": "doc",
                         "location": {"kind": "server", "path": "synthetic.txt"}, "access": "leads"})
        problem, method = "problem:visibility-sample", "method:visibility-sample"
        edge = {"kind": "tried", "to": method, "source": secret["id"], "quote": "A restricted sentence."}
        dump_md(self.root / "wiki/problems/visibility-sample.md",
                {"id": problem, "title": "Visibility sample", "access": "staff",
                 "library_links": [edge, edge | {"kind": "invented"}, edge | {"to": problem}, edge | {"quote": ""},
                                   edge | {"date": "20261208"}, edge | {"to": "method:missing"}]}, "# Visibility sample")
        dump_md(self.root / "wiki/methods/visibility-sample.md",
                {"id": method, "title": "Visibility method", "access": "staff"}, "# Visibility method")
        dump_md(self.root / "wiki/tools/restricted-tool.md",
                {"id": "tool:restricted-tool", "title": "Restricted tool", "access": "leads"}, "# Restricted tool")

        _, _, problems = library.rebuild()
        self.assertEqual(len(problems), 5)
        folder = self.root / "wiki/graph"
        for f in folder.iterdir():
            content = f.read_text(encoding="utf-8")
            for restricted in (secret["id"], secret["title"], edge["quote"], "Restricted tool"):
                self.assertNotIn(restricted, content)
        member = self.ok("ratul", "GET", "item/" + quote(problem))
        self.assertEqual(member["facts"], [])
        self.assertEqual(member["links"], [])
        self.assertEqual(self.call("ratul", "GET", "item/tool%3Arestricted-tool")[0], 404)
        self.assertEqual(self.call("lab", "GET", "item/" + quote(problem))[0], 404)
        lead = self.ok("pratyaksh", "GET", "item/" + quote(problem))
        self.assertEqual(len(lead["facts"]), 1)
        self.assertIn(edge["quote"], lead["facts"][0][1])
        self.say("ratul", f"What did we try for [{problem}]?", script=["I could not find that."])
        self.assertNotIn(edge["quote"], FakeAI.seen[-1]["messages"][-1]["content"])


class TestWiki(App):
    def test_wiki_projects_show_action_items_before_any_page_is_published(self):
        index = self.ok("ratul", "GET", "wiki")
        self.assertIn("project:bedrock", {page["id"] for page in index["pages"]})
        task = self.ok("geoff", "POST", "tasks",
                       {"title": "Confirm the survey reference", "owner": "ratul", "project": "bedrock"})
        project = self.ok("ratul", "GET", "wiki/project%3Abedrock")
        self.assertEqual(project["body"], "")
        self.assertIn(task["id"], {t["id"] for t in project["project_records"]["Action items"]})
        self.assertIn(task["id"], {t["id"] for t in self.ok("ratul", "GET", "tasks")})
        self.assertEqual(self.call("lab", "GET", "wiki")[0], 404)
        self.assertEqual(self.call("lab", "GET", "wiki/project%3Abedrock")[0], 404)

    def test_pages_backlinks_search_and_directory_follow_source_access(self):
        from handoff.store import dump_md

        source = self.ok("geoff", "POST", "cards", {"title": "Calibration trial", "type": "doc",
                         "location": {"kind": "server", "path": "synthetic.txt"}, "date": "2026-12-08"})
        first, second = "problem:calibration-drift", "method:stable-baseline"
        evidence = "A stable baseline reduced calibration drift."
        link = {"kind": "solved by", "to": second, "source": source["id"], "quote": evidence}
        dump_md(self.root / "wiki/problems/calibration-drift.md",
                {"id": first, "title": "Calibration drift", "access": "staff", "library_links": [link]}, "# Calibration drift")
        dump_md(self.root / "wiki/methods/stable-baseline.md",
                {"id": second, "title": "Stable baseline", "access": "staff"}, "# Stable baseline\n\nTrack the harbour baseline.")
        method = self.ok("ratul", "GET", "wiki/" + quote(second))
        backlink, = method["backlinks"]
        self.assertEqual(backlink["page"]["id"], first)
        self.assertEqual(backlink["source"]["id"], source["id"])
        self.assertEqual(backlink["quote"], evidence)
        self.assertEqual(backlink["date"], "2026-12-08")
        self.assertIn(second, {p["id"] for p in self.ok("ratul", "GET", "wiki?q=harbour+baseline")["results"]})
        self.ok("geoff", "PATCH", "cards/" + source["id"], {"access": "leads"})
        self.assertEqual(self.ok("ratul", "GET", "wiki/" + quote(second))["backlinks"], [])
        self.assertEqual(len(self.ok("pratyaksh", "GET", "wiki/" + quote(second))["backlinks"]), 1)

        folder = self.ok("geoff", "POST", "sources/host",
                         {"path": str(self.data), "name": "Harbour archive", "access": "staff"})
        self.assertEqual(self.ok("ratul", "GET", "wiki/" + folder["id"])["location"]["files"], 2)
        self.ok("geoff", "PATCH", "sources/" + folder["id"], {"access": "leads"})
        self.assertEqual(self.call("ratul", "GET", "wiki/" + folder["id"])[0], 404)
        self.assertNotIn(folder["id"], {p["id"] for p in self.ok("ratul", "GET", "wiki")["pages"]})


class TestHandEditsSurvive(App):
    """People edit these files by hand. Saving through the app keeps what they typed."""
    ai_on = False

    def test_frontmatter_written_by_hand_is_kept(self):
        from handoff.store import dump_md, load_md
        f = self.root / "knowledge" / "cards" / "doc-9001.md"
        f.write_text('﻿---\nid: "doc-9001"\ntitle: Hand written\naliases:\n  - one\n  - two\nkinds: [sss, noise]\n# a comment someone left\naccess: "staff"\n---\n\nBody text.\n', encoding="utf-8")
        fm, body = load_md(f)
        self.assertEqual((fm["id"], fm["title"], fm["aliases"], fm["kinds"]), ("doc-9001", "Hand written", ["one", "two"], ["sss", "noise"]))   # a BOM no longer hides it
        dump_md(f, fm | {"summary": "Added by the app"}, body)
        text = f.read_text(encoding="utf-8")
        for line in ("title: Hand written", "aliases:\n  - one\n  - two", "kinds: [sss, noise]", "# a comment someone left", 'summary: "Added by the app"'):
            self.assertIn(line, text)
        before = f.stat().st_mtime_ns
        dump_md(f, load_md(f)[0], body)
        self.assertEqual(f.stat().st_mtime_ns, before)                                       # nothing changed, nothing written

    def test_bot_md_keeps_hand_sections_and_keys(self):
        f = self.core.vault() / "bots" / "meeting-notes" / "BOT.md"
        text = f.read_text(encoding="utf-8").replace("---\n", "---\nowner_note: \"ask Geoff first\"\n", 1)
        f.write_text(text.rstrip() + "\n\n## Notes from Geoff\nKeep the summaries short.\n", encoding="utf-8")
        self.ok("geoff", "PATCH", "bots/meeting-notes", {"job": "Reads meeting notes."})
        from handoff import bots, scheduler
        b = bots.get("meeting-notes")
        scheduler._finish(b["id"], b["schedules"][0]["id"], {"status": "ok"})                # the scheduler's own save, every run
        text = f.read_text(encoding="utf-8")
        self.assertIn("## Notes from Geoff\nKeep the summaries short.", text)
        self.assertIn('owner_note: "ask Geoff first"', text)
        self.assertIn("Reads meeting notes.", text)


class TestReadOnly(App):
    """The agent writes only inside its own folder and data folder. Connected folders, servers and Drive are read."""
    ai_on = False

    def test_writes_outside_the_agent_are_refused(self):
        from handoff import store
        outside = self.tmp / "survey" / "reports" / "harbour plan.md"
        before = outside.read_text(encoding="utf-8")
        for write in (lambda: store.write_atomic(outside, "changed"), lambda: store.dump_md(outside, {"id": "x"}, "changed"),
                      lambda: store.append_line(outside, "changed"), lambda: store.save_json(self.tmp / "elsewhere.json", {})):
            self.assertRaises(PermissionError, write)
        self.assertEqual(outside.read_text(encoding="utf-8"), before)
        self.assertFalse((self.tmp / "elsewhere.json").exists())
        store.write_atomic(self.root / "inbox" / "fine.txt", "inside")                       # its own folder is fine
        (self.root / "inbox" / "fine.txt").unlink()

    def test_a_folder_overlapping_the_agent_cannot_be_connected(self):
        for p in (self.core.data_dir(), self.core.data_dir().parent):
            code, out = self.call("geoff", "POST", "sources/host", {"path": str(p), "access": "exec-only"})
            self.assertEqual(code, 400, out)


class TestNotesWaitWhileTheBotIsOff(App):
    ai_on = False

    def test_folder_notes_wait_then_are_filed_at_their_level(self):
        self.ok("geoff", "PATCH", "bots/meeting-notes", {"enabled": False})
        d = self.tmp / "held"; d.mkdir()
        s = self.ok("geoff", "POST", "sources/host", {"path": str(d), "access": "exec-only", "notes_access": "leads"})
        (d / "Pier sync.txt").write_text("Title: Pier sync\nDate: 2026-12-10\nAttendees: Geoff\n\nNext steps\n- [Ratul] Survey the pier pilings\n", encoding="utf-8")
        self.ok("geoff", "POST", f"sources/{s['id']}/refresh", {})
        tasks = lambda: [t for t in self.ok("geoff", "GET", "tasks") if "pier pilings" in t["title"].lower()]
        self.assertFalse(tasks())                                                            # the bot is off: nothing filed
        up = self.call("geoff", "POST", "upload?name=" + quote("Quay sync.txt") + "&access=staff",
                       raw=b"Title: Quay sync\nDate: 2026-12-10\nAttendees: Geoff\n\nNext steps\n- [Ratul] Measure the quay wall\n")
        self.assertEqual(up[0], 200, up)
        self.assertTrue([t for t in self.ok("geoff", "GET", "tasks") if "quay wall" in t["title"].lower()])   # a person's upload is read at once
        self.assertFalse(tasks())                                                            # and does not take the held note with it
        self.ok("geoff", "PATCH", "bots/meeting-notes", {"enabled": True})
        for _ in range(100):
            if tasks():
                break
            time.sleep(0.1)
        self.assertEqual(tasks()[0]["access"], "leads")                                      # switched on: filed, at the folder's notes level


class TestActionItems(App):
    def test_add_to_action_items_works_with_and_without_the_ai(self):
        asked = len(FakeAI.seen)
        _, m, _ = self.say("ratul", "add to action items: rerun the LAS ground classification on bedrock by Friday", ["the AI must not be asked"])
        t = next(t for t in self.ok("ratul", "GET", "tasks") if t["title"].startswith("Rerun the LAS ground classification"))
        self.assertEqual((t["owner"], t["project"], t["review"]), ("ratul", "bedrock", "reviewed"))
        self.assertIn("las-files", t["topics"]); self.assertTrue(t["due"])
        self.assertIn(f"[{t['id']}]", m["text"]); self.assertEqual(len(FakeAI.seen), asked)  # no AI call for this phrase
        self.assertTrue(any(s["undo"] for s in m["steps"]))
        log = (self.root / "log.md").read_text(encoding="utf-8")
        self.assertRegex(log, rf"## \[\d{{4}}-\d\d-\d\d\] task \| task\.add {t['id']} \(from chat\) \| ratul")
        self.assertNotIn("Rerun the LAS", log)                                               # ids only, never titles

        cid, _, _ = self.say("ratul", "We still need to book the crane barge", ["Noted."])
        _, m, _ = self.say("ratul", "add this to action items", chat=cid)
        t = next(t for t in self.ok("ratul", "GET", "tasks") if t["title"] == "We still need to book the crane barge")
        self.assertEqual((t["review"], t["project"], t["topics"]), ("needs-review", "", []))  # nothing matched: it waits to be sorted
        self.assertIn(t["id"], [n["id"] for n in self.ok("ratul", "GET", "needs")])

        _, m, _ = self.say("geoff", "Add for Ratul: check the GPU quota on ninja to my action items")
        self.assertTrue([t for t in self.ok("ratul", "GET", "tasks") if t["title"].lower().startswith("check the gpu quota") and t["owner"] == "ratul" and "infrastructure" in t["topics"]])
        _, m, _ = self.say("ratul", "action item: for Geoff: sign the budget")
        self.assertIn("could not", m["text"].lower())                                       # a member cannot give tasks upwards


class TestMapAndLog(App):
    ai_on = False

    def test_map_shows_decisions_projects_and_folders(self):
        s = self.ok("geoff", "POST", "sources/host", {"path": str(self.data), "access": "staff", "project": "bedrock"})
        d = self.ok("geoff", "POST", "decisions", {"title": "Use the small boat", "decision": "Small boat for the harbour", "project": "bedrock", "tags": ["las-files"], "decided_by": "geoff"})
        self.ok("geoff", "POST", f"decisions/{d['id']}/confirm", {})
        g = self.ok("geoff", "GET", "graph")
        kinds = {n["id"]: n["type"] for n in g["nodes"]}
        dec = next(n["id"] for n in g["nodes"] if n["type"] == "decision" and n["label"] == "Use the small boat")
        card = s.get("card")
        self.assertEqual(kinds.get("project:bedrock"), "project")
        self.assertTrue(any(v == "folder" for v in kinds.values()))
        pairs = {(e["s"], e["t"]) for e in g["edges"]}
        self.assertIn((dec, "project:bedrock"), pairs); self.assertIn((dec, "topic:las-files"), pairs); self.assertIn((dec, "person:geoff"), pairs)
        if card:
            self.assertIn((card, "project:bedrock"), pairs)
        log = (self.root / "log.md").read_text(encoding="utf-8")
        self.assertIn(f"] setup | source.add {s['id']} | geoff", log)
        self.assertRegex(log, r"\] decision \| decision\.confirm dr-\d+ D-\d+ \| geoff")
        self.assertNotIn("graphify", (APP / "ui" / "knowledge.js").read_text(encoding="utf-8").lower())


class TestMeetingFolders(App):
    """One Drive folder per meeting, set up by the C-suite. Stand-in Google."""

    def test_each_folder_files_its_own_meetings(self):
        from urllib.parse import unquote
        from handoff import drive, meeting_folders, recall
        doc, fold = "application/vnd.google-apps.document", drive.FOLDER
        note = lambda what: f"## **Weekly**\n\n**Attendees:** Geoff, Ratul\nDate: 2026-12-10\n\n## Next steps\n\n- [Ratul] {what} by Friday\n"
        files = {"IRIS000000000000000001": ("Iris", fold, None, ""), "BHUMI00000000000000001": ("Bhumi", fold, None, ""),
                 "f1": ("Weekly - Notes by Gemini", doc, "IRIS000000000000000001", "## **Weekly**\n\n### **Next steps**\n\n- [ ] \\[Ratul Example\\] Calibrate the iris camera: Do it on the bench.  \n"),
                 "f2": ("Budget sheet", doc, "IRIS000000000000000001", "title: budget\nNumbers only."),
                 "f3": ("Weekly", doc, "BHUMI00000000000000001", note("Fetch the bhumi imagery"))}
        entry = lambda i: {"id": i, "name": files[i][0], "mimeType": files[i][1], "modifiedTime": "2026-12-10T10:00:00Z", "parents": [files[i][2]] if files[i][2] else []}

        def fake(url, data=None, headers=None, raw=False, hosts=None, **k):
            self.assertEqual(hosts, drive.HOSTS)
            url = unquote(url)
            if raw:
                return files[url.split("/files/")[1].split("/")[0].split("?")[0]][3].encode()
            if "/files/" in url:
                return entry(url.split("/files/")[1].split("?")[0])
            q = url.split("?q=")[1].split("&pageSize")[0]
            if q.startswith("name = "):
                return {"files": [entry(i) for i in files if files[i][0] == q.split("'")[1] and files[i][1] == fold]}
            if " in parents" in q:
                return {"files": [entry(i) for i in files if files[i][2] == q.split("'")[1]]}
            return {"files": [entry(i) for i in files if "Notes by Gemini" not in q or "Notes by Gemini" in files[i][0]]}
        real, tok = drive.request, drive._token
        drive.request, drive._token = fake, lambda sa: "T"
        try:
            body = {"name": "Iris", "folder": "https://drive.google.com/drive/folders/IRIS000000000000000001", "access": "staff"}
            self.assertIn("connect Google Drive first", self.call("geoff", "POST", "meeting-folders", body)[1]["error"].lower().replace("google drive", "Google Drive"))
            key = json.dumps({"type": "service_account", "client_email": "agent@x.iam.gserviceaccount.com", "private_key": "-----BEGIN PRIVATE KEY-----x"})
            self.ok("geoff", "PUT", "drive", {"key_file": key})
            self.assertEqual(self.call("pratyaksh", "POST", "meeting-folders", body)[0], 403)        # leads cannot set one up
            iris = self.ok("geoff", "POST", "meeting-folders", body)
            self.assertEqual((iris["notes"], iris["skipped"], iris["project"]), (1, 1, "iris"), iris)
            bhumi = self.ok("geoff", "POST", "meeting-folders", {"name": "Bhumi", "folder": "Bhumi"})   # by folder name
            self.assertEqual(bhumi["notes"], 1, bhumi)
            drive.refresh(drive._source()["id"])                                          # the account-wide look again
            got = [(m.get("series"), m["project"]) for m in self.ok("geoff", "GET", "meetings") if m.get("series")]
            self.assertEqual(sorted(got), [("Bhumi", "bhumi"), ("Iris", "iris")])                    # once each, never mixed
            mine = [t for t in self.ok("geoff", "GET", "tasks") if "iris camera" in t["title"]]
            self.assertEqual([t["project"] for t in mine], ["iris"])
            index = (self.root / "meetings" / "INDEX.md").read_text(encoding="utf-8")
            self.assertIn("Iris: ", index)
            self.ok("geoff", "DELETE", "meeting-folders/" + iris["id"])
            self.assertIn("Iris", [m.get("series") for m in self.ok("geoff", "GET", "meetings")])      # what was filed stays
        finally:
            drive.request, drive._token = real, tok
            drive._tok.clear()


class TestIndexAndLog(App):
    ai_on = False

    def test_index_is_the_same_for_everyone_and_log_is_filtered(self):
        t = self.ok("geoff", "POST", "tasks", {"title": "Secret board matter", "owner": "geoff", "access": "exec-only"})
        self.say("geoff", "add to action items: open quay check")
        self.core.log("task", "task.add " + t["id"] + " (from chat)", "geoff")
        rows = lambda who: [(g["name"], r["id"], r["title"]) for g in self.ok(who, "GET", "index") for r in g["rows"]]
        self.assertEqual(rows("geoff"), rows("ratul"))                                    # information-centric: one index, built in the wiki
        self.assertNotIn(t["id"], {r[1] for r in rows("geoff")})                          # restricted items are never in it
        self.assertTrue(any(r[2] == "Open quay check" for r in rows("ratul")))
        boss, member = self.ok("geoff", "GET", "log"), self.ok("ratul", "GET", "log")
        self.assertTrue(any(t["id"] in x["what"] and x["items"][0]["title"] == "Secret board matter" for x in boss))
        self.assertFalse(any(t["id"] in x["what"] for x in member))                        # not even the number
        for path in ("log", "index", "gaps"):
            self.assertEqual(self.call("lab", "GET", path)[0], 403)


class TestCatalogFirst(App):
    """Chat reads the wiki's index first, like the Work Engine, then the items it points to and their links. Full search only as a fallback."""

    def test_same_question_same_items_for_everyone(self):
        from handoff import recall
        q = "What about the ground classification baseline?"
        picked = recall.pick(q)
        self.assertIn("task-0005", picked)
        sent = {}
        for who in ("ratul", "pratyaksh"):
            self.say(who, q, ["ok"])
            body = FakeAI.seen[-1]["messages"][-1]["content"]
            sent[who] = body[body.index("From the wiki"):]
        self.assertEqual(sent["ratul"], sent["pratyaksh"])                               # a member and a lead are given the same wiki pages
        self.assertIn("Linked to those (one step out)", sent["ratul"])
        self.assertNotIn("found by searching every file", sent["ratul"])

    def test_full_search_only_when_the_index_points_nowhere(self):
        self.say("geoff", "berth seven dredging", ["ok"])
        body = FakeAI.seen[-1]["messages"][-1]["content"]
        self.assertNotIn("From the wiki", body)
        _, m, _ = self.say("geoff", "q4 compensation salary bands", ["ok"])
        self.assertTrue(any("searched every file" in s["say"] for s in m["steps"]) or "Q4 compensation" in json.dumps(FakeAI.seen[-1]))

    def test_gap_engine_records_reads_and_does_not_repeat(self):
        q = "Who calibrated the tide gauge at harbour north?"
        _, m, _ = self.say("ratul", q, ["I could not find that."])
        gap = next(s["say"] for s in m["steps"] if "gap list" in s["say"])
        self.assertIn("Added to the gap list as G-", gap)
        text = (self.root / "gap-engine" / "gaps.md").read_text(encoding="utf-8")
        self.assertIn("| open |", text); self.assertIn("tide gauge at harbour north", text)
        _, m, _ = self.say("pratyaksh", "tide gauge calibration at harbour north", ["I could not find that."])
        self.assertIn("Known gaps on this", FakeAI.seen[-1]["messages"][-1]["content"])
        self.assertFalse(any("Added to the gap list" in s["say"] for s in m["steps"]))  # a lead's question is never written to the shared file
        self.say("ratul", "who calibrated the harbour north tide gauge", ["I could not find that."])
        self.assertEqual(text.count("harbour north") , (self.root / "gap-engine" / "gaps.md").read_text(encoding="utf-8").count("harbour north"))
        self.assertTrue(any("tide gauge" in g["what"] for g in self.ok("ratul", "GET", "gaps")))

    def test_file_an_answer_into_the_wiki_and_undo(self):
        cid, m, _ = self.say("geoff", "What about the ground classification baseline?", ["The baseline run is done [task-0005]."])
        self.assertTrue(m["fileable"])
        n = len(self.ok("geoff", "GET", f"chats/{cid}")["messages"]) - 1
        r = self.ok("geoff", "POST", f"chats/{cid}/file/{n}", {})
        self.assertTrue(r["id"].startswith("ans-")); self.assertEqual(r["access"], "staff")
        index = (self.root / "knowledge" / "cards" / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn(r["id"], index)
        self.assertEqual(self.call("geoff", "POST", f"chats/{cid}/file/{n}", {})[0], 400)  # once only
        from handoff import recall
        self.assertIn(r["id"], recall.pick("ground classification baseline", limit=20))  # the next question finds it in the index
        _, m2, _ = self.say("ratul", "What about the ground classification baseline?", ["ok"])
        self.assertFalse(m2.get("fileable"))                                               # members cannot file into the wiki
        self.ok("geoff", "POST", f"chats/{cid}/undo/{r['undo']}", {})
        self.assertNotIn(r["id"], (self.root / "knowledge" / "cards" / "INDEX.md").read_text(encoding="utf-8"))
        self.assertNotIn("filed", self.ok("geoff", "GET", f"chats/{cid}")["messages"][n])

    def test_filed_answer_keeps_the_level_of_what_it_cites(self):
        t = self.ok("geoff", "POST", "tasks", {"title": "Board pay review", "owner": "geoff", "access": "exec-only"})
        cid, m, _ = self.say("geoff", "board pay review status", [f"It is open [{t['id']}]."])
        n = len(self.ok("geoff", "GET", f"chats/{cid}")["messages"]) - 1
        r = self.ok("geoff", "POST", f"chats/{cid}/file/{n}", {})
        self.assertEqual(r["access"], "exec-only")
        self.assertNotIn(r["id"], (self.root / "knowledge" / "cards" / "INDEX.md").read_text(encoding="utf-8"))


class TestNotesAndBrief(App):
    """Quick notes are written by hand and read by the whole team. The pre-meeting brief is for the C-suite and uses no AI."""
    ai_on = False

    def add(self, who, **kw):
        body = {"text": "Iris kickoff moved to Thursday. Ask about the GPU quota.", "project": "iris", "topics": ["infrastructure"]} | kw
        return self.call(who, "POST", "quick-notes", body)

    def test_the_whole_team_reads_a_note_and_it_is_filed_and_findable(self):
        from handoff import recall
        code, n = self.add("ratul")
        self.assertEqual(code, 200, n)
        for who in ("geoff", "ratul", "pratyaksh"):
            self.assertIn(n["id"], [x["id"] for x in self.ok(who, "GET", "quick-notes")["notes"]])
        self.assertIn(n["id"], (self.root / "notes" / "INDEX.md").read_text(encoding="utf-8"))
        self.assertIn(n["id"], (self.root / "knowledge" / "topics" / "infrastructure.md").read_text(encoding="utf-8"))
        self.assertIn(n["id"], recall.pick("when was the Iris kickoff moved"))
        self.assertIn(n["id"], [r["id"] for g in self.ok("ratul", "GET", "index") if g["name"] == "Notes" for r in g["rows"]])
        self.assertEqual(self.ok("ratul", "GET", "item/" + n["id"])["kind"], "note")
        graph = self.ok("geoff", "GET", "graph")
        self.assertTrue({"topic:infrastructure", "project:iris"} <= {e["t"] for e in graph["edges"] if e["s"] == n["id"]})

    def test_a_note_needs_a_project_and_only_known_tags(self):
        self.assertEqual(self.add("ratul", project="")[0], 400)
        self.assertEqual(self.add("ratul", topics=["made-up"])[0], 400)
        self.assertEqual(self.add("ratul", topics=[], text="nothing to go on")[1]["topics"], [])         # tags are optional: the project is what matters
        code, n = self.add("ratul", topics=[], text="The server disk is nearly full")            # picked from the words
        self.assertEqual((code, n["topics"]), (200, ["infrastructure"]))
        self.assertEqual(self.add("lab")[0], 403)
        self.assertEqual(self.call("lab", "GET", "quick-notes")[0], 403)

    def test_running_notes_carry_a_project_and_an_optional_sub_project(self):
        from handoff import recall
        a = self.add("ratul", subproject="  Sensor   rig ", text="Cable run measured at forty metres.", topics=[])[1]
        b = self.add("pratyaksh", subproject="sensor RIG", text="Second cable measured.", topics=[])[1]
        self.assertEqual((a["project"], a["subproject"], b["subproject"]), ("iris", "Sensor rig", "Sensor rig"))   # one spelling per sub-project
        self.assertEqual(self.add("ratul", text="No sub-project here.", topics=[])[1]["subproject"], "")
        self.assertEqual(self.ok("ratul", "GET", "quick-notes")["subprojects"], {"iris": ["Sensor rig"]})
        self.assertIn(a["id"], recall.pick("sensor rig cable"))
        self.assertIn("Sensor rig", [f[1] for f in self.ok("ratul", "GET", "item/" + a["id"])["facts"]])
        self.assertIn("Sensor rig", (self.root / "notes" / "INDEX.md").read_text(encoding="utf-8"))
        self.assertEqual(self.add("ratul", project="not-a-project")[0], 400)

    def test_only_the_writer_or_the_c_suite_changes_a_note(self):
        nid = self.add("pratyaksh")[1]["id"]
        self.assertEqual(self.call("ratul", "PATCH", "quick-notes/" + nid, {"text": "Changed"})[0], 403)
        self.assertEqual(self.call("ratul", "DELETE", "quick-notes/" + nid)[0], 403)
        self.ok("pratyaksh", "PATCH", "quick-notes/" + nid, {"text": "Changed by the writer"})
        self.assertEqual(self.ok("ratul", "GET", "item/" + nid)["body"], "Changed by the writer")
        self.ok("geoff", "DELETE", "quick-notes/" + nid)
        self.assertNotIn(nid, (self.root / "notes" / "INDEX.md").read_text(encoding="utf-8"))

    def test_a_note_cannot_point_at_a_meeting_only_some_may_open(self):
        from handoff.store import dump_md
        dump_md(self.root / "meetings" / "mtg-0900.md", {"id": "mtg-0900", "title": "Board", "date": "2026-12-01", "access": "exec-only", "attendees": []}, "x")
        self.assertEqual(self.add("geoff", meeting="mtg-0900")[0], 400)

    def test_brief_is_for_the_c_suite_and_lists_what_needs_attention(self):
        from handoff.store import dump_md
        dump_md(self.root / "meetings" / "mtg-0901.md", {"id": "mtg-0901", "title": "Iris weekly", "series": "Iris", "project": "iris", "date": "2026-01-05",
                "access": "staff", "attendees": ["geoff"], "tasks_extracted": []}, "Agreed the sensor plan.\n\n## Still open\n- Vendor quote")
        late = self.ok("geoff", "POST", "tasks", {"title": "Send the Iris vendor quote", "owner": "ratul", "due": "2026-01-10", "project": "iris"})
        note = self.add("ratul", series="Iris")[1]
        for who in ("ratul", "pratyaksh", "lab"):
            self.assertEqual(self.call(who, "GET", "pre-brief")[0], 403)
        self.assertIn("meeting:Iris", [c["key"] for c in self.ok("geoff", "GET", "pre-brief")["choices"]])
        b = self.ok("geoff", "GET", "pre-brief?key=meeting%3AIris")
        self.assertEqual(b["last"]["id"], "mtg-0901")
        self.assertEqual(b["last"]["still_open"], ["Vendor quote"])
        self.assertEqual([(r["id"], r["why"]) for r in b["attention"]], [(late["id"], ["overdue"])])
        self.assertIn(note["id"], [n["id"] for n in b["notes"]])
        self.assertIn("1 overdue", " ".join(b["short"]))
        for part in ("Pre-meeting brief: Iris", late["id"], "mtg-0901", note["id"]):
            self.assertIn(part, b["text"])
        self.assertEqual(self.call("geoff", "GET", "pre-brief?key=meeting%3ANope")[0], 404)

    def test_brief_covers_the_last_two_meetings_and_keeps_older_work_apart(self):
        from handoff.store import dump_md
        for n, day in ((1, "2026-01-05"), (2, "2026-02-02"), (3, "2026-03-02")):
            dump_md(self.root / "meetings" / f"mtg-091{n}.md", {"id": f"mtg-091{n}", "title": f"Nodal weekly {n}", "series": "Nodal", "project": "",
                    "date": day, "access": "staff", "attendees": ["geoff"], "tasks_extracted": []}, f"Meeting {n}.")
        def task(tid, mid, day):
            dump_md(self.root / "tasks" / f"{tid}.md", {"id": tid, "title": "Task from " + mid, "status": "open", "owner": "ratul", "due": None, "topics": [],
                    "project": "", "source": {"meeting": mid}, "history": [{"date": day, "meeting": mid, "from": None, "to": "open"}], "access": "staff"}, "")
        task("task-0911", "mtg-0911", "2026-01-05")
        task("task-0912", "mtg-0912", "2026-02-02")
        b = self.ok("geoff", "GET", "pre-brief?key=meeting%3ANodal")
        self.assertEqual((b["last"]["id"], b["before"]["id"]), ("mtg-0913", "mtg-0912"))
        shown = [r["id"] for r in b["attention"] + b["open"]]
        self.assertIn("task-0912", shown)
        self.assertNotIn("task-0911", shown)
        self.assertEqual([r["id"] for r in b["uncleared"]], ["task-0911"])               # kept, but out of the way
        self.assertIn("1 older item still uncleared", " ".join(b["short"]))

if __name__ == "__main__":
    unittest.main()
