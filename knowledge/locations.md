# Storage Locations

Where company material lives and how the agent reads it. Read-only everywhere. The folders actually connected right now are cards in `knowledge/cards/` with a `source_id`, and are listed in the app under Add data. What is inside each one, folder by folder: `wiki/locations/` (generated).

| Name | Kind | Holds | How the agent reads it | Status |
|---|---|---|---|---|
| This folder's `inbox/` | vault | files people dropped | directly | Works |
| The server the app runs on (Ninja) | server | TODO: ask the C-suite | directly, for folders the C-suite connects | Ready. No real folder connected yet |
| Bali, other servers | server | TODO: ask the C-suite | file names, sizes and dates only, sent by `app/helper/connect.py` | Ready. Not run there yet |
| People's own computers | computer | whatever they pick | the list, plus the text of documents | Works |
| Google Drive | gdrive | docs, Gemini meeting notes | whatever is shared with the agent's own Google address | Needs its one-time set-up. Geoff to confirm the account |

Do not store credentials here.
