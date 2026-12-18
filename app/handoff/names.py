"""Names that speech-to-text got wrong. The record is knowledge/names.md; the app never shows or searches it.
Rules find look-alike words, the company model judges them, and confirmed pairs are applied to filed text (never to the original note)."""
import difflib
import json
import re
from collections import Counter

from . import catalog, context, core, engines, net, people as pp, rules, tags
from .store import dump_md, load_json, load_md, save_json

FILE = "knowledge/names.md"
WORKFLOW = "workflows/tagging/CONTEXT.md"
BATCH = 8
TEAM = {"id": "_names", "tier": "c-suite"}


def confirmed() -> dict:
    return {r["heard"].lower(): r["correct"] for r in rules.table(FILE, "Confirmed") if r.get("heard") and r.get("correct")}


def known() -> dict:
    """{correct spelling: what it is}: the names file, the team's first names and the projects."""
    out = {r["name"]: r.get("what it is", "") for r in rules.table(FILE, "Correct spellings") if r.get("name")}
    for p in pp.load():
        out.setdefault(p["name"].split()[0], "a person on the team")
    for slug in tags.approved_projects():
        if not any(k.lower() == slug for k in out):
            out[slug.title()] = "a project"
    return out


def fix(text, table=None):
    """(text with confirmed mishearings corrected, [(heard, correct)] that were applied)."""
    table, used = confirmed() if table is None else table, []
    if not table or not text:
        return text, used
    pattern = r"(?<![\w/.@-])(" + "|".join(map(re.escape, sorted(table, key=len, reverse=True))) + r")(?![\w/@-])"

    def swap(m):
        used.append((m.group(1), table[m.group(1).lower()]))
        return table[m.group(1).lower()]
    return re.sub(pattern, swap, text, flags=re.I), used


def record(item, used):
    """Add to the Changes made table, once per item and pair."""
    if not used:
        return
    with core.LOCK:
        rows = rules.table(FILE, "Changes made")
        have = {(r["item"], r["heard"]) for r in rows}
        new = [{"date": core.now_iso()[:10], "item": item, "heard": h, "correct": c} for h, c in dict.fromkeys(used) if (item, h) not in have]
        if new:
            rules.write_table(FILE, "Changes made", rows + new)


def apply() -> int:
    """Bring filed text into line with the names file. What it replaced is kept in the app's data, so removing a pair puts it back."""
    table, path = confirmed(), core.data_dir() / "names-applied.json"
    v, changed = core.vault(), 0
    files = [(f, ("body",)) for f in sorted((v / "meetings").glob("mtg-*.md"))]
    files += [(f, ("title", "description")) for f in sorted((v / "tasks").glob("task-*.md"))]
    with core.LOCK:
        kept = load_json(path, {})
        for f, keys in files:
            front, body = load_md(f)
            iid = front.get("id")
            if not iid:
                continue
            now = {k: body if k == "body" else front.get(k) for k in keys}
            was = dict(now)
            before, used = kept.get(iid, {}), []
            for key, (old, after, pairs) in list(before.items()):        # put back what rests on a pair no longer confirmed
                if all(table.get(h.lower()) == c for h, c in pairs):
                    continue
                if now.get(key) == after:                                # GUARD: a later hand edit is left alone
                    now[key] = old
                before.pop(key)
            for key in keys:
                text, got = fix(now[key], table)
                if not got:
                    continue
                first, _, pairs = before.get(key, [now[key], "", []])
                before[key] = [first, text, sorted({tuple(x) for x in pairs} | set(got))]
                now[key] = text
                used += got
            if before:
                kept[iid] = before
            else:
                kept.pop(iid, None)
            if now != was:
                front = front | {k: val for k, val in now.items() if k != "body" and k in front}
                dump_md(f, front, now.get("body", body))
                changed += 1
                record(iid, used)
        save_json(path, kept)
    return changed


def candidates() -> dict:
    """{word: [up to three sentences]} for words that look like a known name and have not been judged."""
    return {w: v[0] for w, v in scan().items()}


def scan() -> dict:
    """{word: ([up to three sentences], times seen, how closely it is spelled like a known name 0-1)}."""
    names = known()
    exact = {k.lower() for k in names}
    close = [k.lower() for k in names if len(k) >= 4]
    judged = set(confirmed()) | {r["heard"].lower() for h in ("Unsure", "Not a mistake") for r in rules.table(FILE, h)}
    texts = []
    for m in catalog.meetings(TEAM):
        texts.append(m.get("summary", ""))
        texts += [d["topic"] + ". " + d["text"] for d in context.discussed(TEAM, m["id"], corrected=False)]
    texts += [f"{f.get('title', '')}. {f.get('description', '')}" for f in (load_md(p)[0] for p in (core.vault() / "tasks").glob("task-*.md"))]
    common = {w for t in texts for w in re.findall(r"\b[a-z]{3,}\b", t)}          # ordinary words also appear in lower case
    out, looks = {}, {}                                    # looks: word -> best spelling match
    for text in texts:
        for sentence in re.split(r"(?<=[.!?])\s+", text):
            for w in set(re.findall(r"\b[A-Z][A-Za-z]{2,}\b", sentence)):
                low = w.lower()
                if low in exact or low.rstrip("s") in exact or low in judged or low in common:
                    continue
                if low not in looks:
                    looks[low] = max([difflib.SequenceMatcher(None, low, k).ratio() for k in close] or [0])
                if looks[low] >= 0.72:
                    out.setdefault(low, (w, Counter()))[1][sentence.strip()[:300]] += 1
    return {w: ([s for s, _ in c.most_common(3)], sum(c.values()), looks[w.lower()]) for w, c in out.values()}


def answers(raw) -> list:
    """The verdicts in a model reply. Each is read on its own, so one broken entry does not lose the rest."""
    out = []
    for chunk in re.findall(r"\{[^{}]*\}", raw or ""):
        try:
            out.append(json.loads(chunk))
        except ValueError:
            pass
    return out


def judge(limit=60) -> dict:
    """Ask the company model about new look-alike words. Returns counts. Nothing is sent to an outside service."""
    none = {"checked": 0, "fixed": 0, "unsure": 0}
    seen = scan()
    words = [(w, v[0]) for w, v in list(seen.items())[:limit]]
    need = rules.number(WORKFLOW, "confirm_after_times_seen", 3)
    close = rules.number(WORKFLOW, "confirm_if_spelling_matches_percent", 85) / 100
    if not words:
        return none
    from . import librarian
    engine = librarian.engine_for()                        # ENGINES there are the company and private-network models only
    if not engine:
        return none | {"problem": "no company model is available"}
    names = known()
    prompt = (core.root() / WORKFLOW).read_text(encoding="utf-8").split("```text", 1)[1].split("```", 1)[0].strip()
    got, problem, checked = {"Confirmed": [], "Unsure": [], "Not a mistake": []}, "", 0
    for i in range(0, len(words), BATCH):
        batch = dict(words[i:i + BATCH])
        payload = {"names": [{"name": k, "what": v} for k, v in names.items()], "words": [{"heard": w, "sentences": s} for w, s in batch.items()]}
        try:
            raw = engines.complete(engine, prompt, [{"role": "user", "content": json.dumps(payload, ensure_ascii=False)}], max_tokens=2000, timeout=240)
            data = answers(raw)
        except (ValueError, net.NetError) as e:
            problem = "the model did not answer usably (" + str(e)[:80] + ")"
            continue
        if not data:
            problem = "the model did not answer usably"
        for x in data:
            heard, correct, verdict = (str(x.get(k, "")) for k in ("heard", "correct", "verdict"))
            if heard not in batch:                             # GUARD: only words we asked about, once each
                continue
            batch.pop(heard)
            checked += 1
            sure = seen[heard][1] >= need or seen[heard][2] >= close       # GUARD: one sighting of a loose match is never enough
            if verdict == "yes" and correct in names and sure:
                got["Confirmed"].append({"heard": heard, "correct": correct, "decided by": "the model"})
            elif verdict in ("yes", "unsure") and correct in names:
                got["Unsure"].append({"heard": heard, "maybe": correct, "seen": core.now_iso()[:10]})
            else:
                got["Not a mistake"].append({"heard": heard, "not": correct})
    with core.LOCK:
        for heading, rows in got.items():
            if rows:
                rules.write_table(FILE, heading, rules.table(FILE, heading) + rows)
    return {"checked": checked, "fixed": len(got["Confirmed"]), "unsure": len(got["Unsure"])} | ({"problem": problem} if problem else {})
