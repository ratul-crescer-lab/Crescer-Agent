// Board, meetings and decisions.
import {S, h, icon, api, toast, run, copy, dialog, sheet, sure, field, pick, levels, projects, topicPick, can, person, face, ago, day, today, many, empty, md, inRange, rangePick} from "./lib.js";
import {head} from "./data.js";
import {pasteNote} from "./chat.js";
import {addNote, noteList} from "./notes.js";
import {ingestButton} from "./projects.js";

const COLS = [["unassigned", "No owner"], ["open", "To do"], ["in-progress", "In progress"], ["blocked", "Blocked"], ["done", "Done"]];
const NAMES = {...Object.fromEntries(COLS), dropped: "Dropped"}, rank = id => ({labeller: 0, member: 1, lead: 2, "c-suite": 3})[S.me.people.find(p => p.id === id)?.tier] ?? -1;
const me = () => S.me.person.id;
// Whom I may give a task to: the C-suite anyone, a lead anyone below them, a member only themselves. The server checks this again.
const takers = () => S.me.people.filter(p => p.active !== false && (can("create_task_any") || p.id === me() && !!S.me.can.length || can("create_task_down") && rank(p.id) < S.me.clearance));
const ownerPick = (value, attrs) => pick([["unassigned", "Nobody yet"], ...takers().map(p => [p.id, p.id === me() ? p.name + " (me)" : p.name]), ...(value && value !== "unassigned" && !takers().some(p => p.id === value) ? [[value, person(value)]] : [])].filter(([v]) => v !== "unassigned" || can("create_task_any") || value === "unassigned"), value, attrs);
const runs = t => can("update_task_any") || can("update_task_down") && (t.owner === me() || t.created_by === me() || t.owner === "unassigned" || rank(t.owner) < S.me.clearance);
let seen = {who: "", project: ""};

// ---- board ----
// A task is as recent as the last meeting or change that touched it.
const touched = t => (t.history || []).map(x => x.date || "").sort().at(-1) || "";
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
    const all = tasks.filter(t => t.status !== "dropped" && (!who.value || t.owner === who.value) && (!proj.value || t.project === proj.value));
    const show = all.filter(t => inRange(touched(t), t.due)), older = all.length - show.length;
    overview.textContent = [show.length && !worker && `${show.filter(t => t.status !== "done").length} open`, show.length && !worker && `${show.filter(t => t.source?.meeting).length} from meetings`,
      older && `${older.toLocaleString()} outside this period`].filter(Boolean).join(" · ");
    board.hidden = !show.length;
    blank.replaceChildren();
    if (!show.length) {
      const filtered = !!(who.value || proj.value);
      blank.append(empty(older ? "No action items in this period. Choose a longer one to see older items." : filtered ? "No action items match these filters." : worker ? "No tasks have been assigned to you yet." : "No action items are visible to you yet.",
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
    h(".row", {}, !worker && [who, proj])), add, h(".row", {}, rangePick(S.refresh), overview), blank, board);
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
  // What the task is comes first: its description, or else the sentence it was taken from. Notes people added follow that sentence.
  const [first = "", ...added] = (t.quote || "").split(/\n\s*\n/), quoted = first.startsWith("Source quote:");
  let about = t.description || (quoted ? first.slice(13).trim().replace(/^\[[^\]]*\]\s*/, "") : "");
  if (about.startsWith(t.title + ":")) about = about.slice(t.title.length + 1).trim();
  const written = (quoted ? added : [first, ...added]).join("\n\n").trim();
  const from = it.links?.find(l => l.id === t.source?.meeting), others = it.links?.filter(l => l !== from) || [];
  // Pyramid order: what to do, then where it belongs, then the discussion it came from, quoted from the note and folded away.
  const ctx = it.context, where = [t.project && h("span.pill", {}, t.project), from && h("span", {}, "From ", h("button.link", {type: "button", onclick: () => S.openItem(from.id)}, from.title))];
  const el = sheet(boss ? "Task" : t.title, boss && title,
    about && about.replace(/\.$/, "") !== t.title.replace(/\.$/, "") && h("p", {}, about),
    (t.project || from) && h(".row.small.mute", {}, where),
    ctx && h(".context", {}, h("b.small", {}, "Background: " + ctx.topic), h("p.small", {}, ctx.lead),
      ctx.text.length > ctx.lead.length + 3 && h("details", {}, h("summary.small", {}, "Read the whole discussion"), h("p.small", {}, ctx.text)),
      ctx.stamps?.length > 0 && from && whatWasSaid(from.id, ctx.stamps)),
    boss && h(".row", {style: "align-items:end"}, [["Status", status], ["Owner", owner], ["Due", due]].map(([l, i]) => h(".grow", {style: "min-width:140px"}, field(l, i)))),
    !boss && field("Status", status), !boss && h("p.mute", {}, t.owner !== "unassigned" ? h("button.link", {type: "button", onclick: () => S.profile(t.owner)}, person(t.owner)) : person(t.owner), t.due ? ", due " + day(t.due) : ""),
    written && h("div", {}, h("b.small", {}, "Notes"), h(".doc", {}, md(written))),
    (boss || mine) && h(".row", {}, h("button.btn.go", {onclick: save}, "Save"), can("delete") && h("button.btn.bad", {style: "margin-left:auto", onclick: () => sure("Delete this task?", t.title, "Delete", async () => { await api("DELETE", "tasks/" + t.id); S.refresh(); })}, "Delete")),
    (boss || mine || others.length > 0 || it.history?.length > 0) && h("details", {}, h("summary", {}, "More details"), h(".stack", {style: "margin-top:12px"},
      boss && field("Project", proj), boss && S.me.topics.length > 0 && h("div", {}, h("b.small", {}, "Topics"), topics), lvl && field("Who can see it", lvl),
      (boss || mine) && field("Add a note", note, "Press Save to keep it."), links({links: others}), history(it))));
}
// The minutes of the transcript a paragraph points to, fetched only when asked for.
export function whatWasSaid(mid, stamps) {
  const out = h(".said"), button = h("button.link.small", {type: "button", onclick: run(async () => {
    const parts = await api("GET", `meetings/${mid}/said?at=${stamps.join(",")}`);
    out.replaceChildren(...(parts.length ? parts.map(x => h("div", {}, h("span.small.mute.mono", {}, x.at), h("p.small", {style: "white-space:pre-line"}, x.text))) : [h("p.small.mute", {}, "There is no transcript for this part.")]));
    button.hidden = true;
  })}, "Show what was said");
  return h("div", {}, button, out);
}
export const links = it => it.links?.length > 0 && h("div", {}, h("h3", {style: "margin-bottom:6px"}, "Linked"), h(".list", {}, it.links.map(l => h("button", {onclick: () => S.openItem(l.id)}, h("span.grow", {}, l.title), h("span.small.mute", {}, l.kind)))));
const history = it => it.history?.length > 0 && h("details", {}, h("summary", {}, "History"), h(".list.small", {}, it.history.slice().reverse().map(x => h("div", {}, h("span.mute", {}, x.date), h("span.grow", {}, x.note || `${NAMES[x.from] || "New"} to ${NAMES[x.to] || x.to}`)))));

// ---- meetings ----
const meetingTabs = at => h(".tabs", {role: "tablist"}, [["", "Meetings"], ["notes", "Notes"], ...(can("brief") ? [["brief", "Pre-meeting brief"]] : [])]
  .map(([id, name]) => h("button" + (id === at ? ".on" : ""), {role: "tab", "aria-selected": String(id === at), onclick: () => S.go("meetings", id)}, name)));

async function notesTab() {
  const {notes} = await api("GET", "quick-notes");
  return h(".page", {}, head("Meetings", "Quick notes for the record. Written by hand, read by the whole team, filed by project and tag.",
    can("add_note") && h("button.btn.go", {onclick: run(() => addNote({meeting: true}))}, "Add a note")), meetingTabs("notes"), noteList(notes));
}

// The short version the C-suite reads before a meeting. Every line is a filed item that can be opened.
let briefFor = "", meetingName = "";
async function briefTab() {
  const {choices} = await api("GET", "pre-brief"), out = h("div");
  const which = pick([["", "Choose a meeting or project"], ...choices.map(c => [c.key, `${c.name} (${c.kind.toLowerCase()})`])], choices.some(c => c.key === briefFor) ? briefFor : "", {"aria-label": "Meeting or project", style: "width:auto"});
  const rows = (title, items) => items.length > 0 && h("section", {}, title && h("h3", {}, title), h("div", {}, items.map(r => h(r.id.startsWith("G-") ? ".item" : "button.item", r.id.startsWith("G-") ? {} : {onclick: () => S.openItem(r.id)},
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
      b.before && h("section", {}, h("h3", {}, "The meeting before"), h("button.item", {onclick: () => S.openItem(b.before.id)}, h("div", {}, h("b", {}, b.before.title), h("p.small", {}, day(b.before.date) || "No date")), h("span.small.mute.mono", {}, b.before.id)),
        b.before.summary && h("p.small", {}, b.before.summary)),
      rows("Waiting to be confirmed", b.drafts), rows("Decisions in force", b.decisions), rows("Quick notes", b.notes), rows("Not yet filed (gaps)", b.gaps),
      b.uncleared.length > 0 && h("details.uncleared", {}, h("summary", {}, h("b", {}, `Uncleared tasks (${b.uncleared.length})`), h("span.small.mute", {}, " from earlier meetings: not finished, overdue or undecided. Open one to update it.")),
        rows("", b.uncleared))));
  });
  which.onchange = draw; draw();
  return h(".page", {}, head("Meetings", "A one-screen summary made from what is filed right now. No AI writes it."), meetingTabs("brief"), h(".row", {}, which), out);
}

export async function meetingsView(tab = "") {
  if (tab === "notes") return notesTab();
  if (tab === "brief" && can("brief")) return briefTab();
  // One list per meeting (Iris Sync, Bhumi Standup), newest first, within the same period as Action items. Rows say only what is still open.
  const all = await api("GET", "meetings"), q = h("input", {placeholder: "Filter by title, person or project", "aria-label": "Filter"}), out = h("div"), chips = h(".row.chips");
  const counts = {}; all.forEach(m => counts[m.name] = (counts[m.name] || 0) + 1);
  // A meeting held once gets no button of its own: those go under "Other", so the row stays short.
  const names = Object.keys(counts).filter(n => counts[n] > 1).sort((x, y) => counts[y] - counts[x] || x.localeCompare(y)), oneOff = all.filter(m => counts[m.name] === 1).length;
  const OTHER = "\u0000other", inGroup = m => !meetingName || (meetingName === OTHER ? counts[m.name] === 1 : m.name === meetingName);
  if (meetingName && meetingName !== OTHER && !names.includes(meetingName)) meetingName = "";
  const draw = () => {
    chips.replaceChildren(...[["", "All", all.length], ...names.map(n => [n, n, counts[n]]), ...(oneOff && names.length ? [[OTHER, "Other", oneOff]] : [])].map(([v, label, n]) =>
      h("button.btn.small" + (v === meetingName ? ".on" : ""), {"aria-pressed": String(v === meetingName), onclick: () => { meetingName = v; draw(); }}, label, h("span.mute", {}, " " + n))));
    const w = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const text = m => [m.name, m.title, m.project, m.date, ...(m.topics || []), ...(m.attendees || []).map(person)].join(" ").toLowerCase();
    const mine = all.filter(m => inGroup(m) && w.every(x => text(m).includes(x)));
    const hit = mine.filter(m => inRange(m.date)), older = mine.length - hit.length;
    out.replaceChildren(...hit.slice(0, 200).map(m => h("button.item.meeting", {onclick: () => S.openItem(m.id), title: m.title},
      h("div", {}, h(".row", {}, h("b", {}, m.name), h("span.mute", {}, day(m.date) || "No date"), m.project && h("span.pill", {}, m.project)),
        h(".row.faces", {}, (m.attendees || []).slice(0, 8).map(a => face(a, true)), (m.attendees || []).length > 8 && h("span.small.mute", {}, "+" + ((m.attendees || []).length - 8)))),
      h(".row.small", {}, m.open_tasks > 0 && h("span.pill.warn", {}, `${m.open_tasks} open`), m.waiting_decisions > 0 && h("span.pill", {}, `${m.waiting_decisions} to confirm`),
        !m.open_tasks && !m.waiting_decisions && h("span.mute", {}, "Nothing open")))),
      ...(older > 0 ? [h("p.small.mute", {}, `${many(older, "older meeting")} outside this period.`)] : []));
    if (!hit.length) out.replaceChildren(empty(older ? "No meetings in this period. Choose a longer one to see older meetings." : all.length ? "No meeting matches that." : "No meetings yet. Paste a Gemini note, drop the file, or connect the folder they are saved in."));
  };
  q.oninput = draw; draw();
  const mf = await api("GET", "meeting-folders").catch(() => null);
  return h(".page", {}, head("Meetings", "Every note the agent has read, with what is still open.", can("add_meeting") && h(".row", {}, h("button.btn.go", {onclick: () => pasteNote()}, "Paste meeting notes"), h("button.btn", {onclick: () => S.go("data")}, "Add files or a folder"))), meetingTabs(""),
    ingestButton(() => S.refresh()), names.length > 0 && chips, h(".row", {}, rangePick(S.refresh), all.length > 6 && h(".grow", {}, q)), out, mf && meetingFolders(mf));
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
