// Board, meetings and decisions.
import {S, h, icon, api, toast, run, copy, dialog, sheet, sure, field, pick, levels, projects, topicPick, can, person, face, ago, day, today, many, empty, md} from "./lib.js";
import {head} from "./data.js";
import {pasteNote} from "./chat.js";

const COLS = [["unassigned", "No owner"], ["open", "To do"], ["in-progress", "In progress"], ["blocked", "Blocked"], ["done", "Done"]];
const NAMES = {...Object.fromEntries(COLS), dropped: "Dropped"}, rank = id => ({labeller: 0, member: 1, lead: 2, "c-suite": 3})[S.me.people.find(p => p.id === id)?.tier] ?? -1;
const me = () => S.me.person.id;
// Whom I may give a task to: the C-suite anyone, a lead anyone below them, a member only themselves. The server checks this again.
const takers = () => S.me.people.filter(p => p.active !== false && (can("create_task_any") || p.id === me() && !!S.me.can.length || can("create_task_down") && rank(p.id) < S.me.clearance));
const ownerPick = (value, attrs) => pick([["unassigned", "Nobody yet"], ...takers().map(p => [p.id, p.id === me() ? p.name + " (me)" : p.name]), ...(value && value !== "unassigned" && !takers().some(p => p.id === value) ? [[value, person(value)]] : [])].filter(([v]) => v !== "unassigned" || can("create_task_any") || value === "unassigned"), value, attrs);
const runs = t => can("update_task_any") || can("update_task_down") && (t.owner === me() || t.created_by === me() || t.owner === "unassigned" || rank(t.owner) < S.me.clearance);
let seen = {who: "", project: ""};

// ---- board ----
export async function boardView() {
  const tasks = await api("GET", "tasks"), now = today(), worker = S.me.person.tier === "labeller";
  const board = h(".board"), overview = h(".small.mute", {"aria-live": "polite"}), blank = h("div");
  const who = pick([["", "Everyone"], [me(), "Only mine"], ...S.me.people.filter(p => p.id !== me() && tasks.some(t => t.owner === p.id)).map(p => [p.id, p.name])], seen.who, {"aria-label": "Whose tasks", style: "width:auto"});
  const proj = pick([["", "All projects"], ...S.me.projects], seen.project, {"aria-label": "Project", style: "width:auto"});
  const move = async (t, to) => {
    if (t.status === to) return;
    if (to === "unassigned") return save(t, {owner: "unassigned", status: "unassigned"});
    if (t.owner === "unassigned") return giveTo(t, to);
    return save(t, {status: to});
  };
  const save = async (t, d) => { try { Object.assign(t, await api("PATCH", "tasks/" + t.id, d)); } catch (e) { toast(e.message, {bad: true}); } draw(); };
  function giveTo(t, status) {
    const o = ownerPick(me()), d = dialog("Who takes this on?", h("p", {}, t.title), field("Owner", o), h(".row", {}, h("button.btn.go", {onclick: run(async () => { await save(t, {owner: o.value, status}); d.close(); })}, "Give it"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
  }
  function card(t) {
    const late = t.due && t.due < now && !["done", "dropped"].includes(t.status);
    const el = h(".t", {role: "button", tabindex: "0", draggable: true, onclick: () => S.openItem(t.id), onkeydown: e => { if (e.key === "Enter") S.openItem(t.id); }}, h("span", {}, t.title), h(".row", {}, face(t.owner, true), t.owner !== "unassigned" && h("span", {}, person(t.owner)), t.due && h("span.pill" + (late ? ".bad" : ""), {}, day(t.due)), t.project && h("span.pill", {}, t.project)), t.source?.meeting && h("small.mute", {}, "From a meeting"));
    el.addEventListener("dragstart", e => { e.dataTransfer.setData("text/plain", t.id); e.dataTransfer.effectAllowed = "move"; el.classList.add("drag"); });
    el.addEventListener("dragend", () => el.classList.remove("drag"));
    return el;
  }
  function draw() {
    seen = {who: who.value, project: proj.value};
    const show = tasks.filter(t => t.status !== "dropped" && (!who.value || t.owner === who.value) && (!proj.value || t.project === proj.value));
    overview.textContent = show.length && !worker ? `${show.filter(t => t.status !== "done").length} open · ${show.filter(t => t.source?.meeting).length} from meetings` : "";
    board.hidden = !show.length;
    blank.replaceChildren();
    if (!show.length) {
      const filtered = !!(who.value || proj.value);
      blank.append(empty(filtered ? "No action items match these filters." : worker ? "No tasks have been assigned to you yet." : "No action items are visible to you yet.",
        filtered ? h("button.btn", {onclick: () => { who.value = proj.value = ""; draw(); }}, "Clear filters")
          : can("add_meeting") && h("button.btn", {onclick: () => pasteNote()}, "Paste a meeting note")));
      return;
    }
    board.replaceChildren(...COLS.map(([id, name]) => {
      const mine = show.filter(t => t.status === id).sort((a, b) => id === "done" ? b.id.localeCompare(a.id) : (a.due || "9").localeCompare(b.due || "9")), cut = id === "done" ? mine.slice(0, 12) : mine;
      const col = h("section.col", {"aria-label": name, "data-status": id}, h("header", {}, name, h("span.mute", {}, mine.length)), cut.map(card), mine.length > cut.length && h("p.small.mute", {style: "padding:4px 6px"}, `${mine.length - cut.length} older ones are in Knowledge`));
      col.addEventListener("dragover", e => { if (e.dataTransfer.types.includes("text/plain")) { e.preventDefault(); col.classList.add("over"); } });
      col.addEventListener("dragleave", e => { if (!col.contains(e.relatedTarget)) col.classList.remove("over"); });
      col.addEventListener("drop", e => { e.preventDefault(); col.classList.remove("over"); const t = tasks.find(x => x.id === e.dataTransfer.getData("text/plain")); if (t) move(t, id); });
      return col;
    }));
  }
  who.onchange = proj.onchange = draw; draw();
  const title = h("input", {placeholder: "Add a task and press Enter", "aria-label": "New task", required: true}), owner = !worker && ownerPick(me(), {"aria-label": "Owner", style: "width:auto"}), due = h("input", {type: "date", "aria-label": "Due", style: "width:auto"});
  const add = !worker && h("form.row", {onsubmit: run(async () => { tasks.push(await api("POST", "tasks", {title: title.value, owner: owner.value, due: due.value || null, project: proj.value})); title.value = due.value = ""; draw(); title.focus(); })}, h(".grow", {style: "min-width:240px"}, title), owner, due, h("button.btn.go", {type: "submit"}, "Add"));
  return h(".page.wide", {}, head(worker ? "My tasks" : "Action items",
    worker ? "Open a task to change its status." : "Track assignments from meeting notes and tasks added by the team.",
    !worker && h(".row", {}, who, proj)), add, overview, blank, board);
}

export function openTask(it) {
  const t = it.raw, boss = runs(t), mine = t.owner === me();
  const title = h("textarea", {value: t.title, rows: "2", "aria-label": "Title", style: "min-height:68px;font-weight:600"}), status = pick(S.me.statuses.map(s => [s, NAMES[s]]), t.status), owner = ownerPick(t.owner), due = h("input", {type: "date", value: t.due || ""}), proj = projects(t.project), note = h("textarea", {placeholder: "Add a note", style: "min-height:60px"});
  const lvl = can("manage_people") && levels(t.access), topics = topicPick(t.topics);
  const save = run(async () => {
    const d = {}, put = (k, v, old) => { if (v !== old) d[k] = v; };
    put("status", status.value, t.status);
    if (note.value.trim()) d.notes = note.value.trim();
    if (boss) { put("title", title.value.trim(), t.title); put("owner", owner.value, t.owner); put("due", due.value || null, t.due || null); put("project", proj.value, t.project || ""); if (lvl) put("access", lvl.value, t.access); if (topics.values().join() !== (t.topics || []).join()) d.topics = topics.values(); }
    if (d.status && d.status !== "unassigned" && (d.owner || t.owner) === "unassigned") throw new Error("Choose an owner first");
    if (d.owner === "unassigned") d.status = "unassigned";
    if (Object.keys(d).length) { await api("PATCH", "tasks/" + t.id, d); toast("Saved"); }
    el.close(); S.refresh();
  });
  const el = sheet(boss ? "Task" : t.title, boss && title, h(".row", {style: "align-items:end"}, h(".grow", {}, field("Status", status)), boss && h(".grow", {}, field("Owner", owner))), boss && h(".row", {style: "align-items:end"}, h(".grow", {}, field("Due", due)), h(".grow", {}, field("Project", proj))),
    !boss && h("p.mute", {}, `${person(t.owner)}${t.due ? ", due " + day(t.due) : ""}`), boss && S.me.topics.length > 0 && h("div", {}, h("b.small", {}, "Topics"), topics), lvl && field("Who can see it", lvl),
    (boss || mine) && field("Note", note), (boss || mine) && h(".row", {}, h("button.btn.go", {onclick: save}, "Save"), can("delete") && h("button.btn.bad", {style: "margin-left:auto", onclick: () => sure("Delete this task?", t.title, "Delete", async () => { await api("DELETE", "tasks/" + t.id); S.refresh(); })}, "Delete")),
    it.body && h("div", {}, h("h3", {style: "margin-bottom:6px"}, "From the notes"), h(".doc", {}, md(it.body))), links(it), history(it));
}
export const links = it => it.links?.length > 0 && h("div", {}, h("h3", {style: "margin-bottom:6px"}, "Linked"), h(".list", {}, it.links.map(l => h("button", {onclick: () => S.openItem(l.id)}, h("span.grow", {}, l.title), h("span.small.mute", {}, l.kind)))));
const history = it => it.history?.length > 0 && h("details", {}, h("summary", {}, "History"), h(".list.small", {}, it.history.slice().reverse().map(x => h("div", {}, h("span.mute", {}, x.date), h("span.grow", {}, x.note || `${NAMES[x.from] || "New"} to ${NAMES[x.to] || x.to}`)))));

// ---- meetings ----
const meetingTabs = at => h(".tabs", {role: "tablist"}, [["", "Meetings"], ["notes", "Notes"], ...(can("brief") ? [["brief", "Pre-meeting brief"]] : [])]
  .map(([id, name]) => h("button" + (id === at ? ".on" : ""), {role: "tab", "aria-selected": String(id === at), onclick: () => S.go("meetings", id)}, name)));

// Quick notes: written by hand for the record, read by the whole team. The wiki's Notes shelf uses the same form and list.
export function noteForm(note, names, meetings) {
  const title = h("input", {value: note?.title || "", placeholder: "Left empty, the first line is used", maxlength: "90"}), text = h("textarea", {value: note?.text || "", style: "min-height:130px", maxlength: "5000"});
  const proj = pick([["", "Choose a project"], ...S.me.projects], note?.project || ""), tags = topicPick(note?.topics || []);
  const about = pick([["", "No particular meeting"], ...names.map(n => ["s:" + n, n + " (meeting)"]), ...meetings.filter(m => ["all", "staff"].includes(m.access)).slice(0, 40).map(m => ["m:" + m.id, `${m.title}, ${day(m.date) || "no date"}`])], note?.meeting ? "m:" + note.meeting : note?.series ? "s:" + note.series : "");
  const d = dialog(note ? "Change this note" : "Add a note", h("p.mute", {}, "For the record. Everyone on the team can read it."), field("Note", text), field("Title", title),
    h(".row", {style: "align-items:end"}, h(".grow", {}, field("Project", proj)), h(".grow", {}, field("About which meeting", about))),
    h("div", {}, h("b.small", {}, "Topic tags"), tags, h("small.mute", {}, "Choose up to three. With none chosen, they are picked from the words in the note.")),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => {
      const k = about.value.slice(0, 1), v = about.value.slice(2);
      await api(note ? "PATCH" : "POST", note ? "quick-notes/" + note.id : "quick-notes", {title: title.value, text: text.value, project: proj.value, topics: tags.values(), meeting: k === "m" ? v : "", series: k === "s" ? v : ""});
      d.close(); toast("Saved"); S.refresh();
    })}, "Save"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

export async function addNote() {
  const [{meeting_names}, meetings] = await Promise.all([api("GET", "quick-notes"), api("GET", "meetings")]);
  noteForm(null, meeting_names, meetings);
}

export function noteList(notes) {
  const q = h("input", {placeholder: "Filter by words, tag or person", "aria-label": "Filter notes"}), proj = pick([["", "All projects"], ...S.me.projects], "", {"aria-label": "Project", style: "width:auto"}), out = h("div");
  const draw = () => {
    const w = q.value.toLowerCase().split(/\s+/).filter(Boolean), hit = notes.filter(n => (!proj.value || n.project === proj.value) && w.every(x => [n.title, n.text, n.series, ...n.topics, person(n.author)].join(" ").toLowerCase().includes(x)));
    out.replaceChildren(...hit.slice(0, 200).map(n => h("button.item", {onclick: () => S.openItem(n.id)}, h("div", {}, h(".row", {}, h("b", {}, n.title), n.series && h("span.pill.act", {}, n.series)),
      h("p", {}, n.text.length > 180 ? n.text.slice(0, 177) + "..." : n.text), h("p.small", {}, `${person(n.author)}, ${day(n.date)}`)),
      h(".row", {}, h("span.pill", {}, n.project), n.topics.map(t => h("span.pill", {}, t))))));
    if (!hit.length) out.replaceChildren(empty(notes.length ? "No note matches that." : "No notes yet. Add one to keep something on record."));
  };
  q.oninput = proj.onchange = draw; draw();
  return h("div", {}, notes.length > 0 && h(".row", {style: "margin-bottom:8px"}, h(".grow", {}, q), proj), out);
}

async function notesTab() {
  const {notes} = await api("GET", "quick-notes");
  return h(".page", {}, head("Meetings", "Quick notes for the record. Written by hand, read by the whole team, filed by project and tag.",
    can("add_note") && h("button.btn.go", {onclick: run(addNote)}, "Add a note")), meetingTabs("notes"), noteList(notes));
}

// The short version the C-suite reads before a meeting. Every line is a filed item that can be opened.
let briefFor = "";
async function briefTab() {
  const {choices} = await api("GET", "pre-brief"), out = h("div");
  const which = pick([["", "Choose a meeting or project"], ...choices.map(c => [c.key, `${c.name} (${c.kind.toLowerCase()})`])], choices.some(c => c.key === briefFor) ? briefFor : "", {"aria-label": "Meeting or project", style: "width:auto"});
  const rows = (title, items) => items.length > 0 && h("section", {}, h("h3", {}, title), h("div", {}, items.map(r => h(r.id.startsWith("G-") ? ".item" : "button.item", r.id.startsWith("G-") ? {} : {onclick: () => S.openItem(r.id)},
    h("div", {}, h("b", {}, r.title), r.note && h("p.small", {}, r.note)), h(".row", {}, (r.why || []).map(w => h("span.pill" + (w === "no owner" ? ".warn" : ".bad"), {}, w)), h("span.small.mute.mono", {}, r.id))))));
  const draw = run(async () => {
    briefFor = which.value;
    if (!briefFor) return out.replaceChildren(empty(choices.length ? "Choose what the meeting is about." : "Nothing to brief on yet. File a meeting note, a task or a quick note first."));
    const b = await api("GET", "pre-brief?key=" + encodeURIComponent(briefFor));
    out.replaceChildren(h(".stack", {},
      h(".row", {}, h("h2.grow", {}, b.name), h("button.btn", {onclick: () => copy(b.text)}, "Copy the brief")),
      h("section", {}, h("h3", {}, "In short"), h("p", {}, b.short.join(" "))),
      rows("Needs attention", b.attention), rows("Other open action items", b.open), b.more_open > 0 && h("p.small.mute", {}, `${b.more_open} more on the board.`),
      b.last && h("section", {}, h("h3", {}, "Last meeting"), h("button.item", {onclick: () => S.openItem(b.last.id)}, h("div", {}, h("b", {}, b.last.title), h("p.small", {}, day(b.last.date) || "No date")), h("span.small.mute.mono", {}, b.last.id)),
        b.last.summary && h("p", {}, b.last.summary), b.last.still_open.length > 0 && h("ul", {}, b.last.still_open.map(x => h("li", {}, x)))),
      rows("Waiting to be confirmed", b.drafts), rows("Decisions in force", b.decisions), rows("Quick notes", b.notes), rows("Not yet filed (gaps)", b.gaps)));
  });
  which.onchange = draw; draw();
  return h(".page", {}, head("Meetings", "A one-screen summary made from what is filed right now. No AI writes it."), meetingTabs("brief"), h(".row", {}, which), out);
}

export async function meetingsView(tab = "") {
  if (tab === "notes") return notesTab();
  if (tab === "brief" && can("brief")) return briefTab();
  const all = await api("GET", "meetings"), q = h("input", {placeholder: "Filter by title, person or project", "aria-label": "Filter"}), out = h("div");
  const draw = () => {
    const w = q.value.toLowerCase().split(/\s+/).filter(Boolean), hit = all.filter(m => { const s = [m.series, m.title, m.project, m.date, ...(m.topics || []), ...(m.attendees || []).map(person)].join(" ").toLowerCase(); return w.every(x => s.includes(x)); });
    out.replaceChildren(...hit.slice(0, 200).map(m => h("button.item", {onclick: () => S.openItem(m.id)}, h("div", {}, h(".row", {}, h("b", {}, m.title), m.series && h("span.pill.act", {}, m.series)), h("p", {}, [day(m.date) || "No date", (m.attendees || []).map(person).join(", ")].filter(Boolean).join(". "))),
      h(".row.small.mute", {}, m.tasks_extracted?.length > 0 && many(m.tasks_extracted.length, "task"), m.decisions_drafted?.length > 0 && h("span.pill", {}, many(m.decisions_drafted.length, "decision"))))));
    if (!hit.length) out.replaceChildren(empty(all.length ? "No meeting matches that." : "No meetings yet. Paste a Gemini note, drop the file, or connect the folder they are saved in."));
  };
  q.oninput = draw; draw();
  const mf = await api("GET", "meeting-folders").catch(() => null);
  return h(".page", {}, head("Meetings", "Every note the agent has read, with the tasks and decisions it found.", can("add_meeting") && h(".row", {}, h("button.btn.go", {onclick: () => pasteNote()}, "Paste meeting notes"), h("button.btn", {onclick: () => S.go("data")}, "Add files or a folder"))), meetingTabs(""), mf && meetingFolders(mf), all.length > 6 && q, out);
}

// One Drive folder per meeting, set up by the C-suite after Google Drive is connected. Notes in it are filed under that meeting's name.
function meetingFolders(mf) {
  if (!mf.can_set_up && !mf.folders.length) return null;
  const again = () => S.refresh();
  const add = () => {
    const name = h("input", {placeholder: "Iris", list: "meeting-names"}), folder = h("input", {placeholder: "https://drive.google.com/drive/folders/...", spellcheck: "false"}), lvl = levels("staff");
    const d = dialog("Add a meeting folder", h("p.mute", {}, `The folder on Google Drive where this meeting's notes are saved. ${mf.email} must be able to open it${mf.mode === "key" ? ", so share it with that address as Viewer" : ""}.`),
      field("Meeting name", name), h("datalist", {id: "meeting-names"}, S.me.projects.map(p => h("option", {value: p[0].toUpperCase() + p.slice(1)}))),
      field("Folder link", folder, "Open the folder in Drive and copy the address. A path such as Meetings/Iris also works."), field("Who can see its meetings and tasks", lvl),
      h(".row", {}, h("button.btn.go", {onclick: run(async () => {
        const r = await api("POST", "meeting-folders", {name: name.value, folder: folder.value, access: lvl.value});
        d.close(); toast(r.problem ? "Added, but: " + r.problem : `${r.name}: ${many(r.notes, "meeting note")} found`, {bad: !!r.problem}); again();
      })}, "Add"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
  };
  return h("section", {}, h(".row", {style: "margin-bottom:8px"}, h("h2.grow", {}, "Meeting folders"), mf.can_set_up && mf.ready && h("button.btn", {onclick: add}, "Add a meeting folder")),
    !mf.ready && h("p.mute", {}, "Connect Google Drive once, then add one folder for each meeting. ", h("button.link", {onclick: () => S.go("data")}, "Set up Google Drive")),
    mf.ready && !mf.folders.length && h("p.mute", {}, "One Drive folder per meeting, such as Iris or Bhumi. Its notes are filed under that name and kept apart."),
    mf.folders.length > 0 && h("div", {}, mf.folders.map(f => h(".item", {}, h("div", {}, h(".row", {}, h("b", {}, f.name), h("span.pill", {}, S.me.levels[f.access]), f.problem && h("span.pill.bad", {}, f.problem)),
      h("p", {}, `Drive folder “${f.folder_name}”. ${many(f.notes || 0, "meeting note")}` + (f.skipped ? `, ${many(f.skipped, "file")} left alone (not a meeting note)` : "") + (f.checked ? `. Checked ${ago(f.checked)}.` : "."))),
      h(".row", {}, can("add_meeting") && h("button.btn.small", {onclick: run(async () => { const r = await api("POST", `meeting-folders/${f.id}/check`, {}); toast(r.problem || `${r.name}: ${many(r.notes, "meeting note")}`, {bad: !!r.problem}); again(); })}, "Check now"),
        mf.can_set_up && h("button.btn.small", {onclick: () => sure(`Remove the ${f.name} folder?`, "The agent stops reading it. Meetings and tasks already filed stay, and nothing on Drive changes.", "Remove", async () => { await api("DELETE", "meeting-folders/" + f.id); again(); })}, "Remove"))))));
}

// ---- decisions ----
const SECTIONS = [["decision", "What was decided"], ["reasons", "Why"], ["rejected", "What was turned down"], ["context", "Background"], ["revisit_if", "Look at it again if"]];
const part = (body, label) => { const v = (body.match(new RegExp(`\\*\\*${label}\\.\\*\\* ([\\s\\S]*?)(?=\\n\\*\\*[A-Z][^*]*\\.\\*\\* |$)`)) || [])[1]?.trim() || ""; return v === "not recorded" ? "" : v; };

export function decisionForm(d, {title, go, send}) {
  const body = d.body || "", val = {decision: part(body, "Decision") || d.decision, reasons: part(body, "Reasons") || d.reasons, rejected: part(body, "Rejected alternatives"), context: part(body, "Context"), revisit_if: part(body, "Revisit if")};
  const name = h("input", {value: d.title || ""}), by = h("input", {value: d.decided_by === "team" ? "" : person2(d.decided_by), placeholder: S.me.person.name, list: "people-names"}), proj = projects(d.project === "company" ? "" : d.project), tags = topicPick(d.tags || []), lvl = levels(d.access || "staff");
  const areas = SECTIONS.map(([k, label]) => [k, h("textarea", {value: val[k] || "", style: k === "decision" || k === "reasons" ? "" : "min-height:44px"}), label]);
  const el = dialog(title, field("Title", name), ...areas.slice(0, 2).map(([, a, l]) => field(l, a)), h("div", {}, h("b.small", {}, "Topics, at least one"), tags),
    h(".row", {style: "align-items:end"}, h(".grow", {}, field("Decided by", by)), h(".grow", {}, field("Project", proj)), h(".grow", {}, field("Who can see it", lvl))), h("datalist", {id: "people-names"}, S.me.people.map(p => h("option", {value: p.name}))),
    h("details", {}, h("summary", {}, "More detail"), h(".stack", {style: "margin-top:12px"}, areas.slice(2).map(([, a, l]) => field(l, a)))),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => {
      if (!tags.values().length) throw new Error("Choose at least one topic, so this can be found later");
      await send({title: name.value.trim(), decided_by: by.value.trim(), project: proj.value, tags: tags.values(), access: lvl.value, ...Object.fromEntries(areas.map(([k, a]) => [k, a.value.trim()]))}); el.close(); S.refresh();
    })}, go), h("button.btn", {onclick: () => el.close()}, "Cancel")));
}
const person2 = id => id ? person(id) : "";
export const confirmDraft = d => decisionForm(d, {title: "Confirm this decision", go: "Confirm", send: async x => { const r = await api("POST", `decisions/${d.id}/confirm`, x); toast(`Recorded as ${r.id}`); }});
export const replaceDecision = d => decisionForm({...d, title: "", decision: "", reasons: "", body: ""}, {title: `Replace ${d.id}`, go: "Replace", send: async x => { const r = await api("POST", `decisions/${d.id}/replace`, x); toast(`${r.id} replaces ${d.id}`); }});
const record = () => decisionForm({decided_by: me()}, {title: "Record a decision", go: "Save", send: async x => {
  x.decided_by ||= S.me.person.name;
  const d = await api("POST", "decisions", {...x, source: "added by hand"});
  if (S.me.person.tier === "c-suite" || [me(), S.me.person.name].includes(x.decided_by)) { const r = await api("POST", `decisions/${d.id}/confirm`, {}); toast(`Recorded as ${r.id}`); } else toast("Saved as a draft. The person who decided confirms it.");
}});

export async function decisionsView() {
  const {decisions, drafts} = await api("GET", "decisions"), q = h("input", {placeholder: "Filter by words, topic or person", "aria-label": "Filter"}), out = h("div"), mine = drafts.filter(d => d.mine), rest = drafts.filter(d => !d.mine);
  const draw = () => {
    const w = q.value.toLowerCase().split(/\s+/).filter(Boolean), hit = decisions.filter(d => { const s = [d.id, d.title, d.decision, d.reasons, d.project, person2(d.decided_by), ...d.tags].join(" ").toLowerCase(); return w.every(x => s.includes(x)); });
    out.replaceChildren(...hit.map(d => h("button.item", {onclick: () => S.openItem(d.id)}, h("div", {}, h(".row", {}, h("b", {}, d.title), !d.status.startsWith("active") && h("span.pill", {}, d.status)), h("p", {}, `${d.id}. ${day(d.date)}, ${person2(d.decided_by) || "unknown"}. ${d.tags.join(", ")}`)), h("span.small.mute", {}, d.project))));
    if (!hit.length) out.replaceChildren(empty(decisions.length ? "No decision matches that." : "No confirmed decisions yet."));
  };
  q.oninput = draw; draw();
  const draft = d => h(".item", {}, h("button", {onclick: () => S.openItem(d.id)}, h("b", {}, d.title), h("p", {}, [day(d.date), d.decided_by && person2(d.decided_by), d.source].filter(Boolean).join(". "))), d.mine ? h("button.btn.go.small", {onclick: () => confirmDraft(d)}, "Check and confirm") : h("span.small.mute", {}, "waiting for " + (person2(d.decided_by) || "the C-suite")));
  return h(".page", {}, head("Decisions", "What was decided, why, and by whom. A confirmed decision is never edited, only replaced.", S.me.clearance > 0 && h("button.btn", {onclick: record}, "Record a decision")),
    mine.length > 0 && h("section", {}, h("h2", {style: "margin-bottom:10px"}, "Waiting for you"), mine.map(draft)), rest.length > 0 && h("section", {}, h("h2", {style: "margin-bottom:10px"}, "Waiting for others"), rest.map(draft)),
    h("section", {}, h("h2", {style: "margin-bottom:10px"}, "Register"), decisions.length > 6 && q, out));
}
