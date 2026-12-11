# Crescer Agent (MVP for review)

A company agent for Crescer that keeps track of meetings, tasks, decisions and files, and answers questions about them. This is a first version, built to get feedback before anything further is decided. It runs on sample data only.

**The agent is a folder.** Its rules, routines, knowledge and memory are plain files. The app is the front end: it signs people in, runs the chat, runs the clock and holds the connections. If the app were deleted, someone could open this folder in Claude Code or Codex and get the same answers.

## What it does

| You want to | You do this |
|---|---|
| Turn a meeting into tasks | Drop the Gemini meeting note into the app. It finds the next steps and owners and puts them on the board. It also drafts decisions for a person to confirm |
| Find something | Ask in chat: "Where is our LAS data?" Answers link to the file, meeting or task they came from |
| Keep decisions | Decisions are drafted from meetings, confirmed by a lead, and kept with date, reasons and tags. A new request that goes against an earlier decision shows that decision first |
| Hand over work | "Write a hand-over for Ratul" collects open tasks, decisions and files for that person |
| Add data | Drop files or a folder, point at a folder on a server, or share a folder in Google Drive. The agent reads, files and remembers. It never changes the original |
| Run routines | Bots do a job on a schedule, such as a Monday digest, and report back |
| Use your own AI | Connect Claude Code, Codex, Orca or Hermes with one paste, and ask about company files from the tool you already use |

## The screens

| Page | What it is for |
|---|---|
| **Chat** (home) | Ask, drop files, or say what to do. Shows what it looked at, links its sources, and offers Undo. Bigger actions wait for you to press Confirm |
| **Board** | Tasks by status. Drag to move, press to open |
| **Meetings** | Every note read, with its tasks and decisions |
| **Decisions** | Drafts to confirm, and the register |
| **Knowledge** | Search, topics, documents, and a map of what links to what |
| **Bots** | Routines: name, job, behaviour, schedule, which AI. Run one, read its reports, chat with it |
| **Add data** | Drop files or a folder, browse a server folder, one line for another server, Google Drive |
| **Connect** | Your own agent, the AI that answers in chat, and message channels (Slack, Telegram, WhatsApp) |
| **Team** | Who is here, what they may see and do, sign-in links |

## Who sees what

Four levels: labeller, member, lead, C-suite. Items are marked all, staff, leads or exec-only. Every request is checked on the server, so hiding a button is never the only protection.

- A member sees staff-level material and their own tasks. A lead also sees lead-level material and can give out tasks. The C-suite sees everything and manages people and connections.
- A labeller sees only their own tasks.
- AI outside the company (Claude or OpenAI through a company key, or a person's own agent) is shown staff-level material at most, whoever asks.
- The AI can only ask for the actions in `ACTIONS.md`. Sending, confirming, connecting and creating bots need a person to press Confirm.
- The agent only reads connected folders and Drive. It never writes, moves or deletes there.
- Keys are written once and never shown again. Changes to access and connections are logged.

The full table of levels (`ACCESS.md`) is left out of this public copy for now.

## Run it yourself

Python only, standard library, nothing to install. Needs Python 3.10 or newer.

```
cd app
HANDOFF_ROOT=/path/to/a/scratch/copy HANDOFF_DATA=/path/to/app-data HANDOFF_SEED_SAMPLES=1 \
  python -m handoff.server --bind 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765`. First start creates six people and writes `bootstrap-keys.txt` in the data folder. Give each person their key, then delete the file. A link of the form `http://ADDRESS/#key=THEIR-KEY` signs them in and removes the key from the address bar.

Do not point `HANDOFF_ROOT` at this repository folder: the app would write its data into it. Use a scratch copy. `HANDOFF_SEED_SAMPLES=1` adds made-up `[SAMPLE]` meetings and tasks so there is something to look at.

| Setting | Meaning |
|---|---|
| `HANDOFF_ROOT` | The knowledge folder (rules, tasks, decisions, cards) |
| `HANDOFF_DATA` | The app's own data: settings, keys, chats. Never inside the knowledge folder |
| `HANDOFF_BROWSE` | Limits which server folders can be browsed |
| `app/config.json` `allowed_endpoints` | The address of the company model, for example `http://10.0.0.5:8090` |

Without any AI connected, chat still searches, lists, adds tasks, files documents and reads notes. For written answers, connect an AI on the **Connect** page.

## Connect your own agent

On the **Connect** page choose Claude Code, Codex, Orca or Hermes and copy the one line it shows. Run it once in a terminal. Then ask your tool, for example "What are my open tasks in Crescer?". The page shows "connected" after the first question.

This uses your own subscription in your own tool. The company app never sees your Claude or OpenAI login. The key it gives you is only for this app, shows what you may see (staff level at most), and can be removed on the same page.

Using your own subscription inside the app's chat is not built yet. See the open questions below.

## Folder map

| Path | What it holds |
|---|---|
| `CLAUDE.md`, `AGENTS.md` | The agent's rules (identical files, for Claude Code and Codex) |
| `CONTEXT.md` | The router: what to do for each kind of event |
| `ACTIONS.md` | Every action the AI may ask for, and which need confirmation |
| `workflows/` | The routines as files: chat, meeting to board, ingest, record a decision |
| `knowledge/` | Tags, locations, one card per file or folder, one page per topic |
| `tasks/`, `meetings/`, `decisions/`, `people/` | The records, one readable file each |
| `inbox/` | Where dropped files land |
| `handoffs/`, `gap-engine/`, `automation/` | Hand-over notes, open questions, bot design |
| `app/` | The program. See `app/README.md` for the code map |

## Tested and not tested

Tested, with sample data: 57 automated checks, and every page clicked through in Chrome. Claude Code connected with the pasted line and answered correctly from the sample data. The two real Gemini notes were read on a private computer and gave all their action items and decisions without any AI.

Not tested yet:
- The company model with real questions, and how good and fast it is.
- Google Drive, Slack, Telegram, WhatsApp, and Claude or OpenAI company keys with real accounts.
- Codex, Orca and Hermes as connected agents, end to end.
- Meetings with people outside the company.
- Version history and backups.

## Open questions for feedback

1. Is a chat as the home page the right start for the C-suite?
2. Should executives have their own action list, apart from the team board?
3. Should people be able to use their own Claude subscription inside the app's chat? It looks possible with a small helper on each person's computer, but Anthropic's terms need confirming first.
4. Which Google account will the agent use for Drive, and who sets it up?
5. Which folders and servers should be connected first?

## Safety and status

This is a test build on sample data. Sign-in is a personal key over plain http, which is fine on a private network such as Tailscale and not on the open internet. Do not put real keys, passwords or private data in this repository.
