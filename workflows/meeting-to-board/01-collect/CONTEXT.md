# 01 Collect

**Inputs:** meeting folders on Drive (read-only, one per meeting, set up by the C-suite on the Meetings page), other Gemini notes the Drive sign-in can see, `inbox/`, pasted notes.
**Meeting folders:** a note in one is filed under that meeting's name (`series`), and under the project of the same name if there is one. The account-wide reader leaves those files alone.
**Process:** every 10 minutes list files. A file is new if its content hash is unknown, or changed since last time. Skip the rest. Make no AI call.
**Outputs:** the list of new or changed files, and their content hashes in the app's state.

Accepted: `.md` (Gemini export), `.txt` (plain notes). Anything else is left alone and noted in `log.md`.

If nothing is new, stop. Write one line to `log.md`.
