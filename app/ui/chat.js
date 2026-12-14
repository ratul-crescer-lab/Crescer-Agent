// The chat: home screen, conversation, and the message box with files, @ pointing and choice of AI.
import {S, h, api, enc, icon, toast, run, dialog, field, levels, can, md, inline, sea, face, many, closeAll} from "./lib.js";
import {upload, chooseFiles, chooseFolder, addFolder, mountFolder} from "./data.js";

const busy = new Set();                                           // chats this page is sending to right now

export async function homeView() {
  const me = S.me, hour = new Date().getHours(), hi = hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening", home = await api("GET", "home");
  const tries = me.clearance >= 2 ? ["What is overdue, and who has it?", "What did we decide recently?", "Where is our LAS data?", "Write a hand-over for Ratul"] : me.clearance ? ["What are my open tasks?", "What did we decide recently?", "Where is our LAS data?"] : ["What are my open tasks?"];
  const box = composer(null, me.clearance ? `Ask, hand over files, or say what to do` : "Ask about your tasks");
  const step = (done, text, sub, go) => h("button", {onclick: () => S.go(go)}, h("span.tick" + (done ? ".on" : ""), {}, done ? "✓" : ""), h("span.grow", {}, text, h("br"), h("span.small.mute", {}, sub)));
  const setup = can("add_record") && h("section", {}, h("h3", {}, "Set up"), h(".list", {},
    step(home.folders, "Add data", home.folders ? many(home.folders, "folder") + " connected" : "Drop files, or connect a folder or Drive", "data"),
    can("manage_bots") && step(home.engine, "Connect an AI", home.engine ? home.engine.label + " is answering" : "Company model, Claude or OpenAI", "connect"),
    step(home.agents, "Connect your own agent", home.agents ? many(home.agents, "agent") + " connected" : "Claude Code, Codex, Orca or Hermes", "connect")));
  const needs = home.needs.length > 0 && h("section", {}, h("h3", {}, "Needs you"), h(".list", {}, home.needs.map(n => h("button", {onclick: () => S.go(n.go)}, h("span.dot.warn"), h("span.grow", {}, n.text)))));
  return h(".hello", {}, sea(), h("div", {}, h("h1", {}, `${hi}, ${me.person.name.split(" ")[0]}`),
    h("p.sub", {}, !me.clearance ? `You have ${many(home.counts.open, "open task")}.` : home.engine ? `${home.engine.label} is ready. I know ${many(home.counts.meetings, "meeting")} and ${many(home.counts.open, "open task")}.` : "No AI is connected yet. I can still search, list, add tasks and read notes."),
    box, h(".tries", {}, tries.map(t => h("button", {onclick: () => box.ask(t)}, t))), (needs || setup) && h(".two", {}, needs, setup)));
}

export async function chatView(id) {
  const c = await api("GET", "chats/" + enc(id)), flow = h("div"), wrap = h(".flow", {}, flow), bot = c.bot && (S.me.bots.find(b => b.id === c.bot)?.name || c.bot);
  flow.append(...c.messages.map((m, i) => message(c, m, i)));
  if (!c.messages.length) flow.append(h("p.mute", {}, bot ? `You are talking to ${bot}.` : "Ask anything."));
  const box = composer(c, bot ? "Message " + bot : "Reply, or add files"), el = h(".talk", {}, wrap, h(".dock", {}, h("div", {}, box)));
  const down = () => requestAnimationFrame(() => wrap.scrollTop = wrap.scrollHeight);
  el.flow = flow; el.down = down; box.talk = el; down();
  if (c.running || busy.has(id)) {                                // reopened while the answer is still being written: follow it from here
    const steps = h(".steps"), live = h(".m.agent", {}, steps, dots()), draw = r => { if (r && r.length !== steps.children.length) { steps.replaceChildren(...r.map(s => h(".s", {}, s))); down(); } };
    flow.querySelector(":scope>p")?.remove(); flow.append(live); draw(c.running); box.setBusy(true);
    const look = async () => {
      if (!document.contains(live)) return;
      const n = await api("GET", "chats/" + enc(id)).catch(() => null);
      if (!document.contains(live)) return;
      if (n && !n.running && !busy.has(id)) return S.refresh();
      draw(n?.running); setTimeout(look, 1500);
    };
    setTimeout(look, 1500);
  }
  return el;
}

const dots = text => h("span.think", {"aria-label": "Working"}, h("i"), h("i"), h("i"), text && h("span.small.mute", {style: "margin-left:5px"}, text));

function stepLine(c, s) {
  const undo = s.undo && h("button.link", {onclick: run(async () => { await api("POST", `chats/${c.id}/undo/${s.undo}`, {}); undo.replaceWith(h("span", {}, "Undone")); toast("Put back as it was"); })}, "Undo");
  return h(".s" + (s.ok === false ? ".no" : ""), {}, h("span", {}, s.say), undo, s.undone && h("span", {}, "Undone"));
}

function card(c, x) {
  const el = h(".ask"), draw = () => {
    el.classList.toggle("done", x.state !== "waiting");
    const state = {done: h("span.pill.ok", {}, "Done"), failed: h("span.pill.bad", {}, "Not done"), cancelled: h("span.pill", {}, "Cancelled"), working: dots("Doing it")}[x.state];
    const go = yes => run(async () => { if (yes) { x.state = "working"; draw(); } try { Object.assign(x, await api("POST", `chats/${c.id}/cards/${x.id}`, {yes})); } catch (e) { x.state = "failed"; x.result = e.message; } draw(); S.drawSide(); });
    el.replaceChildren(h("p", {}, x.say), x.state === "waiting" ? h(".row", {}, h("button.btn.go", {onclick: go(true)}, "Confirm"), h("button.btn", {onclick: go(false)}, "Cancel")) : h(".row", {}, state, x.result && h("span.mute", {}, x.result), (x.ids || []).slice(0, 3).map(i => inline(`[${i}]`))));
  };
  draw();
  return el;
}

function sources(m) {
  return m.sources?.length > 0 && h(".srcs", {"aria-label": "Sources"}, m.sources.map(s => h("button", {onclick: () => S.openItem(s.id), title: s.title}, h("em", {}, s.kind), h("span", {}, s.title))));
}

// An AI answer worth keeping becomes a card in the wiki, so the next question finds it in the index.
function fileButton(c, m, i) {
  if (m.filed) return h(".row.small.mute", {}, "Filed in the wiki as ", inline(`[${m.filed}]`));
  if (!m.fileable || !Number.isInteger(i)) return null;
  const el = h(".row.small", {}, h("button.link", {onclick: run(async () => {
    const r = await api("POST", `chats/${c.id}/file/${i}`, {});
    m.filed = r.id;
    const undo = r.undo && h("button.link", {onclick: run(async () => { await api("POST", `chats/${c.id}/undo/${r.undo}`, {}); undo.replaceWith(h("span", {}, "Undone")); toast("Removed from the wiki"); })}, "Undo");
    el.replaceChildren(h("span.mute", {}, "Filed in the wiki as "), ...inline(`[${r.id}]`), ...(undo ? [undo] : []));
  })}, "File this answer in the wiki"));
  return el;
}

function message(c, m, i) {
  if (m.role === "user") return h(".m.me", {}, m.text && h(".say", {}, inline(m.text)), m.attached?.length > 0 && h(".stack.tight", {style: "justify-items:end"}, h(".srcs", {}, m.attached.map(a => h("button", {onclick: () => S.openItem(a.id)}, h("em", {}, a.kind), h("span", {}, a.title)))),
    m.attached.filter(a => a.say).map(a => h(".small.mute", {}, stepLine(c, {say: a.say, undo: a.undo, undone: a.undone})))));
  return h(".m.agent", {}, m.steps?.length > 0 && h(".steps", {}, m.steps.map(s => stepLine(c, s))), h(".say", {}, md(m.text)), m.cards?.map(x => card(c, x)), sources(m), fileButton(c, m, i));
}

// ---- the message box ----
function composer(c, hint) {
  let held = [], pop = null, sel = 0, working = false;
  const text = h("textarea", {rows: "1", placeholder: hint, "aria-label": "Message"}), chips = h(".held"), lvl = levels("staff", {"aria-label": "Who can see these files"}), ready = S.me.engines.filter(e => e.ready);
  const bot = c?.bot, eng = !bot && ready.length > 0 && h("select", {"aria-label": "Which AI answers", title: "Which AI answers"}, ready.map(e => h("option", {value: e.id}, e.label + (e.external ? " (outside, staff-level only)" : ""))));
  if (eng) { let want; try { want = sessionStorage.getItem("engine"); } catch {} eng.value = ready.some(e => e.id === want) ? want : S.me.engine_default; eng.onchange = () => { try { sessionStorage.setItem("engine", eng.value); } catch {} }; }
  const send = h("button.round.go", {type: "button", title: "Send", "aria-label": "Send", onclick: () => working ? api("POST", `chats/${c.id}/stop`, {}).catch(() => {}) : go()}, icon("send"));
  const plus = can("add_record") && h("button.round", {type: "button", title: "Add files or a folder", "aria-label": "Add files or a folder", onclick: menu}, icon("plus"));
  const el = h(".box", {}, chips, text, h(".tools", {}, plus, h("span.grow", {}, eng), send));
  const grow = () => { text.style.height = "auto"; text.style.height = Math.min(text.scrollHeight, 260) + "px"; };

  function draw() {
    chips.hidden = !held.length;
    chips.replaceChildren(...held.map(f => h("span.pill", {}, h("span", {}, f.name), h("button", {type: "button", "aria-label": "Remove " + f.name, onclick: () => { held = held.filter(x => x !== f); draw(); }}, "✕"))), held.length ? h("label.row.small.mute", {}, "visible to", lvl) : "");
  }
  const add = (fs, folders = []) => { held.push(...fs); draw(); text.focus(); for (const f of folders) addFolder(f, () => {}); };
  S.take = Object.assign(add, {el});
  const hide = () => { pop?.remove(); pop = null; };
  function show(items, at, named) {
    hide(); if (!items.length) return;
    sel = 0; pop = h(".pop", {style: at}, items.map((i, k) => h("button" + (k ? "" : ".on"), {type: "button", onmousedown: e => { e.preventDefault(); hide(); i.do(); }}, i.title, i.sub && h("small", {}, i.sub)))); pop.items = items; pop.named = named; el.append(pop);
  }
  function menu() {
    if (pop) return hide();
    show([{title: "Files", sub: "Documents, meeting notes, data", do: () => chooseFiles(f => add(f))}, {title: "A folder from this computer", sub: "Lists everything, reads the documents", do: () => chooseFolder(f => addFolder(f, () => {}))},
      can("manage_bots") && {title: "Mount a folder", sub: "Google Drive or a server. Read where it is, never changed", do: () => mountFolder(() => S.drawSide())}, {title: "Paste a meeting note", sub: "Becomes tasks and decisions to confirm", do: pasteNote}].filter(Boolean), "bottom:54px;left:4px");
    const off = e => { if (!el.contains(e.target)) { hide(); document.removeEventListener("mousedown", off); } }; document.addEventListener("mousedown", off);
  }
  // "@" points at a file, task, meeting or decision by name
  let wait; const mention = () => {
    const m = text.value.slice(0, text.selectionStart).match(/(?:^|\s)@([^\s@][^@\n]{0,40})$/); clearTimeout(wait);
    if (!m) return hide();
    wait = setTimeout(async () => {
      const hits = await api("GET", "search?n=7&q=" + enc(m[1])).catch(() => []);
      show(hits.map(x => ({title: x.title, sub: `${x.kind} ${x.where || x.note || ""}`, do: () => { const p = text.selectionStart, s = p - m[1].length - 1, put = `${x.title} [${x.id}] `; text.value = text.value.slice(0, s) + put + text.value.slice(p); text.selectionStart = text.selectionEnd = s + put.length; text.focus(); grow(); }})), "bottom:100%;left:4px;max-width:min(560px,90vw)", true);
    }, 160);
  };
  text.addEventListener("input", () => { grow(); mention(); });
  text.addEventListener("blur", () => setTimeout(() => { if (pop?.named) hide(); }, 150));
  text.addEventListener("paste", e => { if (e.clipboardData.files.length && can("add_record")) { e.preventDefault(); add([...e.clipboardData.files]); } });
  text.addEventListener("keydown", e => {
    if (pop && ["ArrowDown", "ArrowUp"].includes(e.key)) { e.preventDefault(); const b = [...pop.children]; b[sel].classList.remove("on"); sel = (sel + (e.key === "ArrowDown" ? 1 : b.length - 1)) % b.length; b[sel].classList.add("on"); b[sel].scrollIntoView({block: "nearest"}); }
    else if (pop && (e.key === "Enter" || e.key === "Tab")) { e.preventDefault(); const i = pop.items[sel]; hide(); i.do(); }
    else if (e.key === "Escape") hide();
    else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); }
  });

  const go = run(async () => {
    const said = text.value.trim(), files = held;
    if (working) return toast("I am still answering. You can press stop.");
    if (!said && !files.length) return;
    let chat = c, talk = el.talk;
    if (!chat) {                                                  // from the home screen: open the new chat, then send there
      chat = await api("POST", "chats", {});
      await S.go("chat", chat.id);
      for (let i = 0; i < 40 && !(talk = document.querySelector(".talk")); i++) await new Promise(r => setTimeout(r, 100));   // a slow link can leave the new page a moment behind
      if (!talk) throw new Error("The chat did not open. Press New chat and try again.");
    }
    const box = talk.querySelector(".box");
    busy.add(chat.id);
    text.value = ""; held = []; draw(); grow(); if (box !== el) box.setBusy(true); el.setBusy(true);
    talk.flow.querySelector(":scope>p")?.remove();
    const mine = h(".m.me", {}, said && h(".say", {}, said)), steps = h(".steps"), state = h("div", {}, dots()), live = h(".m.agent", {}, steps, state);
    talk.flow.append(mine, live); talk.down();
    const attached = [], failed = [], line = s => { steps.append(stepLine(chat, s)); talk.down(); };
    try {
      for (const [i, f] of files.entries()) {
        state.replaceChildren(dots(`Reading ${f.name}` + (files.length > 1 ? ` (${i + 1} of ${files.length})` : "")));
        try { const r = await upload(f, {name: f.name, access: lvl.value}); attached.push({id: r.id, text: r.text, undo: r.undo}); line({say: `${r.title}. ${r.text}`}); }
        catch (e) { failed.push(f.name); line({say: `${f.name}: ${e.message}`, ok: false}); }
      }
      if (!said && !attached.length) { state.remove(); return; }
      state.replaceChildren(dots());
      const r = await fetch(`/api/chats/${chat.id}/send`, {method: "POST", headers: {"X-Key": S.key}, body: JSON.stringify({text: said, attached, engine: eng ? eng.value : ""})});
      if (!r.ok) throw new Error((await r.json().catch(() => ({}))).error || "Something went wrong");
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "", end = null, endAt = null;
      for (let x; !(x = await rd.read()).done;) {
        buf += dec.decode(x.value, {stream: true});
        const parts = buf.split("\n"); buf = parts.pop();
        for (const p of parts.filter(Boolean)) {
          const e = JSON.parse(p);
          if (e.type === "step") line(e);
          else if (e.type === "thinking") state.replaceChildren(dots(e.note));
          else if (e.type === "done") { end = e.message; endAt = e.index; }
          else if (e.type === "error") throw new Error(e.error);
          else if (e.type === "title") S.drawSide();
        }
      }
      if (!end) throw new Error("The connection dropped. The answer will be here when you reopen this chat.");
      mine.replaceWith(message(chat, {role: "user", text: said, attached: attached.map((a, i) => ({id: a.id, title: files.filter(f => !failed.includes(f.name))[i]?.name || a.id, kind: "added", say: a.text, undo: a.undo}))}));
      live.replaceWith(message(chat, end, endAt)); talk.down();
    } catch (e) { state.replaceChildren(h("p", {style: "color:var(--bad)"}, e.message)); const ta = talk?.querySelector("textarea"); if (said && ta && !ta.value) ta.value = said; }
    finally { busy.delete(chat.id); box.setBusy(false); el.setBusy(false); S.drawSide(); box.querySelector("textarea")?.focus(); }
  });
  el.setBusy = on => { working = on; send.replaceChildren(icon(on ? "stop" : "send")); send.title = on ? "Stop" : "Send"; send.setAttribute("aria-label", send.title); };
  el.ask = t => { text.value = t; go(); };
  draw(); setTimeout(() => { if (document.contains(text) && innerWidth > 860) text.focus(); grow(); });
  return el;
}

export function pasteNote(done) {
  const title = h("input", {placeholder: "Bedrock weekly"}), body = h("textarea", {style: "min-height:220px", placeholder: "Paste the whole note, including Next steps"}), lvl = levels("staff");
  const d = dialog("Paste a meeting note", field("Meeting", title), field("Note", body), field("Who can see it", lvl, "Notes that mention pay, hiring or legal matters are set to C-suite only by themselves."),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => {
      const r = await api("POST", "notes", {title: title.value, text: body.value, access: lvl.value}); closeAll();
      toast(r.text, {action: r.undo && run(async () => { await api("POST", "undo/" + r.undo, {}); toast("Put back as it was"); S.refresh(); }), label: "Undo"});
      typeof done === "function" ? done(r) : S.openItem(r.id);
    })}, "Read it"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}
