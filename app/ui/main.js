// The frame: sign-in, the side menu, moving between pages, and dropping files anywhere.
import {S, h, icon, api, toast, run, field, sure, face, sea, can, closeAll, inRange} from "./lib.js";
import {homeView, chatView} from "./chat.js";
import {dataView, dropped} from "./data.js";
import {boardView, meetingsView, decisionsView} from "./work.js";
import {knowledgeView, openItem} from "./knowledge.js";
import {wikiView} from "./wiki.js";
import {connectView} from "./connect.js";
import {botsView} from "./bots.js";
import {needsView} from "./needs.js";
import {teamView, profile} from "./team.js";

const VIEWS = {home: homeView, needs: needsView, chat: chatView, board: boardView, meetings: meetingsView, decisions: decisionsView, wiki: wikiView, knowledge: knowledgeView, bots: botsView, data: dataView, connect: connectView, team: teamView};
const app = document.getElementById("app"), store = {get: k => { try { return sessionStorage.getItem(k) || localStorage.getItem(k) || ""; } catch { return ""; } }, set: (k, v, keep) => { try { (keep ? localStorage : sessionStorage).setItem(k, v); } catch {} }, drop: k => { try { sessionStorage.removeItem(k); localStorage.removeItem(k); } catch {} }};
let side, main, turn = 0, here = ["home", ""];

// ---- light and dark ----
const dark = on => { document.documentElement.dataset.theme = on ? "dark" : "light"; };
dark(store.get("theme") ? store.get("theme") === "dark" : true);                    // graphite by default; the ◐ button switches to light

// ---- sign in ----
async function enter(key, keep) {
  S.key = key;
  try { S.me = await api("GET", "me"); } catch (e) { S.key = ""; throw new Error(e.message === "please sign in" ? "That key was not accepted. Ask Geoff or Hemanth for a new one." : e.message); }
  store.drop("crescer-key"); store.set("crescer-key", key, keep);
  frame(); read(); await show();
}

function login(problem) {
  const who = h("input", {autocomplete: "username", placeholder: "Your name or email", required: true});
  const key = h("input", {type: "password", autocomplete: "current-password", required: true}), keep = h("input", {type: "checkbox", checked: true}), said = h("p.small", {role: "alert", style: "color:var(--bad)"}, problem || "");
  app.replaceChildren(h(".login", {}, sea(), h("form", {onsubmit: async e => {
    e.preventDefault(); const b = e.currentTarget.querySelector("button"); b.disabled = true; said.textContent = "";
    try {
      S.key = "";
      const {token} = await api("POST", "login", {who: who.value.trim(), secret: key.value.trim()});
      await enter(token, keep.checked);
    } catch (err) { said.textContent = err.message; b.disabled = false; key.select(); }
  }}, h("img.logo", {src: "/ui/logo.svg", alt: "Crescer ai"}),
    h("p.mute", {}, "Sign in with your name and password. Not set one yet? Use the key you were given, then set a password under your profile, Security."),
    field("Name", who), field("Password or key", key), h("label.c", {}, keep, "Keep me signed in on this computer"), said, h("button.btn.go", {type: "submit", style: "justify-content:center"}, "Sign in"))));
  who.focus();
}
S.signOut = () => { const k = S.key; if (k.startsWith("s-")) api("POST", "logout", {}).catch(() => {}); closeAll(); store.drop("crescer-key"); S.key = ""; S.me = null; turn++; login(); };

// ---- frame ----
function frame() {
  side = h("aside.side", {}); main = h("main.main", {tabindex: "-1"});
  app.replaceChildren(h(".frame", {}, h(".top", {}, h("button.round", {"aria-label": "Menu", onclick: () => side.classList.toggle("open")}, icon("menu")), "Crescer"), side, main));
  main.addEventListener("click", () => side.classList.remove("open"));
  S.drawSide();
}

S.drawSide = async () => {
  if (!S.me) return;
  const me = S.me, worker = me.person.tier === "labeller", [chats, waiting] = await Promise.all([api("GET", "chats").catch(() => []), worker ? [] : api("GET", "needs").catch(() => [])]), now = here[0] === "knowledge" ? "wiki" : here[0];
  if (!S.me) return;
  const item = (view, text, pic, n) => h("button" + (now === view ? ".on" : ""), {"aria-current": now === view ? "page" : null, onclick: () => S.go(view)}, icon(pic || view), text, n > 0 && h("span.count", {"aria-label": n + " waiting"}, String(n)));
  const row = c => h(".chatrow" + (now === "chat" && here[1] === c.id ? ".on" : ""), {}, h("button", {onclick: () => S.go("chat", c.id), title: c.title}, h("span", {}, c.title), c.waiting > 0 && h("span.dot.warn", {title: "Waiting for you"})),
    h("button.x", {"aria-label": "Delete chat " + c.title, onclick: () => sure("Delete this chat?", `“${c.title}” is removed. Tasks, files and decisions made in it stay.`, "Delete", async () => { await api("DELETE", "chats/" + c.id); if (here[1] === c.id) await S.go("home"); else S.drawSide(); })}, "✕"));
  const scroll = side.querySelector(".past")?.scrollTop || 0;
  side.replaceChildren(h(".brand", {}, h("img", {src: "/ui/logo.svg", alt: "Crescer ai"})),
    h("button.btn.go.new", {onclick: () => S.go("home")}, icon2("plus"), "New chat"),
    h("nav", {"aria-label": "Pages"}, item("board", worker ? "My tasks" : "Action items"), !worker && [item("needs", "Needs you", "decisions", waiting.filter(x => inRange(x.date)).length), item("meetings", "Meetings"), item("wiki", "Wiki"), item("bots", "Bots")]),
    !worker && h("hr"), !worker && h("nav", {"aria-label": "Set up"}, item("data", "Add data"), item("connect", "Connect"), item("team", "Team")), h("hr"),
    h(".past", {}, chats.length ? [h(".cap", {}, "Chats"), chats.map(row)] : h(".cap", {}, "Your chats will be listed here")),
    h(".who", {}, face(me.person.id), h("button.grow.whoami", {title: "Your profile", onclick: () => S.profile(me.person.id)}, h("b", {}, me.person.name), h(".small.mute", {}, me.tiers[me.person.tier])),
      h("button.btn.quiet.small", {title: "Light or dark", onclick: () => { const on = document.documentElement.dataset.theme !== "dark"; dark(on); store.set("theme", on ? "dark" : "light", true); }}, "◐"), h("button.btn.quiet.small", {onclick: S.signOut}, "Sign out")));
  side.querySelector(".past").scrollTop = scroll;
};
const icon2 = n => { const i = icon(n); i.setAttribute("style", "width:17px;height:17px;stroke:currentColor;fill:none;stroke-width:2;stroke-linecap:round"); return i; };

// ---- pages ----
const read = () => { const [, v, ...a] = location.hash.split("/"); here = VIEWS[v] && (S.me.person.tier !== "labeller" || ["home", "chat", "board"].includes(v)) ? [v, decodeURIComponent(a.join("/"))] : ["home", ""]; };
async function show() {
  const t = ++turn, same = main.dataset.at === here.join("/"), at = main.scrollTop;
  closeAll(); side.classList.remove("open");
  if (!same) setTimeout(() => { if (t === turn && main.dataset.at !== here.join("/")) main.replaceChildren(h(".page", {}, h("span.think", {"aria-label": "Loading"}, h("i"), h("i"), h("i")))); }, 250);
  let el;
  try { el = await VIEWS[here[0]](here[1]); }
  catch (e) { el = h(".page", {}, h("h1", {}, "That did not work"), h("p", {}, e.message), h(".row", {}, h("button.btn.go", {onclick: () => show()}, "Try again"), h("button.btn", {onclick: () => S.go("home")}, "Start page"))); }
  if (t !== turn || !S.me) return;
  main.dataset.at = here.join("/"); main.replaceChildren(el); main.scrollTop = same ? at : 0; el.down?.();
  document.title = here[0] === "home" ? "Crescer" : (el.querySelector("h1")?.textContent || "Chat") + " - Crescer";
  S.drawSide();
}
S.go = (view, arg = "") => { const at = "#/" + view + (arg ? "/" + encodeURIComponent(arg) : ""); if (location.hash !== at) history.pushState(null, "", at); here = [view, arg]; return show(); };
S.refresh = () => show();
S.reload = async () => { S.me = await api("GET", "me"); return show(); };            // after something everyone's menus depend on has changed
const kept = () => { try { return !!localStorage.getItem("crescer-key"); } catch { return false; } };
S.rekey = k => { const keep = kept(); store.drop("crescer-key"); store.set("crescer-key", k, keep); S.key = k; };
S.openItem = run(openItem);
S.profile = run(profile);
addEventListener("popstate", () => { if (S.me) { read(); show(); } });

// ---- files dropped anywhere ----
let veil = null;
const hasFiles = e => [...(e.dataTransfer?.types || [])].includes("Files"), lift = () => { veil?.remove(); veil = null; };
addEventListener("dragover", e => {
  if (!hasFiles(e) || !S.me) return;
  e.preventDefault();
  if (!veil && can("add_record")) document.body.append(veil = h(".drop", {}, h("h1", {}, "Drop to hand it over"), h("p.mute", {}, "Files are read and filed. Folders stay where they are.")));
});
addEventListener("dragleave", e => { if (!e.relatedTarget) lift(); });
addEventListener("drop", async e => {
  if (!hasFiles(e) || !S.me) return;
  e.preventDefault(); lift();
  if (!can("add_record")) return toast("Project leads and the C-suite add files. Ask one of them.", {bad: true});
  const got = await dropped(e.dataTransfer).catch(() => null);
  if (!got || !(got.files.length + got.folders.length)) return toast("Nothing in there could be read", {bad: true});
  if (!S.take?.el || !document.contains(S.take.el)) await S.go("home");               // this page has nowhere to put files, so start a chat with them
  S.take(got.files, got.folders);
});

// ---- start ----
const link = location.hash.match(/^#key=([\w-]+)$/);                                  // a personal sign-in link. The key goes out of the address bar at once
if (link) history.replaceState(null, "", "/");
const key = link ? link[1] : store.get("crescer-key");
if (key) enter(key, !!link || kept()).catch(e => login(e.message)); else login();
