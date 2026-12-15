// Adding data: files, folders from this computer, folders on the server, folders on other servers, Google Drive.
import {S, h, api, enc, icon, toast, run, command, copy, dialog, sheet, sure, field, levels, projects, pick, can, ago, many, empty} from "./lib.js";
import {addNote} from "./notes.js";

// What is worth reading as text. Anything else in a folder is only listed: name, size and date.
const READ = /\.(txt|md|csv|json|pdf|docx|pptx|xlsx)$/i, HIDDEN = /(^|\/)(\.|~\$|node_modules\/|__pycache__\/)|(^|\/)(id_rsa|id_ed25519|credentials|secrets?|passwords?)(\.|$)|\.(pem|key|p12|pfx|kdbx|ppk)$/i;

export function upload(file, params, onpart) {
  return new Promise((ok, no) => {                                  // XMLHttpRequest, because fetch cannot report upload progress
    const x = new XMLHttpRequest();
    x.open("POST", "/api/upload?" + new URLSearchParams(params));
    x.setRequestHeader("X-Key", S.key);
    x.upload.onprogress = e => onpart?.(e.loaded / (e.total || 1));
    x.onload = () => { let r = {}; try { r = JSON.parse(x.responseText); } catch {} x.status === 200 ? ok(r) : no(new Error(r.error || "The upload failed")); };
    x.onerror = () => no(new Error("The upload was cut off. Files can be up to 500 MB"));
    x.send(file);
  });
}

// Everything that was dropped: loose files, and folders with all they hold.
export async function dropped(dt) {
  const files = [], folders = [], entries = [...dt.items].map(i => i.webkitGetAsEntry?.()).filter(Boolean);
  if (!entries.length) return {files: [...dt.files], folders};
  const asFile = e => new Promise((ok, no) => e.file(ok, no));
  const walk = async (dir, base, out) => {
    const rd = dir.createReader();
    for (let part; (part = await new Promise((ok, no) => rd.readEntries(ok, no))).length;)
      for (const e of part) {
        const rel = base + e.name;
        if (HIDDEN.test(rel) || out.length > 100000) continue;
        if (e.isDirectory) await walk(e, rel + "/", out); else { const f = await asFile(e).catch(() => null); if (f) out.push({rel, file: f}); }
      }
    return out;
  };
  for (const e of entries) e.isDirectory ? folders.push({name: e.name, files: await walk(e, "", [])}) : files.push(await asFile(e));
  return {files, folders};
}

export const chooseFiles = cb => { const i = h("input", {type: "file", multiple: true, onchange: () => cb([...i.files])}); i.click(); };
export const chooseFolder = cb => {
  const i = h("input", {type: "file", onchange: () => {
    const all = [...i.files], name = all[0]?.webkitRelativePath.split("/")[0];
    if (!name) return toast("That folder is empty", {bad: true});
    cb({name, files: all.map(f => ({rel: f.webkitRelativePath.split("/").slice(1).join("/"), file: f})).filter(f => !HIDDEN.test(f.rel))});
  }});
  i.webkitdirectory = true; i.click();
};

// A folder from this computer: say what will happen, then list everything and send only the documents.
export function addFolder(folder, done) {
  const docs = folder.files.filter(f => READ.test(f.rel) && f.file.size < 25e6).slice(0, 400), lvl = levels("staff"), prj = projects();
  const d = dialog("Add “" + folder.name + "”",
    h("p", {}, `${many(folder.files.length, "file")}. The agent will know every file by name, size and date, and will read the ${many(docs.length, "document")} among them. Large data files stay on your computer.`),
    field("Who can see it", lvl), field("Project", prj),
    h(".row", {}, h("button.btn.go", {onclick: run(async e => {
      const row = e.currentTarget.parentNode, bar = h("i", {style: "width:2%"}), msg = h("p.small.mute", {}, "Sending the file list");
      row.replaceWith(h(".stack.tight", {}, h(".bar", {}, bar), msg));
      const s = await api("POST", "sources/browser", {name: folder.name, access: lvl.value, project: prj.value, files: folder.files.map(f => [f.rel, f.file.size, Math.floor(f.file.lastModified / 1000)])}).catch(err => { d.close(); throw err; });
      let read = 0, notes = 0;
      for (const [k, f] of docs.entries()) {
        msg.textContent = `Reading ${k + 1} of ${docs.length}: ${f.rel}`; bar.style.width = 2 + 98 * k / docs.length + "%";
        const r = await upload(f.file, {source: s.id, name: f.rel}).catch(() => ({}));
        read += !!r.ok; notes += !!r.note;
      }
      d.close(); toast(`Added ${folder.name}: ${many(s.files, "file")} listed, ${read} read` + (notes ? `, ${many(notes, "meeting note")} turned into tasks` : "")); done?.(s);
    })}, "Add folder"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

// A folder on the machine the app runs on, or on a server reached over SSH (where = {id, label}): click through, or paste a path.
export function browseHost(done, where = {id: "here", label: S.me.host}) {
  let here = "";
  const ssh = where.id !== "here", near = "&server=" + enc(where.id);
  const list = h(".picker"), path = h("input", {placeholder: "/data/surveys", "aria-label": "Folder path", spellcheck: "false"}), note = h("p.small.mute"), lvl = levels("exec-only"), nlvl = levels("staff"), prj = projects();
  const opts = h(".stack", {}, h("label.c", {}, h("input", {type: "checkbox", checked: true, id: "nt"}), h("span", {}, "Turn meeting notes found here into tasks and decisions", h("br"), h("small.hint", {}, "New notes are picked up every half hour."))),
    h(".row", {style: "align-items:end"}, h(".grow", {}, field("Who can see the files", lvl)), h(".grow", {}, field("Who can see tasks from its notes", nlvl))), field("Project", prj));
  const show = run(async p => {
    const b = await api("GET", "browse?path=" + enc(p) + (ssh ? near : ""));
    here = b.path; path.value = b.path;
    note.textContent = b.path ? `${many(b.files, "file")} directly in this folder, ${many(b.dirs.length, "folder")} inside.` : ssh ? `Folders ${b.host} shares with the agent. Nothing else there can be opened.` : `Folders on ${b.host} this app can open. System and hidden folders are left out.`;
    list.replaceChildren(b.path ? h("button", {type: "button", onclick: () => show(b.parent)}, "← Back") : "", ...b.dirs.map(x => h("button", {type: "button", onclick: () => show(x.path)}, icon("folder"), x.name)));
    add.disabled = !here;
  });
  const add = h("button.btn.go", {type: "button", disabled: true, onclick: run(async () => {
    const t = add.textContent; add.textContent = "Looking through it...";
    try {
      const s = await api("POST", ssh ? "sources/ssh" : "sources/host", {server: where.id, path: path.value, access: lvl.value, notes_access: nlvl.value, project: prj.value, notes: opts.querySelector("#nt").checked});
      d.close(); toast(`Connected ${s.name}: ${many(s.files, "file")}, ${s.size}`); done?.(s);
    } finally { add.textContent = t; }
  })}, "Connect this folder");
  path.addEventListener("keydown", e => { if (e.key === "Enter") { e.preventDefault(); show(path.value); } });
  path.addEventListener("input", () => add.disabled = !path.value.trim());
  const d = dialog("Choose a folder on " + where.label, h("p.mute", {}, "The agent reads it where it is. Nothing is copied, moved or changed."), path, list, note, opts, h(".row", {}, add, h("button.btn", {type: "button", onclick: () => d.close()}, "Cancel")));
  show("");
}

// One place to start from, in chat and on the Add data page: Google Drive, a server over SSH, or the machine the app runs on.
export async function mountFolder(done) {
  const {places, drive} = await api("GET", "sources");
  const go = (title, text, on, off) => h("button.way.pick", {type: "button", disabled: !!off, onclick: () => { d.close(); on(); }}, h("div", {}, h("h3", {}, title), h("p", {}, off || text)));
  const d = dialog("Mount a folder", h("p.mute", {}, "The agent reads the folder where it is. Nothing is copied, moved or changed."),
    ...places.map(x => go(x.id === "here" ? x.label + " (this server)" : x.label, x.id === "here" ? "Click through to a folder on the machine the app runs on." : "Click through to a folder there, over SSH. Read-only.",
      () => browseHost(done, x), x.ready ? "" : "Needs a one-time setup on this server. See the README, “Connecting servers”.")),
    go("Google Drive", !drive.ready ? "Needs one setup by a C-suite member." : drive.reads === "notes" ? "Connected to " + drive.email + " for meeting notes only. Open Add data to change it." : "Share a folder with " + drive.email + " as Viewer. The agent sees it within half an hour.",
      () => !drive.ready ? driveSetup(drive, done) : drive.reads === "notes" ? S.go("data") : copy(drive.email)));
}

function otherServer(done) {
  const lvl = levels("exec-only"), name = h("input", {placeholder: "Bali survey lines"}), folder = h("input", {placeholder: "/data/lines", spellcheck: "false"}), out = h(".stack");
  const d = dialog("A folder on another server", h("p.mute", {}, "Run one line on that server. It sends file names, sizes and dates, and nothing else. It never opens or changes a file."),
    field("Name", name), field("Folder on that server", folder), field("Who can see it", lvl),
    h("button.btn.go", {style: "justify-self:start", onclick: run(async e => {
      if (!folder.value.trim()) throw new Error("Type the folder's path on that server");
      const btn = e.currentTarget, r = await api("POST", "sources/pair", {name: name.value, access: lvl.value}), q = "'" + folder.value.trim().replace(/'/g, "'\\''") + "'";
      btn.remove();
      const before = (await api("GET", "sources")).sources.map(s => s.id + s.checked).join();
      out.append(h("b", {}, "Paste this in a terminal on that server"), command(`curl -s ${location.origin}/connect.py -o crescer-connect.py && python3 crescer-connect.py ${location.origin} ${r.code} ${q}`),
        h("p.small.mute", {}, "The code works once, for 15 minutes. The script keeps running and sends the list again every half hour; stop it with Ctrl-C. The server needs Python 3 and to be on Tailscale."), h(".row.small", {}, h("span.think", {}, h("i"), h("i"), h("i")), "Waiting for that server"));
      const t = setInterval(async () => {
        if (!document.contains(out)) return clearInterval(t);
        const now = (await api("GET", "sources").catch(() => null))?.sources; if (!now || now.map(s => s.id + s.checked).join() === before) return;
        clearInterval(t); d.close(); toast("Connected. The folder is in the list now."); done?.();
      }, 2500);
    })}, "Get the command"), out);
}

// Google Drive, set up once by a C-suite member. Signing in with an account is the usual way: it finds Gemini meeting notes wherever they are kept.
function driveSetup(st, done) {
  let file = "";
  const lvl = levels("exec-only"), nlvl = levels("staff"), chosen = h("span.mute", {}, "No file chosen"), back = h("input", {placeholder: "http://127.0.0.1:8790/?state=...&code=...", spellcheck: "false"});
  const reads = pick([["notes", "Only Gemini meeting notes (for a person's own account)"], ["shared", "Everything shared with it (for the agent's own account)"]], "notes");
  const a = (u, t) => h("a", {href: u, target: "_blank", rel: "noopener noreferrer"}, t), step2 = h(".stack", {hidden: true});
  const choose = h("button.btn", {type: "button", onclick: () => { const i = h("input", {type: "file", accept: ".json", onchange: async () => { file = await i.files[0].text(); chosen.textContent = i.files[0].name; }}); i.click(); }}, "Choose the file");
  const finish = h("button.btn.go", {onclick: run(async () => {
    if (!back.value.trim()) throw new Error("Paste the address of the page Google opened");
    const r = await api("POST", "drive/signin/finish", {address: back.value}); d.close(); toast("Google Drive is connected: " + r.email); done();
  })}, "Connect");
  const d = dialog("Connect Google Drive",
    h("p", {}, "Done once, by one person, in about ten minutes. The agent can only read. It never changes, moves or deletes anything."),
    h("ol.steps-n", {},
      h("li", {}, "Open ", a("https://console.cloud.google.com/projectcreate", "Google Cloud"), " with the company account and create a project called Crescer agent. Turn on the ", a("https://console.cloud.google.com/apis/library/drive.googleapis.com", "Google Drive API"), "."),
      h("li", {}, "Open ", a("https://console.cloud.google.com/auth/branding", "the sign-in screen settings"), ", choose Internal, and name it Crescer agent."),
      h("li", {}, "Open ", a("https://console.cloud.google.com/apis/credentials", "Credentials"), ", then Create credentials, OAuth client ID, type Desktop app. Download the .json file it offers."),
      h("li", {}, "Choose that file here: ", choose, " ", chosen)),
    field("What the agent reads from the account", reads, "Notes are found by name, wherever they are stored."),
    h(".row", {style: "align-items:end"}, h(".grow", {}, field("Who can see what it reads", lvl)), h(".grow", {}, field("Who can see tasks from meeting notes", nlvl))),
    h("button.btn.go", {style: "justify-self:start", onclick: run(async () => {
      if (!file) throw new Error("Choose the file from step 3 first");
      const r = await api("POST", "drive/signin", {client_file: file, reads: reads.value, access: lvl.value, notes_access: nlvl.value});
      window.open(r.url, "_blank", "noopener"); step2.hidden = false; back.focus();
    })}, "Sign in with Google"),
    step2, h("details", {}, h("summary.small", {}, "Use a key file instead (service account)"), keyWay(st, lvl, nlvl, () => { d.close(); done(); })),
    h(".row", {}, h("button.btn", {onclick: () => d.close()}, "Cancel")));
  step2.append(h("p", {}, "Sign in with the account that should be read: the agent's own address, or yours. After you allow it, Google opens a page that cannot be reached. That is expected. Copy that page's whole address and paste it here."), back, h(".row", {}, finish));
}

function keyWay(st, lvl, nlvl, done) {
  let key = "";
  const chosen = h("span.mute", {}, "No file chosen");
  const a = (u, t) => h("a", {href: u, target: "_blank", rel: "noopener noreferrer"}, t);
  return h(".stack", {},
    h("p.small.mute", {}, "A key file gives the agent an address of its own. It sees only folders shared with that address. It cannot be invited to meetings, so it gets meeting notes only if someone shares the notes folder with it."),
    h("ol.steps-n", {}, h("li", {}, "In the same project, open ", a("https://console.cloud.google.com/iam-admin/serviceaccounts", "Service accounts"), ", create one called crescer-agent, and skip the optional steps."), h("li", {}, "Open it, go to Keys, then Add key, Create new key, JSON. A file downloads."), h("li", {}, "Choose that file here.")),
    h(".row", {}, h("button.btn", {type: "button", onclick: () => { const i = h("input", {type: "file", accept: ".json", onchange: async () => { key = await i.files[0].text(); chosen.textContent = i.files[0].name; }}); i.click(); }}, "Choose the key file"), chosen,
      h("button.btn", {onclick: run(async () => { if (!key && !st.ready) throw new Error("Choose the key file first"); await api("PUT", "drive", {key_file: key, access: lvl.value, notes_access: nlvl.value}); toast("Google Drive is connected"); done(); })}, "Connect with the key")));
}

function files(s) {
  const q = h("input", {placeholder: "Find a file by name"}), out = h("div"), load = run(async () => {
    const r = await api("GET", `sources/${s.id}/files?q=${enc(q.value)}`);
    out.replaceChildren(h("p.small.mute", {style: "margin-bottom:8px"}, many(r.total, "file") + (r.total > 200 ? ", newest 200 shown" : "")), ...r.files.map(f => h("button.item", {onclick: () => S.openItem(f.id)}, h("div", {}, h("b", {}, f.path)), h("span.small.mute", {}, [f.size, f.date].filter(Boolean).join(", ")))));
  });
  let t; q.addEventListener("input", () => { clearTimeout(t); t = setTimeout(load, 250); });
  sheet(s.name, q, out); load();
}

function edit(s, done) {
  const name = h("input", {value: s.name}), lvl = levels(s.access), nlvl = levels(s.notes_access), prj = projects(s.project);
  const d = dialog("Change " + s.name, field("Name", name), field("Who can see the files", lvl), s.notes && field("Who can see tasks from its notes", nlvl, "Applies to notes found from now on."), field("Project", prj),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("PATCH", "sources/" + s.id, {name: name.value, access: lvl.value, notes_access: nlvl.value, project: prj.value}); d.close(); done(); })}, "Save"), h("button.btn", {onclick: () => d.close()}, "Cancel"),
      h("button.btn.bad", {style: "margin-left:auto", onclick: () => sure("Disconnect " + s.name + "?", "The agent forgets this folder. The folder and its files are not touched, and tasks already made from its notes stay.", "Disconnect", async () => { await api("DELETE", "sources/" + s.id); done(); })}, "Disconnect")));
}

// Not a place of its own: a note added here goes to the wiki's Notes with the other notes.
const runningNotes = () => can("add_note") && h("section", {}, h("h2", {style: "margin-bottom:12px"}, "Write something down"),
  h(".way", {}, h("div", {}, h("h3", {}, "Running notes"), h("p", {}, "Notes that belong to no meeting. Choose the project, and a sub-project if you like. The whole team reads them in the wiki, under Notes.")),
    h(".row", {}, h("button.btn.go", {onclick: run(() => addNote({meeting: false}))}, "Add running notes"), h("button.btn", {onclick: () => S.go("wiki", "notes")}, "See the notes"))));

export async function dataView() {
  const {sources, drive, places} = await api("GET", "sources"), boss = can("manage_bots"), lead = can("add_record"), again = () => S.refresh();
  if (!lead) return h(".page", {}, head("Data", "Folders and files the agent can read."), h("p", {}, "Project leads and the C-suite add files and folders. Ask one of them, or ask in chat what is already here."), runningNotes(), list(sources, again));
  const lvl = levels("staff"), log = h(".list");
  const take = async (fs, folders = []) => {
    for (const f of fs) {
      const bar = h("i", {style: "width:0"}), text = h("span.grow", {}, f.name), row = h("div", {}, text, h(".bar", {style: "width:110px"}, bar)); log.prepend(row);
      try {
        const r = await upload(f, {name: f.name, access: lvl.value}, p => bar.style.width = p * 100 + "%");
        row.replaceChildren(h("span.tick.on", {}, "✓"), h("span.grow", {}, h("button.link", {onclick: () => S.openItem(r.id)}, r.title), " ", h("span.mute", {}, r.text)), r.undo ? h("button.btn.small", {onclick: run(async () => { await api("POST", "undo/" + r.undo, {}); row.remove(); toast("Undone"); })}, "Undo") : "");
      } catch (e) { row.replaceChildren(h("span.dot.bad"), h("span.grow", {}, f.name, " ", h("span.mute", {}, e.message))); }
    }
    for (const f of folders) addFolder(f, again);
  };
  S.take = Object.assign(take, {el: log});
  const way = (title, text, ...btn) => h(".way", {}, h("div", {}, h("h3", {}, title), h("p", {}, text)), h(".row", {}, btn));
  return h(".page", {}, head("Add data", "Hand the agent files, or point it at a folder. It reads, files and remembers. It never changes the original."),
    h("section.zone", {}, h("h2", {}, "Drop files or a folder anywhere on this page"), h("p.mute", {}, "Documents are filed and searchable. Gemini meeting notes become tasks and decisions."),
      h(".row", {style: "justify-content:center"}, h("button.btn.go", {onclick: () => chooseFiles(fs => take(fs))}, "Choose files"), h("button.btn", {onclick: () => chooseFolder(f => addFolder(f, again))}, "Choose a folder")), h("label.row.small", {}, "Visible to", h("span", {style: "width:170px"}, lvl))),
    runningNotes(), log, sources.length > 0 && h("section", {}, h("h2", {style: "margin-bottom:12px"}, "Connected"), list(sources, again)),
    h("section", {}, h("h2", {style: "margin-bottom:12px"}, sources.length ? "Connect another folder" : "Keep a folder connected"),
      boss && h("div", {}, ...places.map(x => way("A folder on " + x.label, x.id === "here" ? "Click through to it, or paste its path. New files and notes are picked up by themselves." : "Reached over SSH with a key that can only list and read. New files and notes are picked up by themselves.",
        x.ready ? h("button.btn", {onclick: () => browseHost(again, x)}, "Browse") : h("span.mute.small", {}, "Needs a one-time setup. See the README, “Connecting servers”.")))),
      boss && way("A folder on another server", "Run one line there, for example on Bali. It sends file names only.", h("button.btn", {onclick: () => otherServer(again)}, "Get the command")),
      drive.ready
        ? way("Google Drive", drive.reads === "notes" ? `Reads the Gemini meeting notes ${drive.email} can see, wherever they are kept, and nothing else. New notes are picked up within half an hour.` : "Share any folder with this address as Viewer. The agent sees what is shared and nothing else.",
          h("code", {}, drive.email), drive.reads !== "notes" && h("button.btn", {onclick: () => copy(drive.email)}, "Copy address"), drive.source && h("button.btn", {onclick: run(async () => { const s = await api("POST", `sources/${drive.source.id}/refresh`, {}); toast(s.problem ? "Google says: " + s.problem : `Drive: ${many(s.files, "file")} found`, {bad: !!s.problem}); again(); })}, "Check now"), boss && h("button.btn.quiet", {onclick: () => sure("Disconnect Google Drive?", "The agent's sign-in is deleted from this server. Nothing on Drive changes, and tasks already made from notes stay.", "Disconnect", async () => { await api("DELETE", "drive"); again(); })}, "Disconnect"))
        : way("Google Drive", boss ? "Needs one setup, about ten minutes, by one C-suite member. Sign in once and the agent finds the Gemini meeting notes that account can see. Until then, download notes from Drive and drop them above." : "Not set up yet. Until it is, download files from Drive and drop them above.", boss && h("button.btn", {onclick: () => driveSetup(drive, again)}, "Set up once"))));
}
export const head = (title, text, ...right) => h("header.head", {}, h(".grow", {}, h("h1", {}, title), text && h("p", {}, text)), right);

function list(sources, again) {
  if (!sources.length) return empty("No folders yet. Files you drop are in Knowledge.");
  return h("div", {}, sources.map(s => h(".item", {}, h("div", {}, h(".row", {}, h("b", {}, s.name), h("span.pill", {}, S.me.levels[s.access]), s.problem && h("span.pill.bad", {}, s.problem)),
    h("p", {}, `${s.kind_label}: ${s.kind === "drive" ? s.path : `${s.host}, ${s.path}`}`), h("p", {}, `${many(s.files || 0, "file")}, ${s.size}. ${many(s.readable || 0, "document")} read. Checked ${ago(s.checked)}.`)),
    h(".row", {}, h("button.btn.small", {onclick: () => files(s)}, "Files"), (s.kind === "host" || s.kind === "ssh") && can("add_record") && h("button.btn.small", {onclick: run(async () => { await api("POST", `sources/${s.id}/refresh`, {}); toast("Checked again"); again(); })}, "Check now"), can("manage_bots") && s.kind !== "drive" && h("button.btn.small", {onclick: () => edit(s, again)}, "Change")))));
}
