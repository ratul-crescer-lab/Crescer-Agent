# Bots

The hands behind the grunt work. One folder per bot: `BOT.md` says what it is for, what wakes it, which workflow it follows and what it may write. Edit that file to change the bot. Format: `VAULT_REFERENCE.md`.

- **Workers** read and file: the meeting-notes bot turns new notes into meetings, tasks and decision drafts. They may write only with the actions under `may`, and never anything that needs a person's Confirm (`ACTIONS.md`).
- **Librarian** queues source-backed library proposals in Needs you using a company or private-network model. It starts switched off with a ten-minute schedule. A C-suite member can turn it on from Bots. See `workflows/library/CONTEXT.md`.
- **The rest** look things up and report.
- A run that finds nothing new makes no AI call and leaves no trace. A run that finds something adds one line to `runs.md` and a full record in `output/`.
