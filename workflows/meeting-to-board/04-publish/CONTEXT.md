# 04 Publish

**Inputs:** the create, update and flag list.
**Process:**
1. Write `meetings/mtg-NNNN.md` and the tasks. Every task carries its source sentence and `review: pending` until a person has looked.
2. Write one draft decision per Gemini decision, to `decisions/drafts/`, with its task if it has one and its reasons if the note gave any. Otherwise write "reason not recorded".
3. Anything unsure (owner missing, name not on the team list, sensitive words, items that disagree) goes to **Needs review** with the reason.
4. A note whose words look confidential (see `ACCESS.md`) is stored `exec-only` until an executive releases it.
5. Regenerate the `INDEX.md` of `meetings/`, `tasks/` and `decisions/`.
6. Tell the people involved (the outbox). Append to `log.md`.

**Outputs:** the board, the indexes, the log line.
