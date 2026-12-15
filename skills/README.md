# Skills

## In Plain English
- **What this is:** a shelf of written know-how. A skill is one folder with a `SKILL.md` that says how to do one kind of job well: draw a diagram, write a report, and later make a deck or summarise meeting notes.
- **Why it matters:** the same job gets done the same way every time, by whoever does it (a person, the chat, a bot, or Claude Code opened on this folder), without explaining it again.
- **How it works:** read the skill's `SKILL.md` before doing that kind of job, and follow it. The skill names any tool it needs. Nothing here runs by itself.
- **What it gets you:** one place to see what the agent knows how to do, and to add to it.
- **If someone asks…**
  - *Can the app use these yet?* No. For now this is a list; wiring skills into the chat and bots comes later.
  - *Who adds a skill?* A lead or the C-suite, by adding a folder and a row below.
  - *Are the drawing tools installed?* On the company server, in `Agent_Aux_Files` (not in this folder). The draw skill says how to run them.

## The directory

| id | What it does | Use it when | Needs | State |
|---|---|---|---|---|
| [draw](draw/SKILL.md) | Makes a diagram, flow or one-page visual explanation | Something is easier to see than to read | Archify and diagram-design, installed in `Agent_Aux_Files` on the server | Ready for an agent on the server; the chat does not run it yet |
| [report](report/SKILL.md) | Writes a report for people outside the team, in a fixed shape | A write-up is going to the CEO, the board or a client | A Word (.docx) writer | Listed; not used by the app yet |

Wanted later (no folder yet): **deck** (make a presentation), **meeting summary** (a short summary of one meeting note for people who were not there).

## Rules
- One folder per skill: `skills/<id>/SKILL.md`, plus any reference files it reads. The procedure lives here, not in a tool's own settings, so every agent can read it. (`.claude/skills/` only holds short wrappers for Claude Code that point here.)
- A skill describes how to do a job. It never widens what a person or bot may see or do: `ACCESS.md` and `ACTIONS.md` still decide that.
- Third-party tools a skill uses are named with their source and licence, and are installed only after someone approves it, in a folder called `Agent_Aux_Files` outside this folder, so the agent's own files stay plain Markdown.
- Add a row to the table above in the same change that adds the folder.

## SKILL.md header
```yaml
id: "draw"
name: "Draw"
does: "one line"
use_when: "one line"
needs: ["tools it needs"]
state: "listed"        # listed | ready | retired
source: "where it came from"
added: "YYYY-MM-DD"
```
