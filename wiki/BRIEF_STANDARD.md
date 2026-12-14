# Brief standard

**What a brief is for:** answering a question out loud, in a meeting, without re-reading the page.

Pages in this folder are written by topic. Questions arrive by question. A brief bridges the two. It is not a summary: a summary shrinks a page, a brief answers it. This file is the only copy of the standard; link here instead of repeating it.

## Where it goes

Directly under the page's title (the `# ` line), above everything else. Nothing underneath is removed to make room.

Needed on: wiki pages, workflow `CONTEXT.md` files, hand-overs, reports.
Not needed on: meetings, tasks, decisions, `log.md`, generated `INDEX.md` and topic pages.

## The five parts

Always these five headings, in this order, spelled exactly like this. Tools search for the exact words.

```markdown
## In Plain English

### What this is
One or two sentences. No acronyms. One everyday comparison is welcome here.

### Why it matters
One sentence tying it to a client, a deliverable or a decision.

### How it works
3 to 5 numbered steps, each 15 words or fewer. The order things happen in, not the theory.

### What it gets you
The 2 or 3 facts people actually ask for. Every number has a unit and something to compare it with.

### If someone asks...
- **"<awkward question>"** - one-line answer.
- **"<awkward question>"** - one-line answer.
- **"<awkward question>"** - one-line answer.
```

The last part matters most. Pick the questions you would least like to be asked. Three easy questions means the brief failed.

## Rules inside the brief

1. Spell out every acronym the first time: "sidescan sonar (SSS)". If spelling it out does not help a stranger, leave it out.
2. No sentence over 25 words.
3. Every number has a unit and a comparison: not "0.064 m" but "6.4 cm, about the same as the standard tool".
4. Say who does what: "The agent skips notes with no Next steps", not "notes are skipped".
5. No filler words: leverage, robust, seamless, comprehensive, holistic, in order to, state-of-the-art.
6. No vague praise. "Promising" is not a fact. "Found 8 of 10 known targets" is.

## The 60-second test

Read only the brief, then answer three questions about the page out loud. If you cannot, the brief is not finished.

## Never invent a brief

If nobody understands a page well enough to brief it honestly, put `brief: needs-review` in its frontmatter and leave the brief out. A made-up explanation is worse than none: someone will repeat it in a meeting.

Words used in briefs and in the app are explained in `wiki/plain-english.md`.
