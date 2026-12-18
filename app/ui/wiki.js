// The published library. Search and project pages work before any librarian proposals are published.
import {S, api, day, empty, enc, h, icon, md, run, when, toast, sure, can} from "./lib.js";
import {head} from "./data.js";
import {addNote, noteList} from "./notes.js";
import {projectSection} from "./projects.js";

const SHELVES = [
  ["project", "Projects"], ["problem", "Problems"], ["method", "Methods"],
  ["tool", "Tools"], ["client", "Clients"], ["location", "Directory"],
];
const LABEL = {project: "Project", problem: "Problem", method: "Method", tool: "Tool", client: "Client",
  location: "Folder", task: "Action item", card: "Document", record: "Document", meeting: "Meeting",
  decision: "Decision", note: "Note", person: "Person"};
const pageKinds = new Set(SHELVES.map(([kind]) => kind));
const open = entry => pageKinds.has(entry.kind) ? S.go("wiki", entry.id) : S.openItem(entry.id);
const link = entry => entry.kind === "person" ? h("span", {}, entry.title)
  : h("button.link", {onclick: () => open(entry)}, entry.title);

function row(entry) {
  return h("button.item.wiki-result", {onclick: () => open(entry)}, h("div", {},
    h("b", {}, entry.title), entry.note && h("p", {}, entry.note)), h("span.small.mute", {}, LABEL[entry.kind] || entry.kind));
}

function welcome(pages, projects) {
  const locations = pages.filter(page => page.kind === "location");
  return h(".stack.wiki-home", {},
    projects,
    h("section.wiki-section", {}, h(".row", {}, h("h2.grow", {}, "File directory"),
      locations.length > 0 && h("button.link", {onclick: () => S.go("wiki", "shelf:location")}, "All folders")),
      locations.length ? h(".list", {}, locations.slice(0, 6).map(row)) : empty("No connected folders are visible to you.")));
}

function relationList(title, relations, incoming) {
  if (!relations.length) return;
  return h("section.wiki-section", {}, h("h3", {}, title), relations.map(relation =>
    h(".wiki-relation", {}, h(".row", {}, incoming && link(relation.page),
      h("span.small.mute", {}, relation.kind), !incoming && link(relation.page)),
      h("details", {}, h("summary", {}, "Came from"),
        h("blockquote", {}, relation.quote),
        h(".row.small", {}, link(relation.source), relation.date && h("span.mute", {}, day(relation.date)))))));
}

function article(page) {
  const location = page.location;
  const body = page.body.replace(location ? /^[\s\S]*?(?=^## )/m : /^# [^\n]+\n*/, "");
  return h("article.wiki-article", {},
    h(".wiki-title", {}, h("span.small.mute", {}, LABEL[page.kind]), h("h2", {}, page.title)),
    location && h("dl.facts", {}, h("dt", {}, "Location"), h("dd", {}, location.where),
      h("dt", {}, "Files"), h("dd", {}, location.files.toLocaleString()),
      location.types.length > 0 && [h("dt", {}, "File types"), h("dd", {}, location.types.join(", "))],
      location.checked && [h("dt", {}, "Checked"), h("dd", {}, when(location.checked))]),
    body && h(".wiki-body.doc", {}, md(body)),
    page.project_records && Object.entries(page.project_records).map(([name, items]) =>
      h("section.wiki-section", {}, h("h3", {}, name), items.length ? h(".list", {}, items.map(row))
        : h("p.mute.small", {}, "None available."))),
    relationList("Related pages", page.related, false), relationList("What links here", page.backlinks, true));
}

// The index, the gaps and the log: what a person would read in the folder. The index and the gaps are the same for everyone.
function indexView(groups) {
  return h("section.wiki-section", {}, h("h2", {}, "Index"), h("p.mute", {}, "The wiki's index: one line per filed item, the same for everyone. Chat reads this first. Press a line to open it."),
    groups.map(group => h("details", {open: group.rows.length > 0 && group.rows.length <= 40},
      h("summary", {}, h("b", {}, group.name), h("span.small.mute", {}, ` ${group.rows.length}`)),
      h(".list", {}, group.rows.map(entry => h("button.item.wiki-result", {onclick: () => S.openItem(entry.id)},
        h("div", {}, h("b", {}, entry.title), h("p.small", {}, entry.note)), h("span.small.mute.mono", {}, entry.id)))))));
}

function gapsView(list) {
  return h("section.wiki-section", {}, h("h2", {}, "Gaps"), h("p.mute", {}, "Questions nothing filed could answer, from gap-engine/gaps.md. Close one by changing open to closed in that file."),
    list.length ? h(".list", {}, list.map(g => h(".log-line", {},
      h("span.small.mute.mono", {}, g.date), h("span.pill" + (g.status === "open" ? ".warn" : ""), {}, g.status),
      h("div", {}, h("p.small", {}, g.what), h("p.small.mute", {}, `${g.id} · found in ${g.found} · owner: ${g.owner}`)))))
      : empty("No gaps yet. One is added when a question finds nothing filed."));
}

function logView(lines) {
  return h("section.wiki-section", {}, h("h2", {}, "Log"), h("p.mute", {}, "What happened, newest first."),
    lines.length ? h(".list", {}, lines.map(entry => h(".log-line", {},
      h("span.small.mute.mono", {}, entry.date), h("span.pill", {}, entry.type),
      h("div", {}, h("p.small", {}, entry.what, entry.who && h("span.mute", {}, ` · ${entry.who}`)),
        entry.items.map(item => item.id.startsWith("lib-") ? null
          : h("button.link.small", {onclick: () => S.openItem(item.id)}, item.title))))))
      : empty("Nothing has been logged yet. A line is added when a note is filed, a task is added, a decision is confirmed or a folder is connected."));
}

// What went into the library, by whom, and when. The C-suite can take any of it back out.
function historyView({auto, entries}) {
  const label = (e, iid) => e.labels?.[iid] || iid;
  const STATE = {published: "", undone: "Undone", removed: "Taken out since"};
  const flip = h("button.btn.small", {onclick: () => sure(auto ? "Stop publishing automatically?" : "Publish automatically again?",
    auto ? "Every proposal will wait in Needs you for a lead or the C-suite." : "Links between pages that already exist go into the library at once. New pages still wait for a person.",
    auto ? "Stop" : "Turn on", async () => { await api("POST", "library/auto", {on: !auto}); S.refresh(); })}, auto ? "Turn off" : "Turn on");
  const row = e => h(".item.pub", {}, h("div", {},
    h(".row", {}, h("b", {}, e.title || e.source), h("span.pill" + (e.mode === "auto" ? ".act" : ""), {}, e.mode === "auto" ? "Automatic" : "Reviewed by " + e.who),
      STATE[e.state] && h("span.pill.warn", {}, STATE[e.state])),
    h("p.small.mute", {}, when(e.at) + (e.undone ? ` · undone by ${e.undone_who}, ${when(e.undone.at)}` : "")),
    h("ul.small", {}, e.links.map(l => h("li", {}, h("b", {}, `${label(e, l.from)} · ${l.kind} · ${label(e, l.to)}`),
      h("details", {}, h("summary", {}, "Evidence"), h("blockquote", {}, l.quote))))),
    e.created.length > 0 && h("p.small.mute", {}, `Made ${e.created.length === 1 ? "a new page" : e.created.length + " new pages"}.`)),
    h(".row", {}, h("button.btn.small", {onclick: () => S.openItem(e.source)}, "Open source"),
      e.state === "published" && h("button.btn.small.bad", {onclick: () => sure("Undo this publish?", "Its links come off the wiki pages. A page it made is removed too, unless something else now links to it.", "Undo",
        async () => { await api("POST", `library/history/${e.id}/undo`, {}); toast("Taken out of the library"); S.refresh(); })}, "Undo")));
  return h("section.wiki-section", {}, h(".row", {}, h("h2.grow", {}, "Publish history"), flip),
    h("p.mute", {}, auto ? "Automatic publishing is on: a link between two pages that already exist goes in at once. Anything that makes a new page waits in Needs you."
      : "Automatic publishing is off: every proposal waits in Needs you."),
    entries.length ? h(".list", {}, entries.map(row)) : empty("Nothing has been published yet."));
}

export async function wikiView(arg) {
  const {pages} = await api("GET", "wiki");
  const selected = pages.find(page => page.id === arg);
  const shelf = arg.startsWith("shelf:") ? SHELVES.find(([kind]) => `shelf:${kind}` === arg) : null;
  const search = h("input", {type: "search", placeholder: "Search pages, decisions, meetings and action items", "aria-label": "Search Wiki"});
  const navButton = (id, name, count) => h("button.wiki-nav-item", {
    "aria-current": id === (shelf?.[0] || ["index", "notes", "gaps", "log", "history"].includes(arg) ? arg : selected ? `shelf:${selected.kind}` : "") ? "page" : null,
    onclick: () => S.go("wiki", id),
  }, h("span", {}, name), Number.isInteger(count) && h("span.small.mute", {}, count));
  const nav = h("nav.wiki-nav", {"aria-label": "Wiki shelves"}, navButton("", "Overview"),
    SHELVES.map(([kind, name]) => navButton(`shelf:${kind}`, name, pages.filter(page => page.kind === kind).length)),
    navButton("index", "Index"), navButton("notes", "Notes"), navButton("gaps", "Gaps"), navButton("log", "Log"),
    S.me.clearance >= 3 && navButton("history", "Publish history"));
  const shelfPages = shelf && pages.filter(page => page.kind === shelf[0]);
  const projects = S.me.clearance > 0 && (!arg || arg === "shelf:project")
    ? projectSection(await api("GET", "projects"), id => S.go("wiki", id)) : null;
  const content = arg === "index" ? indexView(await api("GET", "index"))
    : arg === "notes" ? h("section.wiki-section", {}, h(".row", {}, h("h2.grow", {}, "Notes"), S.me.can.includes("add_note") && h("button.btn", {onclick: run(() => addNote({meeting: false}))}, "Add running notes")),
      h("p.mute", {}, "Notes the team wrote for the record, by project and sub-project. Quick notes about a meeting are here too."), noteList((await api("GET", "quick-notes")).notes))
    : arg === "gaps" ? gapsView(await api("GET", "gaps"))
    : arg === "log" ? logView(await api("GET", "log"))
    : arg === "history" && S.me.clearance >= 3 ? historyView(await api("GET", "library/history"))
    : selected ? article(await api("GET", "wiki/" + enc(selected.id)))
    : arg === "shelf:project" && projects ? projects
    : shelf ? h("section.wiki-section", {}, h("h2", {}, shelf[1]), shelfPages.length ? shelfPages.map(row)
      : empty(shelf[0] === "location" ? "No connected folders are visible to you." : "No published pages on this shelf yet."))
    : arg ? empty("That page is unavailable.", h("button.btn", {onclick: () => S.go("wiki")}, "Wiki overview")) : welcome(pages, projects);
  const results = h(".wiki-content", {}, content);
  let timer, revision = 0;
  search.oninput = () => {
    clearTimeout(timer);
    const query = search.value.trim(), current = ++revision;
    if (!query) {
      results.replaceChildren(content);
      return;
    }
    timer = setTimeout(run(async () => {
      const data = await api("GET", "wiki?q=" + enc(query));
      if (current !== revision || !results.isConnected) return;
      const matches = data.results.length ? data.results.map(row) : [empty("No matches in the records you can see.")];
      results.replaceChildren(h("h2", {}, "Search results"), ...matches);
    }), 180);
  };
  return h(".page.wide.wiki", {},
    head("Wiki", "Browse project pages, source evidence and connected folders.",
      h(".row", {}, h("button.btn", {onclick: () => S.go("board")}, "Action items"),
        h("button.btn", {onclick: () => S.go("knowledge", "map")}, "Map"),
        h("button.btn", {onclick: () => S.go("knowledge", "topics")}, "Topic directory"),
        h("button.btn", {onclick: () => S.go("knowledge")}, "Search records"))),
    search, h(".wiki-layout", {}, nav, results));
}
