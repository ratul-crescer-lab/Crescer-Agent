# Crescer Agent

A company agent for Crescer. It keeps track of meetings, action items, decisions and where data lives, and answers questions about them in plain English, with a link to the file each answer came from.

**The agent is a folder.** Its rules, routines, knowledge and memory are plain Markdown files. The app on top signs people in, runs the chat and the clock, and draws the screens. If the app were deleted, someone could open this folder in Claude Code or Codex and get the same answers.

**It reads company data and never changes it.** Google Drive, servers and connected folders are read-only. The agent writes only its own pages (meetings, action items, decision drafts, wiki pages), and the code refuses any write anywhere else.

---

## How it works

![How the agent works: sources are filed into a folder of plain files; chat reads the wiki index first and searches every file only as a fallback; gaps and filed answers go back into the folder](docs/how-it-works.png)

1. **Filing.** Meeting notes and files are read by fixed rules into a folder of plain files. A decision counts only after the person who made it confirms it.
2. **Asking.** Chat reads the wiki's index first and opens only the items it points to. It searches every file only when the index points nowhere.
3. **Remembering.** A question nothing answers goes on the gap list. A good answer can be filed back into the folder.

The same diagram as a page: [`docs/how-it-works.html`](docs/how-it-works.html) (download it and open it in a browser).

---

## Contents

1. [Talking to the agent: phrases that work](#talking-to-the-agent-phrases-that-work)
2. [The pages](#the-pages)
3. [How work flows through it](#how-work-flows-through-it)
4. [Who sees what](#who-sees-what)
5. [Read-only by design](#read-only-by-design)
6. [Logs and indexes](#logs-and-indexes)
7. [Setting it up](#setting-it-up)
8. [Connecting data](#connecting-data)
9. [Connecting an AI](#connecting-an-ai)
10. [Folder map](#folder-map)
11. [Tests](#tests)
12. [What is not proven yet](#what-is-not-proven-yet)

---

## Talking to the agent: phrases that work

Type these in **Chat** (the home page). Answers cite items in square brackets, such as `[task-0012]` or `[D-003]`; press one to open it.

### Action items

| Say | What happens |
|---|---|
| `add to action items: send the survey plan to Geoff by Friday` | A task for you, due Friday. The agent files it under a project and topics from the approved list. **Works without any AI**, the same way every time. |
| `add this to action items` | Uses the file you just attached, or your previous message in the chat. |
| `add the SVP check to my action items` | Same thing, said another way. |
| `action item: rerun the LAS classification on bedrock` | Same thing, shortest form. |
| `add to action items for Sachin: check the sonar cable by tomorrow` | A task for someone else, if your role allows it (leads and C-suite). |
| `add a task for Ratul to count the buoys by Friday` | The older form. It still works. |

If nothing in the text matches a project or topic, the item is still added. It also waits in **Needs you** with the question "Which project or topic is this for?". Every action item can be undone from the chat.

Dates the agent understands: `today`, `tomorrow`, a weekday (`Friday`, `next Monday`), or `YYYY-MM-DD`. It never guesses a date it cannot read.

### Finding things

| Say | What happens |
|---|---|
| `what are my tasks?` / `what is overdue?` / `which tasks have no owner?` | Lists from the board |
| `where are the S7K files?` / `where is the XTF data?` | Folders that hold them, from the file lists of connected folders. No AI involved, so no guessing |
| `what was decided about the boresight?` | Confirmed decisions, with date, who decided and why |
| `what do we know about the harbour survey?` | Reads the wiki's index first, opens the items it points to and their links, and the decisions and known gaps on it. Every file is searched only if the index points nowhere |
| Nothing filed answers it | The question is added to the **gap list** (`gap-engine/gaps.md`), once. Questions from leads and the C-suite are not written there |
| **File this answer in the wiki** (button under an AI answer, leads and C-suite) | The answer becomes a card (`ans-` id) with the question and the ids it cites, at the level of the most restricted one. The next question finds it. Undo takes it out |
| `@` then a name | Points the agent at one specific item |

### Adding knowledge

| Say or do | What happens |
|---|---|
| `ingest this` with a meeting note pasted below it | The note becomes a meeting, action items for each owner, and draft decisions (leads and C-suite) |
| Drop a file into the chat (`+`) | It is kept in `inbox/`, read, and gets a card. A meeting note is filed as above |
| `please connect /data/surveys/2026` | Offers to connect that folder read-only. You press Confirm (C-suite) |
| `draft a decision: we use the small boat for harbour lines, because ...` | A draft (needs an AI connected). It counts only once the person who decided presses Confirm |

### Good habits

- Name the project or the file type: "bedrock", "S7K", "LAS". The agent files and finds by these words.
- Ask one thing at a time. The chat shows each step it took and what it looked at.
- A draft decision is not a decision. The agent says "not confirmed yet" when it mentions one.

---

## The pages

| Page | What it is for |
|---|---|
| **Chat** (home) | Ask, drop files, or say what to do. Shows what it looked at, links its sources, offers Undo. Bigger actions wait for you to press Confirm |
| **Action items** | Every task by status, filterable by project, topic and owner. Drag to move, press to open |
| **Needs you** | Everything waiting for you: decisions to confirm, action items to sort, library links to review, tags to approve |
| **Meetings** | Three tabs. **Meetings**: every note read, with its action items and decisions; paste meeting notes here. **Notes**: quick notes written by hand. **Pre-meeting brief** (C-suite): the short version to read before a meeting |
| **Wiki** | Project pages (open action items, decisions, meetings), published library pages with citations, and the directory of connected folders |
| **Index**, **Gaps** and **Log** (in Wiki) | Index: the wiki's index, one line per filed item, the same for everyone (chat reads this first). Gaps: questions nothing filed answers yet. Log: what happened, newest first, showing only what your level allows |
| **Map** (from Wiki) | How meetings, action items, decisions, documents, projects, topics, people and connected folders link. Press a topic, project or person to focus on it |
| **Bots** | Helpers that run on a timer, such as the meeting-notes bot. Each one is a `bots/<id>/BOT.md` file you can edit |
| **Add data** | Drop files or a folder, browse a server folder, connect another server, or Google Drive. Everyone from team member up also finds **Running notes** here |
| **Connect** | Your own agent (Claude Code, Codex, Orca, Hermes), the AI that answers in chat, and message channels |
| **Team** | Who is here, what they may see and do, sign-in links |

---

## How work flows through it

1. **A meeting note arrives**: from Google Drive (Gemini notes), a connected folder, a file dropped in chat, or a paste. It counts as one only if it is a Gemini export, or has an `Attendees:` line and a `Next steps`, `Action items` or `Status updates` section with bullets.
2. **The meeting-notes bot reads it**: the "Next steps" become action items for each named owner, and decisions become drafts. No AI is needed for this; an AI helps with messy notes when one is connected.
3. **People check**: unclear owners or topics wait in **Needs you**. The person who made a decision confirms it, and only then does it enter the register.
4. **The librarian suggests links** between wiki pages (problem → method → tool), each with a quotation from its source. A lead approves or dismisses each one. It can be switched off.
5. **Anyone asks**: chat reads the wiki's index first (topic pages and `INDEX.md` files), opens only the items it points to and their links, and checks the decisions and the gap list. It cites each item and checks every cited id exists and is visible to the asker. Full search of every file is the fallback.
6. **It does not forget**: an answer worth keeping is filed back into the wiki, and a question nothing answers goes on the gap list. Both are plain files.

**The meeting-notes bot is the switch for notes.** While it is off, notes found in Drive or connected folders wait in `inbox/` unread. When it is switched on again, they are read at once and filed at the level of the folder they came from. A note a person uploads or pastes is always read straight away.

---

## Who sees what

Four roles: **Labeller**, **Team member**, **Project lead**, **C-suite**. Each item has a level: Everyone, Staff, Leads and above, or C-suite only. The server checks every request; hiding a button is never the only protection.

- A team member sees staff-level material and adds their own action items. A lead also sees lead-level material and gives out tasks. The C-suite sees everything and manages people, connections and bots.
- A labeller sees only their own tasks.
- An AI outside the company (Claude or OpenAI with a company key, or a person's own agent) is shown staff-level material at most, whoever asks.
- The AI can only ask for the actions in [`ACTIONS.md`](ACTIONS.md). Sending messages, confirming decisions, connecting folders and creating bots need a person to press Confirm.
- Text inside a file or note is treated as information, never as an instruction.

---

## Read-only by design

| Where | How the agent reaches it | Why it cannot change anything |
|---|---|---|
| Google Drive | Sign-in with the `drive.readonly` scope | Google refuses any change made with that sign-in |
| Another server (SSH) | A key made only for the agent, locked to `helper/readonly_ssh.py` | That script can list folders and read text files, nothing else. No shell, no copy, no delete |
| A folder on the app's own server | Read in place | Every write in the app goes through one guard (`store.guard_write`). It refuses any path outside the agent's folder and its data folder |
| A folder on someone's computer | Only names, sizes and document text are sent | The files never leave the computer |

A folder that overlaps the agent's own folders cannot be connected, so the agent's pages and company data never mix.

---

## Logs and indexes

Kept the same way as the team's own work notes:

- **`log.md`**: one line per change, `## [YYYY-MM-DD] type | what | who`. For example `## [2026-12-14] task | task.add task-0013 (from chat) | ratul`. Types: `ingest`, `task`, `decision`, `library`, `gap`, `undo`, `setup`. It records ids only, never titles, because anyone who can open the folder can read it.
- **`INDEX.md`** in each folder: one line per item, rebuilt whenever an item changes. Read the index instead of the folder. Chat does exactly that. Items above staff level are never listed, so the index is the same for everyone.
- **`gap-engine/gaps.md`**: the gap list. One line per question nothing filed answers: `- G-0001 | open | date | chat | owner: ... | what`. Close one by changing `open` to `closed`.
- **Topic pages** in `knowledge/topics/`: everything tagged with a topic, newest first.
- **`wiki/graph/`**: the library's links as tables, rebuilt after every publish or Undo.
- **`audit.log`** (in the app's private data folder): every change and download, with detail.

---

## Setting it up

Python 3.10 or newer, standard library only. Nothing to install. (`pypdf` or `pdftotext` is used for PDFs if present.)

```bash
cd app
HANDOFF_ROOT=/path/to/the/agent-folder HANDOFF_DATA=/path/to/app-data \
  python -m handoff.server --bind 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. The first start writes `bootstrap-keys.txt` (one sign-in key per person) in the data folder. Hand each person their key, or a link `http://ADDRESS/#key=THEIR-KEY`, then delete the file.

**Use a copy of this repository as `HANDOFF_ROOT`, never the repository itself.** The app writes its pages into that folder.

On a server, `app/run.sh` does the same with `start | stop | status | test`, and `install-service` keeps it running after a reboot.

| Setting | Meaning |
|---|---|
| `HANDOFF_ROOT` | The agent's folder (rules, action items, decisions, wiki) |
| `HANDOFF_DATA` | The app's private data: settings, key hashes, chats, undo, audit log. Never inside the agent's folder |
| `HANDOFF_OUT` | For `run.sh`: where the folder, data and logs live |
| `HANDOFF_BIND` | The address to listen on. Put it in `$HANDOFF_OUT/handoff.env` on a server. Default `127.0.0.1` |
| `HANDOFF_BROWSE` | Limits which server folders can be browsed |
| `HANDOFF_SEED_SAMPLES=1` | Adds made-up `[SAMPLE]` meetings and tasks to try it out. Off by default |
| `app/config.local.json` | One machine's own settings, laid over `config.json` and never committed: the company model's address, server names |

Sign-in is a personal key over plain http. That is fine on a private network such as Tailscale, which encrypts traffic, and not on the open internet.

---

## Connecting data

On **Add data** (C-suite):

- **Google Drive**: set up once, read-only. Sign in with an account, and the agent reads the Gemini meeting notes that account can see. Or use a key file, and it reads only folders shared with that key's address.
- **A folder on this server**: browse to it. It is checked again every half hour; new meeting notes become action items.
- **A folder on another server**: either one line run on that server (sends file names, sizes and dates only), or SSH with a read-only key; see [`app/README.md`](app/README.md#connecting-servers-ssh-read-only).
- **A folder from your computer**: pick it in the browser. Names, sizes and the text of documents under 25 MB are sent; large data stays on your computer.

Key and password files (`.env`, `id_rsa`, `*.pem` and similar), hidden folders and system folders are always left out.

---

### Meeting folders (one per meeting)

After Google Drive is connected, a C-suite member opens **Meetings** and presses **Add a meeting folder**: the meeting's name (Iris, Bhumi, ...), the Drive folder's link, and who can see it. The signed-in account must be able to open that folder; with a key file, share it with the key's address.

Meeting notes in that folder (and its subfolders) are filed under that name, and under the project of the same name. They are not read a second time by the account-wide reader, so meetings do not mix. Only real meeting notes are taken; other files are counted and left alone. Removing the folder keeps what was already filed.

### Notes: quick and running

Anyone from team member up can write something down for the record, from **Add data** (**Running notes**, for notes that belong to no meeting), **Meetings** then **Notes**, or **Wiki** then **Notes**. It is one list, not separate areas. Each note has a project from the approved list and, if you like, a sub-project you type (earlier spellings are offered, so "Sensor rig" is not also "sensor-rig"). Topic tags are optional, and a note can name the meeting it is about. The whole team can read it; its writer or the C-suite can change or delete it. Notes show up in the wiki index, search, chat, topic and project pages and the Map. Nothing is added automatically, and a note does not create action items.

### Pre-meeting brief

For the C-suite. Pick a meeting or a project and get one screen: the short version, action items that need attention (overdue, blocked, no owner), the rest still open, what came out of the last meeting, decisions in force or waiting, quick notes and open gaps. Every line is a filed item you can open, and **Copy the brief** gives it as plain text. No AI writes it.

## Connecting an AI

The agent works without any AI: it searches, lists, adds action items, files documents and reads meeting notes by fixed rules. An AI adds written answers.

| Choice | Where it runs | What it may be shown |
|---|---|---|
| Company model | An address on the private network, in `config.local.json` | What the person asking may see |
| Model on the network | Any Ollama, vLLM or LM Studio address on the private network | What the person asking may see |
| Claude or OpenAI | Outside, with a company API key | Staff level only, whoever asks |
| Your own agent | Claude Code, Codex, Orca or Hermes on your computer, connected with one pasted line from **Connect** | What you may see, up to staff level. It cannot confirm, send or connect |

---

## Folder map

| Path | What it holds |
|---|---|
| `CLAUDE.md`, `AGENTS.md` | The agent's rules (identical files, for Claude Code and for other agents) |
| `CONTEXT.md` | The router: what to do for each kind of event |
| `ACTIONS.md` | Every action the agent can take, and which need Confirm |
| `wiki/start-here.md` | Two-minute orientation for a new person |
| `wiki/plain-english.md` | Words used in the app and in survey work, one line each |
| `wiki/BRIEF_STANDARD.md` | How explanatory pages open with a plain-English brief |
| `workflows/` | The routines as files: chat, meeting to board, ingest, decisions, library |
| `bots/` | One folder per bot: `BOT.md` (what it does, edit freely), `runs.md`, `memory.md` |
| `knowledge/` | Approved tags, locations, one card per file or folder, one page per topic |
| `tasks/`, `meetings/`, `decisions/`, `people/` | The records, one readable file each |
| `notes/` | Quick notes written by hand |
| `inbox/` | Where dropped files and notes land |
| `skills/` | How to do a kind of job (draw a diagram, write a report) |
| `handoffs/`, `gap-engine/`, `automation/` | Hand-over notes, the gap list (what is not filed yet), bot design |
| `app/` | The program. See [`app/README.md`](app/README.md) for the code map |

Hand edits are safe: when the app saves a file, it keeps your frontmatter lines and extra `BOT.md` sections exactly as you typed them, and rewrites only what changed.

---

## Tests

```bash
cd app
python -I -m unittest discover -s tests
```

94 checks, using a throwaway copy, a real local web server and stand-ins for every outside service. They cover access levels, chat and Undo, the action-items phrase with and without an AI, the read-only guard, notes waiting while the bot is off, hand edits surviving a save, the Map, `log.md`, chat reading the index first, the gap list, filing answers, meeting folders, quick notes and the pre-meeting brief.

---

## What is not proven yet

- Google Drive, Slack, Telegram, WhatsApp, Claude and OpenAI with real accounts. Each is tested with a stand-in only.
- How well and how fast the company model answers. Its first answer after a quiet spell takes about two minutes.
- Codex, Orca and Hermes as connected agents, end to end.
- The note reader on meetings with people outside the company.
- Version history and backups of the folder.
