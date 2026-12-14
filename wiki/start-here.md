# Start here

## In Plain English

### What this is
The company agent is a shared folder of plain files: meetings, tasks, decisions and notes about where data lives. A small web app sits on top, so people can chat with it instead of opening files. Think of it as an office manager who keeps the filing cabinet tidy and answers questions from it.

### Why it matters
When someone is away or leaves, their work, decisions and data locations stay findable, without asking around.

### How it works
1. Meeting notes arrive from Google Drive, a connected folder or a paste in chat.
2. The meeting-notes bot turns them into a meeting, tasks and draft decisions.
3. The person who made a decision confirms it before it counts.
4. Connected servers and Drive are only read, never changed.
5. Anyone asks in chat; answers come from the folder, with item numbers.

### What it gets you
- Every answer points at a file you can open, such as `[task-0012]` or `[dec-0003]`.
- Nothing is written outside the agent's own folder. The code refuses it.
- Restricted items stay hidden from people below their access level, in chat, search and the map.

### If someone asks...
- **"Can the agent change our data on Ninja, Wall-e or Drive?"** - No. It reads them. A guard in the code refuses any write outside its own folder.
- **"What if the AI gets something wrong?"** - Tasks can be undone, and decisions are only drafts until their maker confirms them.
- **"Does our data go to an outside AI?"** - Only staff-level material, and only if someone connects one. The company's own model sees the rest.

## Your first ten minutes

1. Sign in with the key you were given.
2. Open **Chat** and type `what are my tasks?`
3. Type `add to action items: <something you need to do>`. It becomes a task with a project and topic.
4. Open **Needs you** to see anything waiting for your answer.
5. Open **Wiki**, then **Map**, to see how meetings, tasks, decisions and folders link up.

## Phrases that work

| Say | What happens |
|---|---|
| `add to action items: send the survey plan to Geoff by Friday` | A task for you, sorted into a project and topic |
| `add this to action items` (after a message, or with a file attached) | The same, using what you just said or attached |
| `add a task for Sachin to check the SVP files` | A task for someone else, if your role allows it |
| `what are my tasks?` / `what is overdue?` | Your list, or what is late |
| `what was decided about the boresight?` | Confirmed decisions, with reasons |
| `where are the S7K files?` | Folders that hold them, from the file lists |
| `ingest this` (with a meeting note pasted below it) | The note becomes a meeting, tasks and draft decisions |

## Where to read next

- Words you may not know: `wiki/plain-english.md`
- Who can see what: `ACCESS.md`
- The fixed list of things the agent can do: `ACTIONS.md`
- How pages open with a brief: `wiki/BRIEF_STANDARD.md`
