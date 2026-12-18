// Knowledge: find anything, browse by topic, see how things connect, and the side sheet that opens any item.
import {S, h, svg, api, enc, toast, run, copy, dialog, sheet, sure, field, pick, levels, topicPick, can, person, day, many, empty, md} from "./lib.js";
import {head} from "./data.js";
import {openTask, links, confirmDraft, replaceDecision, whatWasSaid} from "./work.js";
import {editNote} from "./notes.js";
import {mapLabels, placeNodes} from "./map-layout.js";

const KIND = {card: "Document", meeting: "Meeting", task: "Task", decision: "Decision", "draft decision": "Draft decision", file: "File", note: "Note", problem: "Problem", method: "Method", tool: "Tool", client: "Client", project: "Project"};

// ---- any item, opened at the side ----
export async function openItem(id) {
  const it = await api("GET", "item/" + enc(id));
  if (it.kind === "task") return openTask(it);
  const raw = it.raw || {}, mine = raw.owner === S.me.person.id || raw.added_by === S.me.person.id, web = [it.link, it.where].find(u => /^https?:\/\//.test(u || "")), acts = [];
  if (web) acts.push(h("a.btn.go", {href: web, target: "_blank", rel: "noopener noreferrer", style: "text-decoration:none"}, "Open the original"));
  else if (it.file) acts.push(h("button.btn.go", {onclick: run(() => download(it.id))}, "Download the original"));
  if (it.kind === "draft decision") { const d = (await api("GET", "decisions")).drafts.find(d => d.id === it.id); if (d?.mine) acts.unshift(h("button.btn.go", {onclick: () => confirmDraft(d)}, "Check and confirm")); }
  if (it.kind === "decision" && it.facts[0][1].startsWith("active")) {
    const d = (await api("GET", "decisions")).decisions.find(d => d.id === it.id), who = S.me.person;
    if (d && (who.tier === "c-suite" || [who.id, who.name].includes(d.decided_by))) acts.push(h("button.btn", {onclick: () => replaceDecision(d)}, "Replace"));
  }
  if (S.me.clearance) acts.push(h("button.btn", {onclick: () => ask(it)}, "Ask about this"));
  if (it.where && !web) acts.push(h("button.btn", {onclick: () => copy(it.where)}, "Copy its location"));
  if (it.kind === "card" && (mine || can("manage_bots"))) acts.push(h("button.btn", {onclick: () => editCard(raw)}, "Change"));
  if (it.kind === "note" && raw.mine) acts.push(h("button.btn", {onclick: run(() => editNote(raw))}, "Change"), h("button.btn.bad", {onclick: () => sure("Delete this note?", it.title, "Delete", async () => { await api("DELETE", "quick-notes/" + it.id); S.refresh(); })}, "Delete"));
  const text = it.text?.trim(), body = (it.body || "").trim(), long = text && it.kind !== "file";
  sheet(it.title, h(".row", {}, h("span.pill", {}, KIND[it.kind] || it.kind), it.access && h("span.pill", {}, S.me.levels[it.access] || it.access), h("span.small.mute.mono", {}, it.id.includes(":") ? "" : it.id)),
    h(".row", {}, acts), h("dl.facts", {}, it.facts.filter(f => f[1]).flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])), it.note && h("p.mute", {}, it.note.charAt(0).toUpperCase() + it.note.slice(1)),
    body && !(long && /How it starts/.test(body)) && h(".doc", {}, md(body)), discussed(it.discussed, it.id), long && h("div", {}, h("h3", {style: "margin-bottom:6px"}, "What it says"), h(".doc", {}, md(text))), links(it));
}

// A meeting's Details, one line per topic: the opening sentence shows, the rest opens on request. Quoted from the note.
const discussed = (list, mid) => list?.length > 0 && h("section", {}, h("h3", {style: "margin-bottom:6px"}, "What was discussed"),
  list.map(d => h("details.topic", {}, h("summary", {}, h("b", {}, d.topic), h("span.small", {}, " " + d.lead)), d.text.length > d.lead.length + 3 && h("p.small", {}, d.text), d.stamps?.length > 0 && whatWasSaid(mid, d.stamps))));

async function download(id) {
  const r = await fetch("/api/file/" + enc(id), {headers: {"X-Key": S.key}});
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "It could not be downloaded");
  const name = decodeURIComponent((r.headers.get("Content-Disposition") || "").split("''")[1] || "file"), a = h("a", {href: URL.createObjectURL(await r.blob()), download: name});
  a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60000);
}

async function ask(it) {
  await S.go("home");
  const t = document.querySelector(".box textarea"); if (!t) return;
  t.value = `${it.title} [${it.id}]: `; t.focus(); t.dispatchEvent(new Event("input"));
}

function editCard(c) {
  const title = h("input", {value: c.title}), sum = h("textarea", {value: c.summary || ""}), lvl = levels(c.access), tags = topicPick(c.topics || []), owner = pick(S.me.people.map(p => [p.id, p.name]), c.owner);
  const d = dialog("Change this card", field("Title", title), field("Summary", sum), h("div", {}, h("b.small", {}, "Topics"), tags), h(".row", {style: "align-items:end"}, h(".grow", {}, field("Owner", owner)), h(".grow", {}, field("Who can see it", lvl))),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("PATCH", "cards/" + c.id, {title: title.value.trim(), summary: sum.value.trim(), access: lvl.value, topics: tags.values(), owner: owner.value}); d.close(); toast("Saved"); S.refresh(); })}, "Save"), h("button.btn", {onclick: () => d.close()}, "Cancel"),
      can("delete") && h("button.btn.bad", {style: "margin-left:auto", onclick: () => sure("Remove this card?", "The agent forgets it. The original file is not touched.", "Remove", async () => { await api("DELETE", "cards/" + c.id); S.refresh(); })}, "Remove")));
}

function addCard() {
  const title = h("input"), path = h("input", {placeholder: "https://drive.google.com/... or /data/surveys/2026"}), sum = h("textarea", {placeholder: "One or two sentences: what it is and when someone needs it"}), kind = pick([["doc", "Document"], ["dataset", "Data"], ["report", "Report"], ["experiment", "Experiment"], ["code", "Code"], ["other", "Other"]], "doc"), host = h("input", {placeholder: "Bali"}), lvl = levels("staff"), tags = topicPick();
  const d = dialog("Note where something is", h("p.mute", {}, "For things the agent cannot reach itself. It will tell people where to look."), field("What is it", title), field("Where is it", path, "A web link, or a folder path."), h(".row", {style: "align-items:end"}, h(".grow", {}, field("Kind", kind)), h(".grow", {}, field("Server, if on one", host)), h(".grow", {}, field("Who can see it", lvl))), field("Summary", sum), h("div", {}, h("b.small", {}, "Topics"), tags),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => {
      const p = path.value.trim(), where = /^https?:\/\/(drive|docs)\.google\./.test(p) ? "gdrive" : host.value.trim() ? "server" : "other";
      const r = await api("POST", "cards", {title: title.value.trim(), type: kind.value, location: {kind: where, host: host.value.trim(), path: p}, access: lvl.value, summary: sum.value.trim(), topics: tags.values()}); d.close(); S.refresh(); toast("Added " + r.id);
    })}, "Add"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

// ---- the page ----
export async function knowledgeView(arg) {
  const q = h("input", {placeholder: "Search company knowledge", "aria-label": "Search", type: "search"}), out = h("div"), tabs = h(".tabs", {role: "tablist"});
  const TABS = [["topics", "Topics", topics], ["documents", "Documents", documents], ["map", "Map", map]];
  let at = TABS.some(t => t[0] === arg) ? arg : "topics", turn = 0, wait;
  const show = run(async () => {
    const t = ++turn, w = q.value.trim();
    tabs.replaceChildren(...TABS.map(([id, name]) => h("button" + (id === at && !w ? ".on" : ""), {role: "tab", "aria-selected": String(id === at && !w), onclick: () => { at = id; q.value = ""; show(); }}, name)));
    const el = w ? await results(w) : await TABS.find(x => x[0] === at)[2]();
    if (t === turn) out.replaceChildren(el);
  });
  q.oninput = () => { clearTimeout(wait); wait = setTimeout(show, 220); };
  await show();
  return h(".page", {}, head("Search records", "Find documents, topics, tasks and the records linked to them.",
    h(".row", {}, h("button.btn", {onclick: () => S.go("wiki")}, "Open Wiki"),
      can("add_record") && h("button.btn", {onclick: addCard}, "Note where something is"))), q, tabs, out);
}

const line = x => h("button.item", {onclick: () => S.openItem(x.id)}, h("div", {}, h("b", {}, x.title), x.note && h("p", {}, x.note), x.where && x.where !== x.note && h("p.small.mono", {}, x.where)), h("span.pill", {}, KIND[x.kind] || x.kind));
async function results(w) {
  const r = await api("GET", "search?n=40&q=" + enc(w));
  return r.length ? h("div", {}, r.map(line)) : empty(`Nothing about “${w}” that you can see.`, h("button.btn", {onclick: async () => { await S.go("home"); const t = document.querySelector(".box textarea"); if (t) { t.value = w; t.focus(); } }}, "Ask the agent"));
}

async function documents() {
  const all = (await api("GET", "cards")).sort((a, b) => b.id.slice(4).localeCompare(a.id.slice(4)) || a.title.localeCompare(b.title));
  if (!all.length) return empty("No documents yet.", can("add_record") && h("button.btn.go", {onclick: () => S.go("data")}, "Add data"));
  return h("div", {}, all.slice(0, 300).map(c => h("button.item", {onclick: () => S.openItem(c.id)}, h("div", {}, h("b", {}, c.title), c.summary && h("p", {}, c.summary), h("p.small", {}, [person(c.owner), day(c.date), (c.topics || []).join(", ")].filter(Boolean).join(". "))), h(".row", {}, c.access !== "staff" && h("span.pill", {}, S.me.levels[c.access]), h("span.pill", {}, c.type)))));
}

async function topics() {
  const ts = await api("GET", "topics"), box = h("div"), have = new Set(ts.map(t => t.topic));
  const open = run(async t => {
    const g = await api("GET", "graph?focus=" + enc("topic:" + t.topic)), near = new Set(g.edges.flatMap(e => e.s === "topic:" + t.topic ? [e.t] : e.t === "topic:" + t.topic ? [e.s] : []));
    const rows = g.nodes.filter(n => near.has(n.id) && n.type !== "person");
    box.replaceChildren(h(".row", {}, h("button.link", {onclick: () => box.replaceChildren(list)}, "All topics"), h("h2", {}, t.topic)), t.meaning && h("p.mute", {style: "margin:4px 0 10px"}, t.meaning), ...rows.map(n => line({id: n.id, title: n.label, kind: n.type === "record" ? "card" : n.type, note: n.sub || ""})));
  });
  const list = h("div", {}, ts.map(t => h("button.item", {onclick: () => open(t)}, h("div", {}, h("b", {}, t.topic), t.meaning && h("p", {}, t.meaning)), h("span.small.mute", {}, many(t.items, "item")))),
    S.me.topics.some(t => !have.has(t)) && h("p.small.mute", {style: "padding-top:14px"}, "Nothing yet under " + S.me.topics.filter(t => !have.has(t)).join(", ") + "."), S.me.clearance >= 2 && h("button.btn", {style: "margin-top:14px", onclick: () => addTag()}, "Add a topic or project"));
  box.append(list);
  return box;
}

export function addTag(given = "", givenKind = "topic") {
  const name = h("input", {placeholder: "pipeline-inspection", value: given}), kind = pick([["topic", "Topic"], ["project", "Project"]], givenKind), means = h("input", {placeholder: "What belongs under it"}), words = h("input", {placeholder: "pipeline, riser, flange"});
  const d = dialog("Add a topic or project", h("p.mute", {}, "Files and tasks are filed under these names only, so things stay findable. The agent files new items by the words you list."), h(".row", {style: "align-items:end"}, h(".grow", {}, field("Name", name)), field("Kind", kind)), field("Meaning", means), field("Words that point to it", words),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("POST", "tags", {tag: name.value, meaning: means.value, keywords: words.value.split(","), kind: kind.value}); d.close(); toast("Added"); S.reload(); })}, "Add"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

// ---- the map: what is linked to what ----
async function map(focus) {
  const g = await api("GET", "graph" + (focus ? "?focus=" + enc(focus) : "")), wrap = h(".stack");
  const labels = {topic: "Topics", project: "Projects", person: "People", meeting: "Meetings", decision: "Decisions", task: "Tasks", record: "Documents", note: "Notes",
    folder: "Connected folders", problem: "Problems", method: "Methods", tool: "Tools", client: "Clients", location: "Locations"};
  if (!g.nodes.length) return empty("The map fills in as the team adds knowledge.");
  const types = new Set(g.nodes.map(n => n.type)), names = Object.keys(labels).filter(k => types.has(k));
  const on = Object.fromEntries(names.map(k => [k, k !== "task" || !!focus || g.nodes.length < 40]));
  const pic = svg("svg", {class: "graph", role: "group", "aria-label": "Map of linked items"});
  const key = h(".key"), unlinked = h("div"), message = h("p.mute", {hidden: true}, "No connections match these filters.");
  const canvas = document.createElement("canvas").getContext("2d");
  const observer = new ResizeObserver(() => wrap.isConnected ? draw() : observer.disconnect());
  const go = async f => { const next = await map(f); observer.disconnect(); wrap.replaceWith(next); };
  const pickNode = async n => {
    if (n.type === "topic" || n.type === "person" || (n.type === "project" && !n.page)) {
      if (n.id !== focus) await go(n.id);
    } else if (["problem", "method", "tool", "client", "project", "location"].includes(n.type)) {
      await S.go("wiki", n.id);
    } else {
      await S.openItem(n.id);
    }
  };
  function draw() {
    const nodes = g.nodes.filter(n => on[n.type]).map(n => ({...n, degree: 0}));
    const by = new Map(nodes.map(n => [n.id, n]));
    const edges = [];
    const seen = new Set();
    for (const edge of g.edges) {
      const a = by.get(edge.s), b = by.get(edge.t);
      if (!a || !b || a === b) continue;
      const id = JSON.stringify([a.id, b.id].sort());
      if (seen.has(id)) continue;
      seen.add(id); edges.push([a, b]); a.degree++; b.degree++;
    }
    const linked = nodes.filter(n => n.degree || n.id === focus);
    const other = nodes.filter(n => !n.degree && n.id !== focus);
    pic.classList.toggle("graph-empty", !linked.length);
    message.hidden = !!linked.length;
    const details = h("details.graph-unlinked", {open: unlinked.querySelector("details")?.open},
      h("summary", {}, `Unlinked records (${other.length})`),
      h(".list", {}, other.map(n => h("button", {onclick: run(() => pickNode(n))}, n.label))));
    unlinked.replaceChildren(...(other.length ? [details] : []));
    for (const button of key.querySelectorAll("button[data-kind]")) {
      button.setAttribute("aria-pressed", String(on[button.dataset.kind]));
      button.classList.toggle("off", !on[button.dataset.kind]);
    }
    if (!linked.length) { pic.replaceChildren(); return; }
    const W = Math.max(280, pic.clientWidth), H = Math.max(300, pic.clientHeight);
    pic.setAttribute("viewBox", `0 0 ${W} ${H}`);
    placeNodes(linked, edges, W, H);
    canvas.font = "13px Atkinson, sans-serif";
    const tags = mapLabels(linked, W, H, text => canvas.measureText(text).width, focus);
    pic.replaceChildren(...edges.map(([a, b]) => svg("line", {x1: a.x, y1: a.y, x2: b.x, y2: b.y})), ...linked.map(n => {
      const place = tags.get(n.id);
      const select = run(() => pickNode(n));
      return svg("g", {tabindex: "0", role: "button", "aria-label": n.label, onclick: select,
        onkeydown: e => { if (e.key === "Enter" || e.key === " ") select(e); }},
      svg("title", {}, n.label), svg("circle", {cx: n.x, cy: n.y, r: n.id === focus ? 9 : n.type === "topic" ? 7 : 5.5, class: "k-" + n.type}),
      ...(place ? [svg("text", {x: place.x, y: place.y}, place.title)] : []));
    }));
  }
  key.append(...names.map(k => h("button", {"data-kind": k, onclick: () => { on[k] = !on[k]; draw(); }},
    svg("svg", {viewBox: "0 0 12 12"}, svg("circle", {cx: 6, cy: 6, r: 5.5, class: "k-" + k})), labels[k])),
  focus ? h("button.link", {onclick: () => go("")}, "Whole map") : h("span.mute.small", {}, "Select a topic, project or person to focus the map."));
  wrap.append(key, pic, message, unlinked);
  observer.observe(pic);
  requestAnimationFrame(() => { if (wrap.isConnected) draw(); });
  return wrap;
}
