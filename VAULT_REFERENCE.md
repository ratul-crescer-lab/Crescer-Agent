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
├── decisions/              registers per project, restricted.md, drafts/, INDEX.md
├── bots/                   one folder per bot, with its output/
├── gap-engine/gaps.md      what is broken or unknown
├── wiki/                   orientation pages and standards
├── app/                    the app: login, clock, connections, screens (no knowledge lives there)
└── .claude/skills/         wrappers that point at the workflows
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
