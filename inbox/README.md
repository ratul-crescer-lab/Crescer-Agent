# Inbox

Drop files here and the agent reads and files them. Meeting notes (Gemini exports, or plain text with an `Attendees:` line and a `Next steps` or `Action items` section with bullets) become meetings, tasks and decision drafts. Other files are handled by `workflows/ingest/`.

- Files stay exactly as dropped. Nothing here is edited or deleted by the agent.
- A file the agent does not recognise is left alone and mentioned in `log.md`.
- Anything marked confidential by its words is stored C-suite only until an executive releases it.
