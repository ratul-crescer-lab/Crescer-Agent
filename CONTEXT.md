# Router

Find the row that matches what is happening. Read only the file it names.

| When this happens | Go to | It stores in |
|---|---|---|
| Someone types in the app's chat | `workflows/chat/CONTEXT.md` | Whatever the request leads to, as listed in `ACTIONS.md` |
| A meeting note appears (Drive, `inbox/`, or pasted) | `workflows/meeting-to-board/CONTEXT.md` | `meetings/`, `tasks/`, draft decisions in `decisions/drafts/` |
| Files or folders are handed over (dropped, or a path, server or Drive folder connected) | `workflows/ingest/CONTEXT.md` | `knowledge/cards/`, plus tasks or decisions found inside |
| Someone asks "where is / what is / who owns / what happened" | Topic page, then `INDEX.md`, then the card, then the original only if needed. The app's chat does the same (`workflows/chat/CONTEXT.md`) | An unanswered question goes to `gap-engine/gaps.md` |
| Someone asks how we solved an earlier problem | `wiki/graph/INDEX.md`, then the library page and the source evidence in `edges.csv` (see `VAULT_REFERENCE.md`) | An unanswered question goes to `gap-engine/gaps.md` |
| The librarian checks newly filed meetings and documents | `workflows/library/CONTEXT.md` | `wiki/proposals/`, then library pages (links between existing pages at once, new pages after review) |
| Someone writes a quick note for the record (**Meetings**, then **Notes**) | No routine: people write these by hand, with a project and an approved tag | `notes/` |
| An item needs a project, a new project appears, or a name looks misheard | `workflows/tagging/CONTEXT.md` | `knowledge/meetings.md`, `knowledge/projects.md`, `knowledge/names.md` |
| A brief is wanted before a meeting | `workflows/pre-meeting-brief/CONTEXT.md` | Nothing: it is built each time |
| Someone says "we decided", or a meeting records a decision | `workflows/record-decision/CONTEXT.md` | `decisions/drafts/`, then the register once confirmed |
| Someone asks for something that may go against an earlier decision | Read active decisions on that topic first (`decisions/INDEX.md`, then the entry). Show the old decision and its reasons before going on | Nothing, or a decision that replaces the old one |
| Someone leaves or changes project | `handoffs/README.md` | `handoffs/` |
| Two sources disagree | Show both, ask the owner | `gap-engine/gaps.md` |
| An executive describes a routine | Draft `bots/<name>/BOT.md` and show it for approval | `bots/<name>/` |
| A request not covered here | Say so, and add a line to `gap-engine/gaps.md` | `gap-engine/gaps.md` |
| Nothing new | Do nothing. Make no AI call | One line in `log.md` |

## Before any answer or write
1. Who is asking, and what is their tier? (`ACCESS.md`)
2. Is the item they want at or below their level? If not, leave it out and do not hint that it exists. If nothing else answers them, say what was found at their level and that the C-suite can help further.
3. Is this a change? Check `ACTIONS.md` for whether it needs confirmation.

## Tags
Topics and projects come only from `knowledge/tags.md`. A meeting's project comes first from `knowledge/meetings.md`. Anything that does not fit goes to the unfiled list with a question. Do not guess.
