# Vault Reference

## Layout
```
Handoff-Agent/
├── CLAUDE.md / AGENTS.md   rules (identical)          always read
├── CONTEXT.md              the router                  always read
├── ACTIONS.md              the fixed list of actions
├── ACCESS.md               roles and levels
├── CONTRIBUTING.md         who may change what
├── VAULT_REFERENCE.md      this file
├── PLAN.md                 the project plan
├── log.md                  what happened
├── inbox/                  drop files here
├── workflows/              what to do, step by step (chat, meeting-to-board, ingest, record-decision)
├── knowledge/              cards/ topics/ tags.md locations.md unfiled.md proposals.md
├── meetings/  tasks/  people/  handoffs/     one file per item, each with a generated INDEX.md
├── notes/                  quick notes written by hand, read by the whole team, with INDEX.md
├── decisions/              registers per project, restricted.md, drafts/, INDEX.md
├── bots/                   one folder per bot: BOT.md, memory.md, runs.md, output/
├── gap-engine/gaps.md      the gap list: questions nothing filed answers (chat adds them; close by hand)
├── skills/                 one folder per skill: SKILL.md, listed in skills/README.md
├── wiki/                   orientation, library shelves, locations/ and graph/ (generated)
├── app/                    the app: login, clock, connections, screens (no knowledge lives there)
└── .claude/skills/         wrappers that point at the workflows and skills/
```
Outside the folder, in the app's data directory: settings, secrets, login key hashes, people's chats, undo copies, the file lists and text of connected folders, audit log, run state, outbox.

## Common fields
Every card, task, meeting and decision carries: `id`, `title`, `project` (one, from `knowledge/tags.md`), `topics` (one to three, from `knowledge/tags.md`), `access` (all | staff | leads | exec-only), a date, and a source (the original file, meeting or chat). People are ids from `people/`.

## Schemas

### Card  (`knowledge/cards/<id>.md`)
```yaml
id: exp-0042              # type prefix + number, never reused
title:
type: experiment | dataset | doc | report | code | other
location: {kind: gdrive | server | computer | vault | other, host: bali | ninja | null, path: <path or URL>}
owner: <person id>
date: YYYY-MM-DD
project: bhumi
topics: [las-files]
related: [mtg-0118]
summary: two plain-English lines
access: all | staff | leads | exec-only
confidence: high | medium | low
last_verified: YYYY-MM-DD
review: pending | reviewed
source_id: src-3            # only on a connected folder's card: one card per folder, not per file
```
Body (optional): key results, caveats, who to ask.

### Task  (`tasks/task-NNNN.md`)
```yaml
id: task-0213
title: short name            # from Gemini: the text before the colon
description: longer text
status: unassigned | open | in-progress | blocked | done | dropped
status_confidence: stated | inferred
owner: <person id> | unassigned
stakeholders: [<person id>]
outside_parties: [names from outside the company, if stated]
due: YYYY-MM-DD | null
due_text: "this week"        # the words used, when no date was given
project: bhumi
topics: [water-classification]
related_decisions: [D-041]   # active decisions sharing a topic. Not a judgement that the task conflicts.
source: {meeting: mtg-0118, quote: "...", link: inbox/<file>}
history: [{date, from, to, meeting, quote, note}]
review: pending | needs-review | reviewed
review_reason: why it needs review
access: all | staff | leads | exec-only
```

### Meeting  (`meetings/mtg-NNNN.md`)
```yaml
id, title, date, attendees: [<person id> or name as written], notes_link: inbox/<file>, transcript_link,
project, topics, tasks_extracted: [task ids], decisions_drafted: [dr ids], ingested, access, access_reason
```
Body: summary, then Achieved, Still open, Outside parties named (when the model is on). Never the transcript.

### Note  (`notes/note-NNNN.md`)
```yaml
id, title, project, subproject: <free text, optional>, topics: [up to three approved tags, may be empty], meeting: <mtg id or empty>, series: <meeting name or empty>,
date, author: <person id>, access: staff
```
Body: the note as written. Quick notes name a meeting; running notes do not (added from **Add data** or the wiki's **Notes**). Added in the app by a member or above; changed or deleted by its author or the C-suite. Always staff level, so it cannot point at a meeting above that level.

The pre-meeting brief (C-suite) is not stored: it is put together from the filed items each time it is opened, with no AI.

### Person  (`people/<id>.md`)
`id, name, tier (c-suite | lead | member | labeller), title, email, projects, active, aliases, added_by, added`. Login key hashes are not stored here.

### Decision  (`decisions/<register>.md`, drafts in `decisions/drafts/dr-NNNN.md`)
Work Engine format, with tags, task, who decided and source added. Rules: `workflows/record-decision/CONTEXT.md`.
```
### D-041 — <the decision, one imperative line>
**Date:** YYYY-MM-DD · **Status:** active | superseded by D-NNN
**Task:** task-0213 · **Decided by:** <name> · **Source:** meeting mtg-0118
**Project:** bhumi · **Tags:** labeling, las-files · **Who can see it:** staff
**Replaces:** D-0NN             (only when it replaces one)

**Context.** ...   **Decision.** ...   **Reasons.** ...   **Rejected alternatives.** ...   **Evidence.** ...   **Revisit if.** ...
```
Any field nobody stated reads `not recorded`. Never invented.

### Handoff  (`handoffs/<date>-<from>-to-<to>.md`)
Done / In flight / Blocked / Who to ask / Where things live (card ids).

### Topic page  (`knowledge/topics/<slug>.md`)
Generated. Every card, meeting, task and active decision tagged with the topic, newest first.

### Index  (`<folder>/INDEX.md`)
Generated. One line per item at staff level or below. Past 200 lines the oldest move to `INDEX-archive.md`.

### Location  (`wiki/locations/<source id>.md`)
Generated from a connected folder's file list whenever it is checked; never edited by hand. Header: `id` (the source id), `title`, `where` (machine and path), `kind`, `server`, `path`, `access`, `project`, `card`, `files`, `types`, `checked`.
Body: each kind of file and its main folders, then every folder (up to 300) with its file count, kinds and newest date. `INDEX.md` lists folders at staff level or below.
"Where are the S7K files?" is answered from these lists alone, with no AI.

### Library page (`wiki/problems/`, `wiki/methods/`, `wiki/tools/`, `wiki/clients/`, `wiki/projects/`)

One Markdown file per entity. The filename is its lowercase, hyphenated slug. Project slugs come from the approved projects in `knowledge/tags.md`. Give each page a title, explicit `access` level and a plain-English brief. Use a single-line JSON array for structured frontmatter, as elsewhere in the folder. This example uses illustrative IDs and evidence.

```md
---
id: "problem:striped-grid"
title: "Striped grid"
access: "staff"
library_links: [{"kind":"solved by","to":"method:running-median","source":"mtg-0002","quote":"The running median removed the stripe.","date":"2026-12-08"}]
---

# Striped grid
```

The page supplies the starting ID by default. To record an incoming relationship, put the explicit `from` and `to` on the destination page. The declaring page must be an endpoint. Tasks, meetings and document cards can also declare relationships using `library_links`. Confirmed decisions stay in their registers and can be linked from the destination page.

| Relationship | From | To |
|---|---|---|
| `solved by`, `tried` | Problem | Method |
| `uses` | Method, task | Tool |
| `for` | Problem, task | Client, project |
| `worked on by` | Any library graph entity | Person |
| `kept in` | Problem, method, tool, document card | Directory location |
| `decided in` | Confirmed decision | Problem, method |

Use the existing IDs for tasks, meetings, decisions and cards, `person:<id>` for people, and `src-N` for directory locations. Each link cites a meeting or document card under `source` and includes the sentence under `quote`. Use the evidence date in YYYY-MM-DD format. Omitting `date` uses the source's date, when known. Verify each quotation against the original before filing it. Give an authored page a level that covers the material written in it, including its link metadata. The app also checks access to both endpoints and the evidence before returning a relationship.

### Library graph (`wiki/graph/`)

From `app/`, run `python -B -m handoff.library` after editing pages, including changes to evidence or access. It builds `nodes.csv`, `edges.csv` and `INDEX.md` and reports malformed or unresolved links to the maintainer. The exports contain staff material and below. The `source`, `quote` and `date` columns answer where each link came from. Start with the index, then open the cited page or existing card using its ID in `nodes.csv`. Cards keep their existing home under `knowledge/cards/`. The app reads the same Markdown directly and applies the signed-in person's access.

### Library proposal (`wiki/proposals/lib-<revision>.md`)

A librarian draft for one source revision. The header stores the source ID, title, date and access level, and the proposed links with their exact excerpts and any new page titles. Needs you displays pending drafts to leads and executives who can still see the source and its existing endpoints. Approval adds pages or links to the library, with Undo. Dismissal records the review without publishing. Rerun the graph export after publishing if people use the file-only index.

A reviewer can select a rejection reason in Needs you. The reason becomes fixed prompt guidance for future runs that can still see that source. Undoing dismissal removes its contribution. Recent automatic guard failures also contribute fixed guidance. The app records these failure categories in its runtime data.

### Skill  (`skills/<id>/SKILL.md`)
Header: `id`, `name`, `does`, `use_when`, `needs`, `state` (listed | ready | retired), `source`, `added`. Body: the procedure. See `skills/README.md`.

### Bot  (`bots/<id>/BOT.md`)
```yaml
id: meeting-notes
name: Meeting notes
kind: builtin:ingest | builtin:digest | llm
enabled: true
workflow: workflows/meeting-to-board/CONTEXT.md   # the steps it follows; change them there
may: ["note.add", "task.add", "task.update", "decision.draft"]   # what it may write. Only actions without "Confirm first". Empty: reports only
backend: ""            # which AI, for llm bots. Empty: the company default
model: ""
max_access: exec-only  # the highest level it may read
schedules: [{"id": "...", "name": "Check for new meeting notes", "spec": "every 10m", "task": "", "enabled": true}]
created_by, created
```
Body: `## Job`, `## How it behaves`, `## Each run` (one bullet per thing it does), then `## Workflow` and `## What it may write` (written for people; the fields above are what counts).
Beside it: `memory.md` (what it should always know), `runs.md` (one line per run that found something; quiet runs are not listed), `output/` (the full record of each run).
When each schedule runs next, and how often it has failed, is kept in the app's data folder, not here.
