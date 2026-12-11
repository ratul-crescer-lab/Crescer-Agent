# Automation Design

## Principle
A scheduler wakes a **cheap check** (plain code). Only when something changed does the pipeline run. A quiet tick costs nothing.

```
every 10 min -> any new or changed note in inbox/? -no-> one line in log.md, stop
                                                   -yes-> collect -> extract -> match -> publish   (workflows/meeting-to-board/)
```

## Why cron is enough
Cron is the right trigger. Polling every 10 minutes means a note appears on the board within ~10 minutes of Gemini finishing it. The alternative (Drive push notifications) needs a public web address and is only worth it if 10 minutes is too slow.

Ninja (Linux), crontab:
```
(superseded: the scheduler now runs inside the server; see app/README.md)
```
On Windows use Task Scheduler running the same command, or `--loop` while testing.

## Borrowed patterns (ideas only, no code copied)
| Pattern | From |
|---|---|
| Code-only check before any model call | OpenMausBot checks, Hermes `no_agent` script |
| One catch-up run for a whole backlog | Hachi scheduler |
| One run at a time, atomic state writes | Hachi store, Hermes tick lock |
| Failure limit then stop retrying | Hermes kanban |
| Task states incl. "needs a person"; plain-language board; board page generated, not hand-edited | OpenMausBot team board |

## Agent runtime (from Orca, ideas only)
Orca's pattern: a bot is a name, a purpose and a place to run, and "where it runs" is two choices, machine and agent, with a model on top; machines that are not ready show as "setup needed" and cannot be picked. We copy that picker. We add what a company needs: per-agent limit on how sensitive the material may be, external providers off by default, and one company base prompt (rules every agent obeys) that an agent's own prompt cannot override. Orca's own default is full access with no prompts; ours is read-only.

## Stages
1. **MVP (this folder):** local files in, board out, synthetic data.
2. **Real input:** read-only Drive access (Geoff to approve), read-only access to Bali and Ninja listings.
3. **LLM extractor:** replaces the rules parser; must run on approved infrastructure because notes leave the machine. Decide with Geoff.
4. **Delivery adapters:** Slack first; Telegram or WhatsApp as the user prefers. One adapter per channel behind `notify.send`, each off until enabled.
5. **Access enforcement:** `exec-only` material in a place members cannot open (see `ACCESS.md`).

## Confidentiality for unattended runs (suggestion, to revisit)
The job cannot judge what is sensitive. Until Geoff or Hemanth release an item it is marked `review: pending`, and notes matching sensitive keywords start as `exec-only`. Members' board shows only released, non-restricted items.
