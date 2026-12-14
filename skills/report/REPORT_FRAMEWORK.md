# Report Framework

> Copied from the Crescer Work Engine on 2026-12-12. The "Derived From" section describes the two reports this shape was learned from; they are not in this folder.

**Purpose:** Reusable structure and style rules for `.docx` reports, so the format doesn't need to be re-explained each time one is requested.

**Not full automation.** Reports leave the vault and are seen by people who aren't you — the CEO, board, clients, colleagues. This framework fixes the *shape*; the *content* (what to focus on, what to leave out, which results matter) still comes from you each time, and the finished report should get your review before it's considered final, the same way code doesn't get pushed without a look first.

---

## Derived From

Analyzed the two existing reports in this folder before drafting this:

| | mag-analysis-report.docx | sss-xtf-pipeline-report.docx |
|---|---|---|
| Length | ~3,260 words, 27 headings | ~1,500 words, 14 headings |
| Tables | 10 | 4 |
| Shape | Background -> iterative approach (versioned, each with before/after tables) -> per-dataset results -> analysis manual -> open items | Format architecture -> existing-tool comparison -> our pipeline -> final comparison table |

Both stayed in the 1,500-3,300 word range (never book-length), used numbered headings (1., 1.1, 1.2), and put real weight on tables for anything comparative rather than prose. Neither had a TL;DR section — a TL;DR was the original deliberate addition (2026-07-05); upgraded 2026-07-26 to the full five-slot brief once `wiki/BRIEF_STANDARD.md` existed, since a board or client reader needs both the bottom line and the answers to the questions they're likely to ask afterward.

---

## Section Skeleton

Not every report needs every section — pick what applies, keep the rest out. Don't pad to fill a skeleton.

1. **Header** — title, date, prepared for (audience), pipeline/project name
2. **In Plain English** — the five-slot brief from `wiki/BRIEF_STANDARD.md` (What this is / Why it matters / How it works / What it gets you / If someone asks…), replacing the old freestanding TL;DR. This absorbs everything the TL;DR did (3-5 sentences a reader who stops here still understands) and adds the one piece that used to be missing: the **"If someone asks…"** block — the questions you're least comfortable being asked, answered in one line each, so they're covered before Q&A rather than improvised during it. This is the one section a non-technical reader is guaranteed to read; write it to the same tone contract as any other brief (no unexpanded acronyms, every number with a unit and a comparison).
3. **Background** — why this matters, kept brief. Don't re-teach the whole domain — one paragraph of context, not a primer.
4. **Approach** — what was built or changed. Single section for a comparison-style report; versioned subsections (e.g. v0.3 -> v0.6) if it's an iterative-improvement story with real before/after deltas at each step.
5. **Results** — table-first. If a number can go in a table instead of a sentence, put it in a table.
6. **Practical Guidance** *(optional)* — "how to read/use this output" — include only when handing off a tool or deliverable someone else will operate. Skip for pure status/comparison reports.
7. **Open Items / Next Steps** — what's unresolved, what's recommended next.

---

## Style Rules

- Numbered headings throughout (1., 1.1, 1.2...)
- One table per comparison or result set instead of a prose wall — this is what made both existing reports readable at their length
- Default toward the shorter end of 1,500-3,500 words unless the topic genuinely has that much substance — the goal is "to the point," not "short for its own sake" and not "a book"
- Technical language is fine, but define anything a board/client reader wouldn't already know in one clause, not a footnote
- No filler transitions or restating what a table already shows in the paragraph above it

---

## What I Need From You Each Time

Since this isn't full automation, a request still needs:
1. **Topic + source material** — which wiki pages, gaps, experiments, or pipeline this report covers
2. **Audience emphasis** — pure board/client (lean harder on the brief + Results, lighter on Approach detail) vs. a technical stakeholder (Approach and Practical Guidance carry more weight)
3. **Which optional sections apply** — does this need Practical Guidance? Is it a single-approach or versioned-iteration story?

Everything else — section order, heading numbering, table-first style, length discipline — comes from this file.
