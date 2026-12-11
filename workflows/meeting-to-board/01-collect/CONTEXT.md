# 01 Collect

**Inputs:** the notes folder on Drive (read-only), `inbox/`, pasted notes.
**Process:** every 10 minutes list files. A file is new if its content hash is unknown, or changed since last time. Skip the rest. Make no AI call.
**Outputs:** the list of new or changed files, and their content hashes in the app's state.

Accepted: `.md` (Gemini export), `.txt` (plain notes). Anything else is left alone and noted in `log.md`.

If nothing is new, stop. Write one line to `log.md`.
