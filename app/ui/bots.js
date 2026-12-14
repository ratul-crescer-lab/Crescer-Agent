// Bots: a name, a job, how it behaves, which AI it uses, and when it runs.
import {S, h, api, enc, toast, run, dialog, sheet, sure, field, pick, levels, can, ago, empty, md} from "./lib.js";
import {head} from "./data.js";

// Starting points. Pressing one fills the form, and everything can be changed.
const IDEAS = [
  {name: "Deadline Watch", job: "Points out work that is slipping, before it is late.", personality: "Short and factual. Never blames anyone.", tasks: ["List tasks due in the next five days that are not in progress", "List overdue tasks with their owners", "Say which one matters most and why"], when: "every weekday 9am"},
  {name: "Week in Review", job: "Writes the weekly summary for the C-suite.", personality: "Plain words, no filler. Leads with what changed.", tasks: ["Summarise what was finished this week", "List decisions made this week with their reasons", "List what is blocked and who can unblock it"], when: "every friday 4pm"},
  {name: "Onboarding Guide", job: "Answers new people's questions about where things are and who does what.", personality: "Patient and friendly. Explains terms the first time they come up.", tasks: [], when: ""},
];
const MAY = {"note.add": "file meeting notes", "task.add": "add tasks", "task.update": "update tasks", "decision.draft": "draft decisions", "tag.propose": "suggest tags", "handoff.write": "write hand-overs", "library.propose": "propose library changes"};
const DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"], cap = s => s[0].toUpperCase() + s.slice(1);

// When it runs, chosen from menus. `.spec()` gives the text the scheduler reads.
function whenPick(spec = "") {
  const m = spec.match(/^every (day|weekday|monday|tuesday|wednesday|thursday|friday|saturday|sunday) (.+)$/), n = spec.match(/^every (\d+)([mh])$/), t24 = t => { const x = t.match(/^(\d+)(?::(\d+))?(am|pm)?$/); return x ? String((+x[1] % 12) + (x[3] === "pm" ? 12 : x[3] ? 0 : +x[1] >= 12 ? 12 : 0)).padStart(2, "0") + ":" + (x[2] || "00") : "09:00"; };
  const kind = pick([["", "Only when asked"], ["weekday", "Every weekday"], ["day", "Every day"], ...DAYS.map(d => [d, "Every " + cap(d)]), ["hours", "Every few hours"], ["own", "Something else"]], !spec ? "" : m ? m[1] : n && n[2] === "h" ? "hours" : "own", {"aria-label": "How often"});
  const time = h("input", {type: "time", value: m ? t24(m[2]) : "09:00", "aria-label": "Time"}), hours = h("input", {type: "number", min: "1", max: "168", value: n ? n[1] : "4", "aria-label": "Hours"}), own = h("input", {value: spec, placeholder: "every 30m, or 0 7 1 * *", "aria-label": "Schedule"}), said = h("small.hint");
  const el = h(".stack.tight", {}, h(".row", {}, h(".grow", {}, kind), time, hours, own), said);
  let wait;
  const spec2 = () => kind.value === "" ? "" : kind.value === "hours" ? `every ${hours.value}h` : kind.value === "own" ? own.value.trim() : `every ${kind.value} ${time.value}`;
  const draw = () => {
    time.hidden = !["weekday", "day", ...DAYS].includes(kind.value); hours.hidden = kind.value !== "hours"; own.hidden = kind.value !== "own"; for (const x of [time, hours, own]) x.style.width = "auto";
    clearTimeout(wait); if (!spec2()) return said.textContent = "";
    wait = setTimeout(async () => { try { const r = await api("GET", "schedule?spec=" + enc(spec2())); said.textContent = r.next[0] ? "Next: " + new Date(r.next[0]).toLocaleString(undefined, {weekday: "long", day: "numeric", month: "long", hour: "2-digit", minute: "2-digit"}) : "That time has passed"; } catch (e) { said.textContent = e.message; } }, 250);
  };
  for (const x of [kind, time, hours, own]) x.addEventListener("input", draw); draw();
  return Object.assign(el, {spec: spec2});
}

function editor(b, idea) {
  const v = b || idea || {}, llm = !b || (b.kind || "llm") === "llm", librarian = b?.kind === "builtin:librarian";
  const ready = S.me.engines.filter(e => !librarian || !e.external), first = b?.schedules?.[0];
  const name = h("input", {value: v.name || "", placeholder: "Deadline Watch"}), job = h("textarea", {value: v.job || "", style: "min-height:52px", placeholder: "What is it for, in a sentence"}), how = h("textarea", {value: v.personality || "", style: "min-height:52px", placeholder: "Short and factual"}), todo = h("textarea", {value: (v.tasks || []).join("\n"), placeholder: "One per line"}), mem = h("textarea", {value: v.memory || "", style: "min-height:52px", placeholder: "Anything it should always know"});
  const eng = pick([["", librarian ? "Available company or private model" : "Whatever answers by default"], ...ready.map(e => [e.id, e.label + (e.ready ? "" : " (not connected)") + (e.external ? ", staff-level only" : "")])], v.backend || ""), lvl = levels(v.max_access || "staff"), when = whenPick(first ? first.spec : idea?.when || "");
  const d = dialog(b ? "Change " + b.name : "New bot", !b && !idea && h("div", {}, h("p.small.mute", {style: "margin-bottom:7px"}, "Start from one of these, or fill it in yourself."), h(".row", {}, IDEAS.map(i => h("button.btn.small", {onclick: () => { d.close(); editor(null, i); }}, i.name)))),
    field("Name", name), field("Its job", job), llm && field("How it behaves", how), llm && field("What it does each time it runs", todo), field("When it runs", when, b?.schedules?.length > 1 ? `This changes its first schedule. It has ${b.schedules.length}.` : ""),
    (llm || librarian) && h(".row", {style: "align-items:end"}, h(".grow", {}, field("Which AI", eng)), h(".grow", {}, field("May see up to", lvl))), llm && h("details", {}, h("summary", {}, "Things to remember"), h("div", {style: "margin-top:8px"}, mem)),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => {
      const x = {name: name.value.trim(), job: job.value.trim()}; if (llm || librarian) Object.assign(x, {backend: eng.value, model: eng.value === (b?.backend || "") ? b?.model || "" : "", max_access: lvl.value});
      if (llm) Object.assign(x, {personality: how.value.trim(), tasks: todo.value.split("\n"), memory: mem.value.trim()});
      const spec = when.spec();
      if (!b) await api("POST", "bots", {...x, enabled: true, schedules: spec ? [{name: name.value.trim(), spec}] : []});
      else {
        await api("PATCH", "bots/" + b.id, x);
        if (first && !spec) await api("DELETE", `bots/${b.id}/schedules/${first.id}`); else if (first && spec !== first.spec) await api("PATCH", `bots/${b.id}/schedules/${first.id}`, {spec}); else if (!first && spec) await api("POST", `bots/${b.id}/schedules`, {name: x.name, spec});
      }
      d.close(); toast(b ? "Saved" : x.name + " is ready"); S.reload();
    })}, b ? "Save" : "Create"), h("button.btn", {onclick: () => d.close()}, "Cancel"), b && can("delete") && h("button.btn.bad", {style: "margin-left:auto", onclick: () => sure(`Delete ${b.name}?`, "Its past reports stay in the folder.", "Delete", async () => { await api("DELETE", "bots/" + b.id); S.reload(); })}, "Delete")));
}

const result = r => [h(".row", {}, r.quiet ? h("span.pill", {}, "Nothing new") : r.status === "ok" ? h("span.pill.ok", {}, "Done") : h("span.pill.bad", {}, "Not done"), h("span.small.mute", {}, ago(r.started))), h(".doc", {style: "max-height:none"}, md(r.output || r.error || "Nothing to report."))];
async function reports(b) {
  const rs = await api("GET", `bots/${b.id}/runs`);
  sheet(b.name, rs.length ? rs.map(r => h(".stack.tight", {}, result(r))) : empty("It has not run yet."));
}

export async function botsView() {
  const bots = await api("GET", "bots"), boss = can("manage_bots"), any = S.me.engines.some(e => e.ready);
  const go = b => run(async e => { const t = e.currentTarget, was = t.textContent; t.textContent = "Working..."; try { const r = await api("POST", `bots/${b.id}/run`, {}); sheet(b.name, result(r)); S.drawSide(); } finally { t.textContent = was; } });
  const said = b => (b.last?.text || "").split("\n")[0];
  const row = b => h(".way", {"data-bot": b.id}, h("div", {}, h(".row", {}, h("h3", {}, b.name), b.enabled ? "" : h("span.pill", {}, "Off"), b.enabled && !b.ready && h("span.pill.warn", {}, b.why), b.may?.length ? h("span.pill", {}, "Worker") : ""), h("p", {}, b.job),
      h("p.small", {}, [b.schedules.filter(s => s.enabled).map(s => s.words).join(", ") || "Runs when asked", b.checked && "Checked " + ago(b.checked)].filter(Boolean).join(". ")),
      b.last && h("p.small", {}, (b.last.status === "ok" ? "Last found, " : "Last try failed, ") + ago(b.last.started) + ": " + said(b)),
      b.may?.length > 0 && h("p.small.mute", {}, "May " + b.may.map(a => MAY[a] || a).join(", ") + ". Never confirms, sends or shares.")),
    h(".row", {}, (b.kind || "llm") === "llm" && b.enabled && h("button.btn", {onclick: run(async () => { const c = await api("POST", "chats", {bot: b.id}); await S.go("chat", c.id); })}, "Chat"), can("run_bot") && b.enabled && h("button.btn", {onclick: go(b)}, "Run now"), h("button.btn", {onclick: run(() => reports(b))}, "Reports"),
      h("button.btn", {onclick: () => sheet(b.name, h("p.small.mute.mono", {}, b.file), h(".doc", {style: "max-height:none"}, md(b.text)))}, "Its rules"),
      boss && h("button.btn", {onclick: () => editor(b)}, "Change"), boss && h("button.btn.quiet", {onclick: run(async () => { await api("PATCH", "bots/" + b.id, {enabled: !b.enabled}); S.reload(); })}, b.enabled ? "Turn off" : "Turn on")));
  return h(".page", {}, head("Bots", "The hands behind the grunt work. Each has one job, written in its own BOT.md. Workers file what they find; the rest look things up and report. None can confirm, send or share anything.", boss && h("button.btn.go", {onclick: () => editor()}, "New bot")),
    !any && h(".panel", {}, h("p", {}, "No AI is connected. Meeting notes and the morning brief can still run."), boss && h("button.btn", {style: "justify-self:start", onclick: () => S.go("connect")}, "Connect an AI")), h("div", {}, bots.map(row)), !bots.length && empty("No bots yet."));
}
