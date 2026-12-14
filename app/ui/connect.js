// Connect: your own agent (Claude Code, Codex, Orca, Hermes), the AI that answers here, and messages out.
import {S, h, api, toast, run, copy, command, dialog, sheet, sure, field, pick, levels, can, ago, empty} from "./lib.js";
import {head} from "./data.js";

const a = (href, text) => h("a", {href, target: "_blank", rel: "noopener noreferrer"}, text), url = () => location.origin + "/mcp";
const claude = key => `claude mcp add --scope user --transport http crescer ${url()} --header "Authorization: Bearer ${key}"`;
// What to paste, per tool. The key is already in it, so there is nothing to fill in.
const TOOLS = {
  "Claude Code": key => [h("p", {}, "Paste this in a terminal and press Enter."), command(claude(key)), h("p.small.mute", {}, "It then works in every folder you open, with your own Claude subscription.")],
  "Codex": key => [h("p", {}, "Add these lines at the end of the file ", h("code", {}, ".codex/config.toml"), " in your home folder, then restart Codex."), command(`[mcp_servers.crescer]\nurl = "${url()}"\nhttp_headers = { "Authorization" = "Bearer ${key}" }`), h("p.small.mute", {}, "On Windows the file is C:\\Users\\your name\\.codex\\config.toml. Create it if it is not there. Uses your own ChatGPT subscription.")],
  "Orca": key => [h("p", {}, "Orca runs Claude Code or Codex. Open a terminal in Orca and paste this once for Claude Code."), command(claude(key)), h("p.small.mute", {}, "Using Codex in Orca? Choose Codex above instead.")],
  "Hermes": key => [h("p", {}, "Paste this in a terminal."), command(`hermes mcp add crescer --url ${url()} --auth header`), h("p", {}, "It asks three things. Press Enter, then paste this key, then press Enter again."), command(key)],
  "Another tool": key => [h("p", {}, "Any tool that speaks MCP can connect. Most take this form."), command(JSON.stringify({mcpServers: {crescer: {type: "http", url: url(), headers: {Authorization: "Bearer " + key}}}}, null, 2))],
};

function agentSetup(tool, again) {
  const out = h(".stack"), d = dialog("Connect " + tool, out);
  const start = run(async () => {
    const k = await api("POST", "agents", {label: tool}), state = h(".row.small", {}, h("span.think", {}, h("i"), h("i"), h("i")), "Waiting for it to connect");
    out.replaceChildren(...TOOLS[tool](k.key), h("p", {}, "Then ask it: ", h("button.link", {onclick: () => copy("What are my open tasks in Crescer?")}, "What are my open tasks in Crescer?")), state, h("p.small.mute", {}, "This key is yours and is shown only now. Anyone holding it can read what you can read, up to staff level. Remove it on this page at any time."), h("button.btn", {style: "justify-self:start", onclick: () => { d.close(); again(); }}, "Done"));
    const t = setInterval(async () => {
      if (!document.contains(state)) return clearInterval(t);
      const c = await api("GET", "connect").catch(() => null); if (!c?.agents.find(x => x.id === k.id)?.used) return;
      clearInterval(t); state.replaceChildren(h("span.tick.on", {}, "✓"), h("b", {}, tool + " is connected"));
    }, 3000);
  });
  start();
}

const KEYS = {claude: ["https://platform.claude.com/settings/keys", "Claude Console", "starts with sk-ant-"], codex: ["https://platform.openai.com/api-keys", "OpenAI dashboard", "starts with sk-"]};
function engineSetup(e) {
  if (e.id === "local") {
    const u = h("input", {placeholder: "http://<model-server-address>:11434", spellcheck: "false"}), d = dialog("A model on our network", h("p", {}, "Ollama, vLLM, LM Studio or anything that speaks the same protocol. Paste its address."), field("Address", u, "It must be on our own network or Tailscale."),
      h(".row", {}, h("button.btn.go", {onclick: run(async () => { const r = await api("PUT", "engines/local", {url: u.value}); d.close(); toast(`Connected. It is running ${r.model || "a model"}.`); S.reload(); })}, "Connect"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
    return;
  }
  const [link, place, hint] = KEYS[e.id], key = h("input", {type: "password", autocomplete: "off", placeholder: hint}), agree = h("input", {type: "checkbox"});
  const d = dialog("Connect " + e.label, h("ol.steps-n", {}, h("li", {}, "Open the ", a(link, place), " with the company account and create a key."), h("li", {}, "Paste it here.")), field("API key", key),
    h("label.c", {}, agree, h("span", {}, `I agree that questions, and staff-level material needed to answer them, are sent to ${e.label}. C-suite and leads-only material is never sent.`)),
    h("p.small.mute", {}, "This is paid per use and serves the whole team. Your personal Claude or ChatGPT subscription cannot be shared this way. To use that, connect your own agent at the top of this page."),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { const r = await api("PUT", "engines/" + e.id, {api_key: key.value, agree: agree.checked}); d.close(); toast(`${e.label} is connected (${r.model})`); S.reload(); })}, "Connect"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

function engineRow(e, def) {
  const model = e.ready && e.id !== "local" && e.models.length > 1 && pick(e.models, e.model, {"aria-label": "Model", style: "width:auto;max-width:230px", onchange: run(async x => { await api("PUT", "engines/" + e.id, {model: x.target.value, agree: true}); toast("Saved"); S.reload(); })});
  return h(".way", {}, h("div", {}, h(".row", {}, h("h3", {}, e.label), e.ready ? h("span.pill.ok", {}, "Ready") : h("span.pill", {}, e.why === "not connected" || e.why === "no address set" ? "Not connected" : "Not answering"), e.external && h("span.pill.warn", {}, "Outside the company"), def === e.id && h("span.pill.act", {}, "Answers by default")),
    h("p", {}, e.about, e.ready && e.model ? ` Running ${e.model}.` : e.why && !["not connected", "no address set"].includes(e.why) ? " " + e.why.charAt(0).toUpperCase() + e.why.slice(1) + "." : "")),
    h(".row", {}, model, e.ready && def !== e.id && h("button.btn", {onclick: run(async () => { await api("POST", `engines/${e.id}/default`, {}); toast(`${e.label} now answers by default`); S.reload(); })}, "Use by default"),
      e.id !== "vllm" && (e.why === "not connected" || e.why === "no address set" ? h("button.btn", {onclick: () => engineSetup(e)}, "Connect") : h("button.btn.quiet", {onclick: () => sure(`Disconnect ${e.label}?`, "Its key is deleted from this server. Chats and bots use another AI from now on.", "Disconnect", async () => { await api("DELETE", "engines/" + e.id); S.reload(); })}, "Disconnect")),
      e.id === "vllm" && !e.ready && h("button.btn", {onclick: run(async () => { await api("GET", "connect?fresh=1"); S.reload(); })}, "Try again")));
}

function channelSetup(c, events) {
  const inputs = c.fields.map(f => [f, h("input", {type: f.secret ? "password" : "text", autocomplete: "off", value: f.secret ? "" : c.config[f.key] || "", placeholder: f.secret && c.on ? "saved, leave empty to keep it" : f.hint || ""})]), lvl = levels(c.max_access), ev = Object.entries(events).map(([k, t]) => [k, h("input", {type: "checkbox", checked: c.events.includes(k)}), t]);
  const d = dialog((c.on ? "Change " : "Connect ") + c.label, h("ol.steps-n", {}, c.steps.map(s => h("li", {}, s))), a(c.link, "Open " + new URL(c.link).hostname), ...inputs.map(([f, i]) => field(f.label, i)), field("People reading it are", lvl, "Nothing above this level is ever sent there."), h(".stack.tight", {}, h("b.small", {}, "Send"), ev.map(([, i, t]) => h("label.c", {}, i, t))),
    h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("PUT", "channels/" + c.id, {...Object.fromEntries(inputs.map(([f, i]) => [f.key, i.value])), max_access: lvl.value, events: ev.filter(([, i]) => i.checked).map(([k]) => k)}); d.close(); toast(`${c.label} is connected. A test message was sent.`); S.refresh(); })}, c.on ? "Save and test" : "Connect and test"), h("button.btn", {onclick: () => d.close()}, "Cancel"),
      c.on && h("button.btn.bad", {style: "margin-left:auto", onclick: () => sure(`Disconnect ${c.label}?`, "Its token is deleted from this server.", "Disconnect", async () => { await api("DELETE", "channels/" + c.id); S.refresh(); })}, "Disconnect")));
}

export async function connectView() {
  const c = await api("GET", "connect"), boss = can("manage_bots"), again = () => S.refresh();
  return h(".page", {}, head("Connect", "Bring your own agent, choose the AI that answers here, and decide where messages go."),
    h("section.panel", {}, h("h2", {}, "Use your own agent"), h("p.mute", {}, "Ask about company files, tasks and decisions from the tool you already work in, on your own subscription. One paste."), h(".row", {}, Object.keys(TOOLS).map(t => h("button.btn", {onclick: () => agentSetup(t, again)}, t))),
      c.agents.length > 0 && h("div", {}, c.agents.map(k => h(".item", {}, h("div", {}, h("b", {}, k.label), h("p", {}, k.used ? "Last used " + ago(k.used) : "Not used yet")), h("button.btn.small", {onclick: () => sure("Remove this connection?", `${k.label} can no longer read anything here.`, "Remove", async () => { await api("DELETE", "agents/" + k.id); again(); })}, "Remove"))))),
    boss ? h("section", {}, h("h2", {style: "margin-bottom:12px"}, "The AI that answers here"), c.engines.map(e => engineRow(e, c.default)),
      h(".way", {}, h("div", {}, h("h3", {}, "Let it read meeting notes"), h("p", {}, "Off: tasks are taken from the Next steps part by fixed rules. On: the company model also reads the whole note. Only a model on our own machines is used for this.")), h("label.c", {}, h("input", {type: "checkbox", checked: c.notes_ai, onchange: run(async e => { await api("POST", "notes-ai", {on: e.target.checked}); toast("Saved"); })}), "On"))) : h("section", {}, h("h2", {style: "margin-bottom:8px"}, "The AI that answers here"), h("p.mute", {}, S.me.engines.some(e => e.ready) ? `Connected: ${S.me.engines.filter(e => e.ready).map(e => e.label).join(", ")}. The C-suite manages this.` : "No AI is connected yet. The C-suite can connect one.")),
    boss && h("section", {}, h("h2", {style: "margin-bottom:12px"}, "Messages out"), c.channels.map(x => h(".way", {}, h("div", {}, h(".row", {}, h("h3", {}, x.label), x.on && h("span.pill.ok", {}, "Connected")), h("p", {}, x.on ? `Gets: ${x.events.map(e => c.channel_events[e].toLowerCase()).join(", ") || "only messages you confirm"}. Up to ${S.me.levels[x.max_access].toLowerCase()} level.` : "The daily brief and new tasks, sent there. The agent never reads messages from it.")), h("button.btn", {onclick: () => channelSetup(x, c.channel_events)}, x.on ? "Change" : "Connect")))),
    h("section", {}, h("h2", {style: "margin-bottom:8px"}, "Files, servers and Google Drive"), h("p.mute", {style: "margin-bottom:12px"}, "Those are on their own page."), h("button.btn", {onclick: () => S.go("data")}, "Add data")));
}
