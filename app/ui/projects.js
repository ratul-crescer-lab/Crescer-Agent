// The Projects section of the Wiki (approve, add, hide, meeting settings) and the Ingest button.
import {S, h, api, toast, run, empty, sure, dialog, field, pick, icon, can, ago} from "./lib.js";

function addProject() {
  const name = h("input", {placeholder: "Linz"}), words = h("input", {placeholder: "Optional, with commas: coastline, survey"});
  const d = dialog("Add a project", field("Name", name), field("Words that mean this project", words, "A note that mentions one of these can be filed under it."),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("POST", "projects", {name: name.value, keywords: words.value}); d.close(); toast("Project added"); await S.reload(); })}, "Add"),
      h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

async function meetingSettings() {
  const s = await api("GET", "meeting-rules"), list = h(".stack.tight");
  const row = (r = {}) => {
    const meeting = h("input", {value: r.meeting || "", list: "rule-meetings", "aria-label": "Meeting", placeholder: "Meeting"});
    const project = pick([["", "By keywords"], ["none", "No project"], ...s.projects.map(p => [p, p])], r.project || "", {"aria-label": "Project"});
    const date = (value, label) => h("input", {value: value || "", "aria-label": label, placeholder: label + " (YYYY-MM-DD)"});
    const from = date(r.from, "From"), until = date(r.until, "Until"), practice = h("input", {type: "checkbox", checked: r.rehearsal === "yes"});
    const el = h(".rule", {}, meeting, project, from, until, h("label.small", {}, practice, " Rehearsal"), h("button.btn.small", {type: "button", onclick: () => el.remove()}, "Remove"));
    el.value = () => ({meeting: meeting.value, project: project.value, from: from.value.trim(), until: until.value.trim(), rehearsal: practice.checked ? "yes" : "no"});
    return el;
  };
  list.append(...s.rules.map(row));
  const d = dialog("Meeting settings", h("p.mute.small", {}, "Which project each meeting belongs to, and between which dates. A ? means the date is not known yet: that line waits. Kept in knowledge/meetings.md."),
    h("datalist", {id: "rule-meetings"}, s.meetings.map(m => h("option", {value: m}))), list,
    h(".row", {}, h("button.btn", {type: "button", onclick: () => list.append(row())}, "Add a line")),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("POST", "meeting-rules", {rules: [...list.children].map(el => el.value())}); d.close(); toast("Saved. New notes follow this; use Apply to move what is already filed."); })}, "Save"),
      h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

async function retag() {
  const p = await api("GET", "retag"), choose = [["__keep", "Leave as is"], ["none", "No project"], ...p.projects.map(x => [x, x])];
  const counter = h("p.small.mute"), go = h("button.btn.go", {onclick: run(send)}), groups = [], loose = [];
  const itemRow = (it, group) => {
    const box = h("input", {type: "checkbox", checked: true, "aria-label": "Move " + it.title}), to = h("span.small.mute");
    box.onchange = refresh;
    const el = h("label.small", {style: "display:flex;gap:8px;align-items:baseline"}, box, h("span", {}, h("b", {}, it.kind), " · ", it.title), to);
    return {it, box, to, el, group};
  };
  const refresh = () => {
    let n = p.unlisted;
    for (const r of [...loose, ...groups.flatMap(g => g.rows)]) {
      const target = r.group ? r.group.sel.value : r.it.to, keep = target === "__keep";
      r.to.textContent = keep || !r.box.checked ? " stays as it is" : `  ${r.it.from} → ${target === "none" ? "no project" : target}`;
      if (r.box.checked && !keep) n++;
    }
    counter.textContent = n ? `${n} item${n > 1 ? "s" : ""} will change. Anything unticked stays as it is.` : "Nothing will change.";
    go.textContent = n ? `Move ${n} item${n > 1 ? "s" : ""}` : "Nothing to move"; go.disabled = !n;
  };
  for (const m of p.meetings) {
    const sel = pick(choose, m.to, {"aria-label": "Project for " + m.name}), g = {m, sel, rows: []};
    g.rows = m.items.map(it => itemRow(it, g));
    sel.onchange = () => { for (const r of g.rows) r.box.checked = sel.value !== "__keep"; refresh(); };
    groups.push(g);
  }
  for (const it of p.other) loose.push(itemRow(it, null));
  const card = g => h(".item", {}, h("div", {}, h("b", {}, g.m.title || g.m.name), h("p.small.mute", {}, [g.m.date, g.m.who.length && g.m.who.join(", ") + (g.m.who_more ? ` and ${g.m.who_more} more` : "")].filter(Boolean).join(" · ")),
      g.m.about && h("p.small", {}, g.m.about), h("p.small", {}, g.m.reason, ` Filed now under ${g.m.from}.`),
      g.m.guess && g.m.guess !== g.m.to && h("p.small", {}, "The words in it point to ", h("b", {}, g.m.guess), ". ", h("button.link.small", {type: "button", onclick: () => { g.sel.value = g.m.guess; g.sel.onchange(); }}, "Use this")),
      h("details", {}, h("summary.small", {}, `What moves (${g.rows.length}${g.m.hidden ? ` + ${g.m.hidden} more tasks` : ""})`), h(".stack.tight", {}, g.rows.map(r => r.el)))), g.sel);
  async function send() {
    const choices = {}, leave = [];
    for (const g of groups) { if (g.sel.value !== "__keep") choices[g.m.id] = g.sel.value; }
    for (const r of [...loose, ...groups.flatMap(x => x.rows)]) if (!r.box.checked || (r.group && r.group.sel.value === "__keep")) leave.push(r.it.id);
    const r = await api("POST", "retag", {choices, leave}); d.close();
    toast(`${r.changed} items re-tagged`, {label: "Undo", action: r.undo && run(async () => { await api("POST", "undo/" + r.undo, {}); toast("Put back as it was"); await S.reload(); })});
    await S.reload();
  }
  const total = p.moves.reduce((n, m) => n + m.count, 0);
  const d = dialog("Apply meeting settings to what is filed",
    p.waiting_for_date.length > 0 && h("p.pill.warn", {}, "Waiting for a date, so left as they are: " + p.waiting_for_date.join(", ")),
    total ? h("p.mute.small", {}, "The meeting rules would change the project label on the items below. Open “What moves” to see exactly which. Pick Leave as is to keep a meeting and its tasks as they are.")
      : h("p", {}, "Nothing would move."),
    total > 0 && h("table.moves", {}, h("tr", {}, ["What", "From", "To", "Count"].map(x => h("th", {}, x))), p.moves.map(m => h("tr", {}, [m.what, m.from, m.to, m.count].map(x => h("td", {}, String(x)))))),
    groups.map(card), p.more_meetings > 0 && h("p.mute.small", {}, `${p.more_meetings} more meetings follow the same rules and will move too.`),
    loose.length > 0 && h("details", {}, h("summary.small", {}, `Other items (${loose.length}${p.unlisted ? ` + ${p.unlisted} more` : ""})`), h(".stack.tight", {}, loose.map(r => r.el))),
    counter, h(".row", {}, total > 0 && go, h("button.btn", {onclick: () => d.close()}, total > 0 ? "Leave as is" : "Close")));
  refresh();
}

// The cards on the Wiki. `open` opens a project's page.
export function projectSection(v, open) {
  const answer = (s, approve) => run(async () => { await api("POST", "projects/answer", {name: s.name, approve}); toast(approve ? s.name + " added" : "Will not be suggested again"); await S.reload(); });
  const card = p => h(".wiki-card", {}, h("button.wiki-project", {onclick: () => open("project:" + p.slug)}, icon("wiki"), h("strong", {}, p.name)),
    v.can_hide && h("button.link.small", {onclick: run(async () => { await api("POST", `projects/${p.slug}/hide`, {on: !p.hidden}); S.refresh(); })}, p.hidden ? "Show again" : "Hide"));
  const shown = v.projects.filter(p => !p.hidden), off = v.projects.filter(p => p.hidden);
  return h("section.wiki-section", {}, h(".row", {}, h("h2.grow", {}, "Projects"),
    h("button.btn.small", {onclick: addProject}, "Add project"),
    v.can_set_meetings && h("button.btn.small", {onclick: run(meetingSettings)}, "Meeting settings"),
    v.can_hide && h("button.btn.small", {onclick: run(retag)}, "Apply to filed items")),
    v.suggested.map(s => h(".item", {}, h("div", {}, h("b", {}, "New project: " + s.name + "?"), h("p.small.mute", {}, `From the meeting “${s.seen}”.`)),
      h(".row", {}, h("button.btn.go.small", {onclick: answer(s, true)}, "Approve"), h("button.btn.small", {onclick: answer(s, false)}, "Not a project")))),
    shown.length ? h(".wiki-projects", {}, shown.map(card)) : empty("No projects yet."),
    v.can_hide && off.length > 0 && h("details", {}, h("summary.small.mute", {}, `Hidden (${off.length})`), h(".wiki-projects", {}, off.map(card))));
}

// Read new notes now and let the company model check names. It runs on the server, so leaving the page does not stop it.
export function ingestButton(done) {
  if (!can("add_note")) return null;
  const said = h("span.small.mute", {"aria-live": "polite"}), button = h("button.btn", {type: "button", title: "Read new notes, check names and update the wiki"}, "Ingest");
  const show = s => {
    button.disabled = s.running;
    said.textContent = s.running ? s.step + "..." : s.result ? `${s.result} (${ago(s.at)})` : "";
  };
  const follow = async waiting => {
    const s = await api("GET", "ingest");
    show(s);
    if (s.running) setTimeout(() => said.isConnected && follow(true).catch(e => toast(e.message, {bad: true})), 2500);
    else if (waiting && done) done();
  };
  button.onclick = run(async () => { show(await api("POST", "ingest", {})); setTimeout(() => follow(true).catch(e => toast(e.message, {bad: true})), 1200); });
  follow(false).catch(() => {});
  return h(".ingest", {}, button, said);
}
