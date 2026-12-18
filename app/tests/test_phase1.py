"""Phase 1 checks. Run from app/:  python -I -m unittest discover -s tests -v
Everything runs in a throwaway copy of the folder, so the real folder is never written to.
Set HANDOFF_REAL_NOTES to a folder of real Gemini exports to also check the parser on them (read only, nothing is stored)."""
import io, json, os, shutil, sys, tempfile, unittest
from pathlib import Path

APP = Path(__file__).resolve().parent.parent
ROOT_SRC = Path(os.environ.get("HANDOFF_RULES") or APP.parent)      # where the rule files are; on Ninja they live in another folder
sys.path.insert(0, str(APP))
COPY = ["workflows", "knowledge/meetings.md", "knowledge/names.md", "knowledge/projects.md", "knowledge/tags.md", "knowledge/locations.md", "ACCESS.md", "CLAUDE.md", "CONTEXT.md"]


def fresh():
    tmp = Path(tempfile.mkdtemp(prefix="handoff-test-"))
    (tmp / "root").mkdir()
    for c in COPY:
        src, dst = ROOT_SRC / c, tmp / "root" / c
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src, dst) if src.is_dir() else shutil.copy(src, dst)
    # WHY: these files fill up with real decisions (names judged, dates set, projects re-filed); the checks use fixed copies, not the live ones
    for f in (Path(__file__).parent / "fixtures").rglob("*.md"):
        shutil.copy(f, tmp / "root" / f.relative_to(Path(__file__).parent / "fixtures"))
    os.environ.update(HANDOFF_ROOT=str(tmp / "root"), HANDOFF_DATA=str(tmp / "data"), HANDOFF_SEED_SAMPLES="1")
    return tmp


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = fresh()
        from handoff import core, seed, people as pp
        cls.core, cls.pp = core, pp
        seed.run()
        cls.root = core.root()
        cls.by = {p["id"]: p for p in pp.load()}

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


class TestParser(unittest.TestCase):
    def test_sample_gemini_note(self):
        from handoff import extract
        f = next((APP / "sample-notes").glob("*Review*Gemini.md"))
        n = extract.parse_note(f.read_text(encoding="utf-8"), f.name)
        self.assertEqual(n["format"], "gemini")
        self.assertEqual((len(n["items"]), len(n["decisions"]), len(n["attendees"])), (3, 2, 4))
        self.assertEqual(n["date"], "2026-12-01")
        self.assertEqual(n["title"], "[SAMPLE] Bedrock LAS Review")
        self.assertEqual(n["items"][0]["owners"], ["Ratul Example"])
        self.assertNotIn("\\", n["items"][0]["quote"])           # Google's backslash escapes are removed

    def test_plain_note_still_parses(self):
        from handoff import extract
        f = next((APP / "sample-notes").glob("*.txt"))
        n = extract.parse_note(f.read_text(encoding="utf-8"), f.stem)
        self.assertEqual(n["format"], "plain")
        self.assertTrue(n["items"])

    def test_not_a_note(self):
        from handoff import extract
        self.assertFalse(extract.is_note("# Inbox\n\nDrop files here.", "README.md"))
        for text in ('---\ntitle: "Machine Living Atlas"\n---\nBody.', "class A:\n    title: str\n", "# Plan\n\nNext steps\n- write the parser\n",
                     "Title: Design\nDate: 2026-12-01\n\nOverview text.", "Attendees: Geoff, Ratul\n\nNext steps\n\nNothing was agreed."):
            self.assertFalse(extract.is_note(text, "MEMORY.md"), text)
        self.assertTrue(extract.is_note("Attendees: Geoff\n\nAction items:\n\n- [Ratul] Check the cable\n", "sync.txt"))

    @unittest.skipUnless(os.environ.get("HANDOFF_REAL_NOTES"), "no real notes folder given")
    def test_real_notes(self):
        from handoff import extract
        files = sorted(Path(os.environ["HANDOFF_REAL_NOTES"]).glob("*.md"))
        self.assertTrue(files)
        for f in files:
            n = extract.parse_note(f.read_text(encoding="utf-8"), f.name)
            self.assertEqual(n["format"], "gemini")
            self.assertTrue(n["items"] and n["decisions"] and n["attendees"] and n["details"] and n["summary"], f.name)
            self.assertTrue(all(i["owners"] and i["title"] and i["quote"] for i in n["items"]))
            self.assertLess(n["notes_chars"], n["transcript_chars"] + n["notes_chars"])


class TestOneHome(Base):
    def test_roster_in_folder_keys_outside(self):
        self.assertTrue((self.root / "people" / "geoff.md").exists())
        for f in self.root.rglob("*"):
            if f.is_file() and f.suffix == ".md":
                self.assertNotIn("key_hash", f.read_text(encoding="utf-8"), f)
        self.assertTrue((self.core.data_dir() / "auth.json").exists())
        for sub in ("secrets", "audit.log", "settings.json"):
            self.assertFalse((self.root / sub).exists(), sub)

    def test_meetings_tasks_in_folder(self):
        self.assertTrue(list((self.root / "meetings").glob("mtg-*.md")))
        self.assertTrue(list((self.root / "tasks").glob("task-*.md")))
        self.assertFalse((self.root / "tasks" / "items").exists())
        self.assertTrue((self.root / "tasks" / "INDEX.md").exists())
        self.assertTrue((self.root / "knowledge" / "topics" / "las-files.md").exists())

    def test_index_lists_staff_level_only(self):
        from handoff import tasks as tk
        allt = tk.load_all()
        staff = [t for t in allt if t["access"] in ("all", "staff")]
        self.assertTrue(len(staff) < len(allt), "sample data should include a restricted task")
        idx = (self.root / "tasks" / "INDEX.md").read_text(encoding="utf-8")
        listed = {l.split("|")[1].strip() for l in idx.splitlines() if l.startswith("| task-")}
        self.assertEqual(listed, {t["id"] for t in staff})              # a file anyone can open never lists a restricted task


class TestScreens(Base):
    def test_graph_search_and_topics_still_work(self):
        from handoff import catalog, search
        g = self.by["geoff"]
        self.assertTrue((self.root / "knowledge" / "cards" / "INDEX.md").exists())      # an index sits beside the cards
        self.assertTrue(all("id" in r for r in catalog.records(g)))                      # and is not mistaken for one
        graph = catalog.graph(g)
        self.assertTrue(graph["nodes"] and graph["edges"])
        self.assertTrue(search.find(g, "baseline"))
        self.assertTrue(catalog.topic_hub(g, "las-files")["counts"]["tasks"] >= 1)

    def test_permissions_hold(self):
        from handoff import catalog, tasks as tk
        lab = self.pp.add(self.by["geoff"], "Lia Labeller", "labeller")[0]
        lab = self.pp.get(lab)
        self.assertEqual(tk.list_for(lab), [])                                          # a labeller sees only their own tasks
        self.assertEqual(catalog.meetings(lab), [])
        ratul = self.by["ratul"]
        self.assertFalse([t for t in tk.list_for(ratul) if t["access"] == "exec-only"])
        with self.assertRaises(PermissionError):
            self.pp.add(ratul, "Someone", "member")


class TestPipeline(Base):
    def test_gemini_notes_become_tasks_and_drafts(self):
        from handoff import tasks as tk
        ts = [t for t in tk.load_all() if t["source"].get("link", "").startswith("inbox/[SAMPLE] Bedrock LAS Review")]
        self.assertEqual(len(ts), 3)
        by_title = {t["title"]: t for t in ts}
        self.assertEqual(by_title["Run ground classification baseline"]["owner"], "ratul")        # "Ratul Example" matched the roster
        unresolved = by_title["Ask the client for tile boundaries"]
        self.assertEqual(unresolved["owner"], "unassigned")
        self.assertEqual(unresolved["review"], "needs-review")                                      # Maria is not on the team list
        self.assertTrue(by_title["Run ground classification baseline"]["quote"].startswith("Source quote"))
        self.assertEqual(by_title["Run ground classification baseline"]["project"], "bedrock")
        self.assertEqual(unresolved["topics"], [])                                                  # no keyword match: left empty, not inherited
        self.assertEqual(by_title["Check Ninja disk usage"]["topics"], ["infrastructure"])
        self.assertEqual(by_title["Check Ninja disk usage"]["due_text"], "this week")               # stated words kept, no date invented
        self.assertIsNone(by_title["Check Ninja disk usage"]["due"])

    def test_followup_updates_not_duplicates(self):
        from handoff import tasks as tk
        base = [t for t in tk.load_all() if t["title"] == "Run ground classification baseline"]
        self.assertEqual(len(base), 1)
        self.assertEqual(base[0]["status"], "done")
        self.assertEqual(len(base[0]["history"]), 2)

    def test_rerun_changes_nothing(self):
        from handoff import ingest
        before = sorted(p.name for p in (self.root / "tasks").glob("task-*.md")), sorted(p.name for p in (self.root / "decisions" / "drafts").glob("dr-*.md"))
        ingest.run_once(force=True)
        after = sorted(p.name for p in (self.root / "tasks").glob("task-*.md")), sorted(p.name for p in (self.root / "decisions" / "drafts").glob("dr-*.md"))
        self.assertEqual(before, after)

    def test_changed_note_reuses_its_meeting(self):
        from handoff import ingest, catalog
        n = len(list((self.root / "meetings").glob("mtg-*.md")))
        f = next((self.root / "inbox").glob("*Followup*Gemini.md"))
        f.write_text(f.read_text(encoding="utf-8") + "\n\n(edited)\n", encoding="utf-8")
        ingest.run_once()
        self.assertEqual(n, len(list((self.root / "meetings").glob("mtg-*.md"))))

    def test_decisions_are_drafts_with_reasons_not_recorded(self):
        from handoff import decisions
        ds = decisions.drafts_for(self.by["geoff"])
        titles = {d["title"] for d in ds}
        self.assertIn("Run a baseline before tuning", titles)
        d = next(d for d in ds if d["title"] == "Keep raw LAS on Bali")
        self.assertIn("**Reasons.** not recorded", d["body"])
        self.assertEqual(decisions.list_for(self.by["geoff"]), [])         # a draft is never quoted as a decision


class TestDecisions(Base):
    def test_confirm_replace_and_index(self):
        from handoff import decisions
        geoff, ratul = self.by["geoff"], self.by["ratul"]
        dr = next(d for d in decisions.drafts_for(geoff) if d["title"] == "Keep raw LAS on Bali")
        with self.assertRaises(PermissionError):
            decisions.confirm(ratul, dr["id"])                              # not the decider, not c-suite
        out = decisions.confirm(geoff, dr["id"], {"reasons": ["Bali has the space", "Processed files can be made again"], "revisit_if": "Bali fills up"})
        d1 = out["id"]
        self.assertRegex(d1, r"^D-\d{3}$")
        reg = (self.root / "decisions" / "bedrock.md").read_text(encoding="utf-8")
        self.assertIn(f"### {d1} — Keep raw LAS on Bali", reg)
        self.assertIn("(1) Bali has the space", reg)
        self.assertIn("**Status:** active", reg)
        self.assertIn("meeting mtg-", reg)
        self.assertIn(d1, (self.root / "decisions" / "INDEX.md").read_text(encoding="utf-8"))
        self.assertIn(d1, [d["id"] for d in decisions.active_on(["infrastructure", "las-files"])])
        new = decisions.replace(geoff, d1, {"title": "Keep raw LAS on Bali and archive after a year", "reasons": "Archive is cheaper", "tags": ["infrastructure"]})
        d2 = new["id"]
        self.assertGreater(int(d2[2:]), int(d1[2:]))
        reg = (self.root / "decisions" / "bedrock.md").read_text(encoding="utf-8")
        self.assertIn(f"**Status:** superseded by {d2}", reg)
        self.assertIn("(1) Bali has the space", reg)                        # old text untouched
        self.assertLess(reg.index(f"### {d2}"), reg.index(f"### {d1}"))    # newest first
        self.assertNotIn(d1, [d["id"] for d in decisions.active_on(["infrastructure", "las-files"])])
        with self.assertRaises(ValueError):
            decisions.replace(geoff, d1, {"title": "again", "reasons": "x"})    # already replaced

    def test_confirm_needs_a_topic(self):
        from handoff import decisions
        d = decisions.draft(self.by["geoff"], {"title": "Something with no topic words", "project": "bedrock"})
        with self.assertRaises(ValueError):
            decisions.confirm(self.by["geoff"], d["id"])
        decisions.confirm(self.by["geoff"], d["id"], {"tags": ["policy"]})

    def test_unapproved_tag_rejected(self):
        from handoff import decisions
        with self.assertRaises(ValueError):
            decisions.draft(self.by["geoff"], {"title": "x", "tags": ["not-a-real-tag"]})

    def test_restricted_not_in_shared_index(self):
        from handoff import decisions
        d = decisions.draft(self.by["geoff"], {"title": "Secret salary band choice", "access": "exec-only", "tags": ["people-and-hiring"]})
        decisions.confirm(self.by["geoff"], d["id"])
        self.assertTrue((self.root / "decisions" / "restricted.md").exists())
        self.assertNotIn("salary", (self.root / "decisions" / "INDEX.md").read_text(encoding="utf-8").lower())
        self.assertEqual([x for x in decisions.list_for(self.by["ratul"]) if "salary" in x["title"].lower()], [])


class TestTags(Base):
    def test_tags_come_from_file(self):
        from handoff import tags
        self.assertIn("las-files", tags.approved_topics())
        self.assertEqual(tags.suggest_project("Crescer Bhumi Standup"), "bhumi")
        with self.assertRaises(ValueError):
            tags.check_topics(["LAS"])

    def test_editing_the_file_changes_behaviour(self):
        from handoff import tags
        f = self.root / "knowledge" / "tags.md"
        f.write_text(f.read_text(encoding="utf-8").replace("| `policy` |", "| `rules` | Company rules | policy |\n| `policy` |"), encoding="utf-8")
        self.assertIn("rules", tags.approved_topics())
        tags.check_topics(["rules"])

    def test_member_cannot_approve(self):
        from handoff import tags
        with self.assertRaises(PermissionError):
            tags.approve(self.by["ratul"], "newthing", "A thing", ["thing"])
        tags.approve(self.by["pratyaksh"], "newthing", "A thing", ["thing"])
        self.assertIn("newthing", tags.approved_topics())

    def test_unfiled_waits_with_a_question_once(self):
        from handoff import tags
        tags.add_unfiled("x-1", "Odd thing", "No approved topic matched. Which topic?")
        tags.add_unfiled("x-1", "Odd thing", "No approved topic matched. Which topic?")
        text = (self.root / "knowledge" / "unfiled.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("`x-1`"), 1)
        self.assertIn("Which project?", text)                            # sample plain notes name no known project


class TestPromptFromFile(Base):
    def test_prompt_is_read_from_workflow(self):
        from handoff import llm_extract
        self.assertIn("Details section", llm_extract.prompt())
        f = self.root / "workflows" / "meeting-to-board" / "02-extract" / "CONTEXT.md"
        f.write_text(f.read_text(encoding="utf-8").replace("Details section of meeting notes", "CHANGED SECTION"), encoding="utf-8")
        self.assertIn("CHANGED SECTION", llm_extract.prompt())

    def test_model_answer_needs_quotes(self):
        from handoff import extract, llm_extract
        f = next((APP / "sample-notes").glob("*Review*Gemini.md"))
        n = extract.parse_note(f.read_text(encoding="utf-8"), f.name)
        text = "\n\n".join(f"{d['topic']}: {d['text']}" for d in n["details"])
        obj = {"due": [{"task": "Check Ninja disk usage", "due_text": "this week", "quote": "Report how much disk"}],
               "outside_parties": [{"name": "Acme Corp", "quote": "invented"}, {"name": "Sachin", "quote": "Sachin Example said Ninja's disk is nearly full"}],
               "achieved": [{"text": "made up", "quote": "not in the text"}],
               "reasons": [{"decision": "Keep raw LAS on Bali", "reason": "Bali has the space", "quote": "because Bali has the space"}]}
        out = llm_extract._enrich(n, obj, text)
        self.assertEqual([o["name"] for o in out["outside_parties"]], ["Sachin"])      # invented party dropped
        self.assertEqual(out["achieved"], [])                                           # no quote in the text: dropped
        self.assertEqual(next(d for d in out["decisions"] if d["title"] == "Keep raw LAS on Bali")["reasons"], "Bali has the space")


if __name__ == "__main__":
    unittest.main()
