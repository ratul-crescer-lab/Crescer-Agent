// Notes written by hand for the record: quick notes about a meeting and running notes about a project. One form, one list, read by the whole team.
import {S, h, api, toast, run, dialog, field, pick, topicPick, day, empty, person} from "./lib.js";

// {meeting: false} leaves out the "about which meeting" choice: the running-notes form on Add data and the wiki. A note that already names a meeting keeps it.
export function noteForm(note, names, meetings, subs = {}, {meeting = true} = {}) {
  const title = h("input", {value: note?.title || "", placeholder: "Left empty, the first line is used", maxlength: "90"}), text = h("textarea", {value: note?.text || "", style: "min-height:130px", maxlength: "5000"});
  const proj = pick([["", "Choose a project"], ...S.me.projects], note?.project || ""), tags = topicPick(note?.topics || []);
  const sub = h("input", {value: note?.subproject || "", placeholder: "Optional, for example Sensors", maxlength: "60", list: "sub-projects"}), known = h("datalist", {id: "sub-projects"});
  const offer = () => known.replaceChildren(...(subs[proj.value] || []).map(s => h("option", {value: s}))); proj.onchange = offer; offer();
  const withMeeting = meeting || !!(note?.meeting || note?.series);
  const about = withMeeting && pick([["", "No particular meeting"], ...names.map(n => ["s:" + n, n + " (meeting)"]), ...meetings.filter(m => ["all", "staff"].includes(m.access)).slice(0, 40).map(m => ["m:" + m.id, `${m.title}, ${day(m.date) || "no date"}`])], note?.meeting ? "m:" + note.meeting : note?.series ? "s:" + note.series : "");
  const d = dialog(note ? "Change this note" : meeting ? "Add a note" : "Add running notes", h("p.mute", {}, "For the record. Everyone on the team can read it, in the wiki under Notes."), field("Note", text), field("Title", title),
    h(".row", {style: "align-items:end"}, h(".grow", {}, field("Project", proj)), h(".grow", {}, field("Sub-project", sub), known)), about && field("About which meeting", about),
    h("div", {}, h("b.small", {}, "Topic tags"), tags, h("small.mute", {}, "Optional, up to three. With none chosen, they are picked from the words in the note when they match.")),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => {
      const k = about ? about.value.slice(0, 1) : "", v = about ? about.value.slice(2) : "";
      await api(note ? "PATCH" : "POST", note ? "quick-notes/" + note.id : "quick-notes", {title: title.value, text: text.value, project: proj.value, subproject: sub.value, topics: tags.values(), ...(about && {meeting: k === "m" ? v : "", series: k === "s" ? v : ""})});
      d.close(); toast("Saved"); S.refresh();
    })}, "Save"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

export async function addNote(opts) {
  const [{meeting_names, subprojects}, meetings] = await Promise.all([api("GET", "quick-notes"), opts?.meeting === false ? [] : api("GET", "meetings")]);
  noteForm(null, meeting_names, meetings, subprojects, opts);
}

export async function editNote(raw) {
  const [{meeting_names, subprojects}, meetings] = await Promise.all([api("GET", "quick-notes"), api("GET", "meetings")]);
  noteForm(raw, meeting_names, meetings, subprojects);
}

export function noteList(notes) {
  const q = h("input", {placeholder: "Filter by words, tag, sub-project or person", "aria-label": "Filter notes"}), proj = pick([["", "All projects"], ...S.me.projects], "", {"aria-label": "Project", style: "width:auto"}), out = h("div");
  const draw = () => {
    const w = q.value.toLowerCase().split(/\s+/).filter(Boolean), hit = notes.filter(n => (!proj.value || n.project === proj.value) && w.every(x => [n.title, n.text, n.series, n.subproject, ...n.topics, person(n.author)].join(" ").toLowerCase().includes(x)));
    out.replaceChildren(...hit.slice(0, 200).map(n => h("button.item", {onclick: () => S.openItem(n.id)}, h("div", {}, h(".row", {}, h("b", {}, n.title), n.series && h("span.pill.act", {}, n.series)),
      h("p", {}, n.text.length > 180 ? n.text.slice(0, 177) + "..." : n.text), h("p.small", {}, `${person(n.author)}, ${day(n.date)}`)),
      h(".row", {}, h("span.pill", {}, n.subproject ? `${n.project} / ${n.subproject}` : n.project), n.topics.map(t => h("span.pill", {}, t))))));
    if (!hit.length) out.replaceChildren(empty(notes.length ? "No note matches that." : "No notes yet. Add one to keep something on record."));
  };
  q.oninput = proj.onchange = draw; draw();
  return h("div", {}, notes.length > 0 && h(".row", {style: "margin-bottom:8px"}, h(".grow", {}, q), proj), out);
}
