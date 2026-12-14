---
id: "draw"
name: "Draw"
does: "Makes a diagram, flow or one-page visual explanation as a standalone HTML file"
use_when: "Something is easier to see than to read: how a pipeline flows, what connects to what, a comparison for a deck or report"
needs: ["Archify (github.com/tt-a1i/archify, Apache-2.0, needs Node 18+)", "diagram-design (github.com/cathrynlavery/diagram-design, MIT, plain HTML/SVG)"]
state: "listed"
source: "Crescer Work Engine, wiki/DIAGRAM_GUIDE.md (2026-11-08)"
added: "2026-12-12"
---

# Draw

**Not installed yet.** Neither drawing tool is in this folder. Until someone approves installing them, this file is the plan for how drawing will work.

## The keyword
A message that starts with `DRAW:` is a diagram request. Make one; do not ask whether a diagram is wanted.

| Message starts with | Tool | Use it for |
|---|---|---|
| `DRAW:` | chosen by the rules below | the default: say what you want to understand |
| `DRAW:explore` | **Archify** | a running system or code to click through: what feeds what, states, schemas, sequences, one-page explainers |
| `DRAW:present` | **diagram-design** | anything for slides, reports or the wiki: comparisons, timelines, quadrants, cycles, org charts, charts, redrawing an existing diagram |

## Choosing for a plain `DRAW:`
- **Archify** if the subject is a running system or code: pipelines, data flow, states, schemas, "how does X work end to end", or "explain this on one page".
- **diagram-design** if the subject is an idea or is for an audience: comparisons, priorities, cycles, hierarchies, timelines for a deck, charts, or redrawing an existing diagram file.
- Both apply (a pipeline going into a deck): use Archify to understand it and diagram-design for the version people see, and say which you used. Still unsure: state the choice in one line and go on.

## Before drawing
1. **Ground it.** Read the cards, wiki pages or code it is about first. Never draw what a system "probably" does.
2. **Keep it simple.** At most 12 boxes, one main path, plain labels (`wiki/plain-english.md`). Offer more detail afterwards.
3. **Mark what was assumed.** Anything inferred rather than read is said in the reply, not drawn as fact.
4. **No numbers from nowhere.** Timelines and charts are illustrative unless they have a source; say so.
5. **Check who is asking.** A diagram shows only what that person may see (`ACCESS.md`).

## Where files go
- Finished diagrams: `diagrams/<project>/<slug>.html`, with any `.svg` or `.png` beside it.
- Working files from Archify stay outside this folder.

## After drawing
Reply in two or three lines: what was drawn, the file, and anything assumed. A diagram never replaces a page's plain-English brief.

## Tool notes (for whoever installs them)
- Archify: run with `ARCHIFY_UPDATE_CHECK_DISABLED=1`, never let it update itself, and never switch on its always-on explainer rules.
- diagram-design: on first use it asks whether to customise its style; answer "keep default" unless told otherwise. PNG export needs Playwright; SVG and print-to-PDF do not.
