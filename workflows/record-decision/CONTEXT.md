# Record a decision

A decision is a choice that **closed off another option**. "We fixed the bug" is a log line, not a decision. When unsure, ask: could someone later want the other option back?

## Where drafts come from
- A meeting note lists it under **Decisions** (automatic draft).
- Someone says "we decided" in chat or in a task.
- Typed by hand.

## Process
1. **Draft** into `decisions/drafts/dr-NNNN.md` with the fields below. Fill only what is stated.
2. **Link it:** the task or meeting it came from, the project, one to three topics from `knowledge/tags.md`.
3. **Ask the decider once** to confirm, and for any reason that is missing. If none is given, the reason stays "reason not recorded". Never write a reason that nobody gave.
4. **Confirm:** the decider (or a c-suite member) confirms. It moves into the project register `decisions/<project>.md` as the next `D-NNN`, status `active`.
5. **Replace, never edit.** A later choice that reverses it gets a new entry. The old one is marked `superseded by D-NNN` and otherwise stays exactly as written.
6. `decisions/INDEX.md` is regenerated.

## Fields
`Date` · `Status` (draft, active, superseded by D-NNN, reverted) · `Task` · `Decided by` · `Source` (meeting or chat) · `Project` · `Tags` · `Who can see it` · Context · Decision · Reasons · Rejected alternatives · Evidence · Revisit if.

## Using decisions
Before starting or suggesting something, read active decisions on its topic. If the request goes against one, say so and show its reasons. Watch each "Revisit if" line. When its condition looks met, tell the decider.

## Restricted decisions
Decisions above staff level go in `decisions/restricted.md`, and are left out of `decisions/INDEX.md`, because a file anyone can open must not describe them.
