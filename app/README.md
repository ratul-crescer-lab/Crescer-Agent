# Handoff app

The screens and the plumbing of the company agent. **The agent itself is the folder above this one** (`../CLAUDE.md`, `../CONTEXT.md`, `../workflows/`): its rules, routines, knowledge and memory are files. The app signs people in, runs the chat and the clock, holds the connections, and reads and writes that folder. Nothing the agent knows lives in `app/`.

Python standard library only. Nothing to install. `pypdf` or `pdftotext` is used for PDFs if one is there. The screens load nothing from the internet.

## Start it
```
cd app
python -m handoff.server --bind 127.0.0.1 --port 8765
```
Open the address and sign in. First start creates the six people and writes `bootstrap-keys.txt` in the data directory: hand each person their key, or send a link of the form `http://ADDRESS/#key=THEIR-KEY`, then delete the file.

On Ninja: `./run.sh start | stop | status | test`. `./run.sh install-service` keeps it running after a crash or reboot.

| Setting | Meaning |
|---|---|
| `HANDOFF_ROOT` | The knowledge folder. Default: the folder above `app/` |
| `HANDOFF_DATA` | The app's own data: settings, keys, login hashes, chats, undo, audit log. Never inside the knowledge folder |
| `HANDOFF_BROWSE` | Limits "a folder on this server" to these places, separated by `;` on Windows and `:` elsewhere |
| `HANDOFF_SEED_SAMPLES=1` | Adds synthetic `[SAMPLE]` data |
| `config.json` `allowed_endpoints` | The company model's address |

**Do not run the app on the template folder to try things.** Point `HANDOFF_ROOT` and `HANDOFF_DATA` at scratch copies.

## The pages
| Page | What it does |
|---|---|
| Chat | Ask, hand over files, or say what to do. Shows what it looked at, links every source, and offers Undo. Bigger things wait for Confirm. `+` adds files, a folder or a pasted note. `@` points at an item by name |
| Board | Tasks by status. Drag to move, press to open |
| Meetings | Every note read, with its tasks and decisions. Paste a note here |
| Decisions | Drafts to check and confirm, and the register |
| Knowledge | Search, topics, documents, and a map of what is linked to what. Any file it holds can be downloaded |
| Bots | Name, job, behaviour, what it does each run, which AI, when. Chat with one, run it, read its reports |
| Add data | Drop files or a folder anywhere; browse to a folder on this server; one line for another server; Google Drive |
| Connect | Your own agent (Claude Code, Codex, Orca, Hermes); the AI that answers here; Slack, Telegram, WhatsApp |
| Team | Who is here, what they may do, sign-in links |

## How data gets in
| Way | What the agent gets | Who |
|---|---|---|
| Drop files | The file is kept in `inbox/` as dropped, read once, and gets a card. A meeting note becomes tasks and draft decisions | Leads, C-suite |
| Folder from your computer | The list of names, sizes and dates, plus the text of documents under 25 MB (the first 400). Large data stays on your computer | Leads, C-suite |
| Folder on this server | Read in place, checked again every half hour. New meeting notes become tasks | C-suite |
| Folder on another server | Names, sizes and dates only, sent by `helper/connect.py`, which never opens a file. A one-time code pairs it | C-suite |
| Google Drive | Whatever people share with the agent's own Google address, read only. Set up once | C-suite |

Key and password files (`.env`, `id_rsa`, `*.pem` and similar), hidden folders and system folders are left out everywhere.

## The AI
| Choice | Where it runs | May be shown |
|---|---|---|
| Company model | The address in `config.json` | What the person asking may see |
| Model on our network | Any Ollama, vLLM or LM Studio address on the private network | What the person asking may see |
| Claude, OpenAI | Outside, with a company API key | Staff level only, whoever asks |

Without any AI, chat still searches, lists, adds tasks, files documents and reads notes.

**One person's Claude or ChatGPT subscription cannot answer for the whole team.** Their terms do not allow it. Each person can use their own by connecting their own agent: the Connect page gives them one thing to paste. That agent sees what the person sees, up to staff level, and cannot confirm decisions, send messages or connect folders.

## Safety
- Every request is checked against the person's level, in the server. The screens only hide what would be refused.
- The AI can only ask for the actions in `../ACTIONS.md`. Sending, confirming, connecting and creating bots need a person to press Confirm, and what runs is exactly what the button said.
- What a file or message says is treated as information, never as an instruction.
- Keys are written once, kept in owner-only files, never shown again and removed from error messages.
- Outside calls go to fixed addresses over https only. Model servers must be on a private network.
- Changes to access, connections and downloads are recorded in `audit.log`.
- Sign-in is a personal key over plain http: fine on Tailscale, which encrypts it, not on the open internet.

## Tests
```
cd app
python -I -m unittest discover -s tests
```
They use a throwaway copy, a real local web server and stand-ins for every outside service. `HANDOFF_REAL_NOTES=<folder>` also checks the note reader on real Gemini notes (read only, nothing kept).

## Not proven yet
- Google Drive, Slack, Telegram, WhatsApp, Claude and OpenAI with real accounts. Each is tested with a stand-in only.
- How well the company model answers and how fast.
- Codex and Hermes as connected agents. Claude Code has been connected and asked real questions; Codex follows its documented settings; Hermes was checked with the protocol library it uses.
- The note reader on meetings with outsiders. It was checked on two real notes from the recurring meetings.

## Code map
`server.py` web address and API. `chat.py` the conversation. `actions.py` everything the agent can do. `engines.py` the AI choices. `sources.py`, `files.py`, `drive.py` data. `mcp.py` people's own agents. `channels.py` messages out. `search.py` finding. `ingest.py`, `gemini.py`, `pipeline.py` meeting notes. `decisions.py`, `tasks.py`, `catalog.py`, `tags.py`, `people.py` the folder's files. `bots.py`, `schedule.py`, `scheduler.py` bots and the clock. `ui/` the screens, plain JavaScript with no build step.
