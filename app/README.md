# Handoff app

The screens and the plumbing of the company agent. **The agent itself is the folder above this one** (`../CLAUDE.md`, `../CONTEXT.md`, `../workflows/`): its rules, routines, knowledge and memory are files. The app signs people in, runs the chat and the clock, holds the connections, and reads and writes that folder. Nothing the agent knows lives in `app/`.

Python standard library only. Nothing to install. `pypdf` or `pdftotext` is used for PDFs if one is there. The screens load nothing from the internet.

## Start it
```
cd app
python -m handoff.server --bind 127.0.0.1 --port 8765
```
Open the address and sign in. First start creates the six people and writes `bootstrap-keys.txt` in the data directory: hand each person their key, or send a link of the form `http://ADDRESS/#key=THEIR-KEY`, then delete the file.

On a server: `./run.sh start | stop | status | test`. `./run.sh install-service` keeps it running after a crash or reboot. The address it listens on goes in `$HANDOFF_OUT/handoff.env` (one line: `HANDOFF_BIND=<private-ip>`), so no machine's address is in the code. Without it, it listens on `127.0.0.1` only.

| Setting | Meaning |
|---|---|
| `HANDOFF_ROOT` | The knowledge folder. Default: the folder above `app/` |
| `HANDOFF_DATA` | The app's own data: settings, keys, login hashes, chats, undo, audit log. Never inside the knowledge folder |
| `HANDOFF_BROWSE` | Limits "a folder on this server" to these places, separated by `;` on Windows and `:` elsewhere |
| `HANDOFF_SEED_SAMPLES=1` | Adds synthetic `[SAMPLE]` data. Off unless you ask for it, also in `run.sh` |
| `config.local.json` | This machine's own settings, laid over `config.json` and never committed. Put the company model's address here: `{"allowed_endpoints": ["http://<private-ip>:8090"]}` |

**Do not run the app on the template folder to try things.** Point `HANDOFF_ROOT` and `HANDOFF_DATA` at scratch copies.

## The pages
| Page | What it does |
|---|---|
| Chat | Ask, hand over files, or say what to do. Shows what it looked at, links every source, and offers Undo. Bigger things wait for Confirm. `+` adds files, a folder or a pasted note. `@` points at an item by name |
| Action items | Tasks by status, including action items filed from meeting notes. Drag to move, press to open |
| Meetings | Every note read, with its tasks and decisions. Paste a note here |
| Decisions | Drafts to check and confirm, and the register |
| Wiki | Projects, published library pages, links, backlinks, citations, and the file directory. Project pages list open action items, confirmed decisions, and meetings. **Map** opens the map |
| Index, Gaps, Log | In the Wiki side list. Index: the wiki's index (the `INDEX.md` files), the same for everyone; chat reads it first. Gaps: `gap-engine/gaps.md`. Log: built per person, hiding any line naming something above their level; lines naming no item are C-suite only |
| Map | Meetings, tasks, decisions, documents, projects, topics, people and connected folders, and how they link. Press a topic, project or person to focus on it; press anything else to open it |
| Search records | Open from Wiki. Search records and topics, and download files the app holds |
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
| Folder on a named server over SSH (for example Wall-e) | Read where it is, like a folder on this server: names, sizes, dates, and the text of plain-text files (`.txt .md .csv .json`). The key can only list and read | C-suite |
| Google Drive | Set up once, read only. **Sign in with an account** (usual): the agent reads only the Gemini meeting notes that account can see, found by name wherever they are stored, or everything shared with it if it is the agent's own account. **Or a key file**: only folders shared with its address. A key-file account cannot be invited to meetings | C-suite |

### Connecting servers (SSH, read only)
"Mount a folder" in chat and **Add data** offers Google Drive, this server, and each server named under `servers` in `config.json`:

    "host_name": "App server",
    "servers": {"data-server": {"label": "Data server", "host": "data-server", "user": "agent", "key": "~/.ssh/handoff_readonly"}}

Put these in `config.local.json`, not `config.json`: they describe one company's machines.

The key is a **new key made only for this app**, never a person's own. On the other server it can do one thing: run `helper/readonly_ssh.py`, which lists folders, lists files and reads the start of plain-text files, inside the folders you name, and refuses everything else (no shell, no copying, no changes).

1. On this server: `ssh-keygen -t ed25519 -N "" -C crescer-agent -f ~/.ssh/handoff_readonly`.
2. On the other server: copy `helper/readonly_ssh.py` somewhere the user can read, and add one line to `~/.ssh/authorized_keys`, with the public key from step 1:

        restrict,command="python3 /path/to/readonly_ssh.py /folder/to/share /another/folder" ssh-ed25519 AAAA... crescer-agent

3. Connect to that server once by hand from this one, so its identity is saved in `known_hosts`. The app refuses servers it does not already trust.

To stop sharing, delete that line. The folders after the script name are the only ones it will look into, whatever the app asks.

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
- **Read-only outside its own folder, enforced in code.** Every write goes through `store.guard_write`, which refuses any path outside `HANDOFF_ROOT` and `HANDOFF_DATA`. Google Drive is signed in with the `drive.readonly` scope, so Google itself refuses changes. Servers are reached through `helper/readonly_ssh.py`, a forced command that can only list and read. A folder that overlaps the agent's own folders cannot be connected.
- **The meeting-notes bot is the switch for notes.** While it is off, notes found in Drive or a connected folder wait in `inbox/`, unread, and are filed (at their folder's level) when it is switched back on. A note a person uploads or pastes is always read at once.

## Logs and indexes
- `log.md` in the folder gets one line per change, in the same form people write by hand: `## [YYYY-MM-DD] type | what | who`. Types: `ingest`, `task`, `decision`, `library`, `undo`, `setup`. Ids only, never titles, because anyone who can open the folder can read it.
- `audit.log` in the app's data folder has every request that changed or downloaded something, with detail.
- Each folder's `INDEX.md` and each topic page are rebuilt whenever an item changes. `wiki/graph/` is rebuilt after a library link is published or undone.

## Tests
```
cd app
python -I -m unittest discover -s tests
```
They use a throwaway copy, a real local web server and stand-ins for every outside service. `HANDOFF_REAL_NOTES=<folder>` also checks the note reader on real Gemini notes (read only, nothing kept).

## Rebuild the library graph

From `app/`, run `python -B -m handoff.library` with `HANDOFF_ROOT` pointing at the knowledge folder when it lives elsewhere. The command rebuilds the staff-level index and CSVs in `wiki/graph/` from Markdown. The app's Knowledge search, map, and item pages read the same library data. The page and relationship formats are in [Vault Reference](../VAULT_REFERENCE.md).

### Directory and map

Open Wiki → Directory to browse connected folders and file types. Open Wiki → Topic directory to browse approved topics and their records. Search records finds individual indexed files by name. Open Wiki → Map for the picture of how everything links: topic tags, projects, owners, meeting attendance, tasks from meetings, decisions (with who decided and where), connected folders, and published library evidence. Everyone sees only what their level allows.

## Not proven yet
- Google Drive, Slack, Telegram, WhatsApp, Claude and OpenAI with real accounts. Each is tested with a stand-in only.
- How well the company model answers and how fast.
- Codex and Hermes as connected agents. Claude Code has been connected and asked real questions; Codex follows its documented settings; Hermes was checked with the protocol library it uses.
- The note reader on meetings with outsiders. It was checked on two real notes from the recurring meetings.

## Code map
`server.py` web address and API. `chat.py` the conversation. `actions.py` everything the agent can do. `engines.py` the AI choices. `sources.py`, `files.py`, `drive.py` data. `mcp.py` people's own agents. `channels.py` messages out. `recall.py` reading the wiki index first (what chat uses), `search.py` full-text search (the fallback), `gaps.py` the gap list. `ingest.py`, `gemini.py`, `pipeline.py` meeting notes. `decisions.py`, `tasks.py`, `catalog.py`, `tags.py`, `people.py` the folder's files. `store.py` every write, and the read-only guard. `library.py`, `librarian.py` the wiki library. `bots.py`, `schedule.py`, `scheduler.py` bots and the clock. `ui/` the screens, plain JavaScript with no build step.
