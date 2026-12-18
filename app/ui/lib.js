// Small shared helpers. Everything on screen is built from text nodes, never from raw HTML, so nothing in a note or file can run.
export const S = {me: null, key: "", view: "chat", go: null, refresh: null};

export function h(tag, attrs, ...kids) {
  const [name, ...cls] = tag.split("."), el = document.createElement(name || "div");
  if (cls.length) el.className = cls.join(" ");
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className += " " + v;
    else if (k in el && typeof v !== "string") el[k] = v;
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter(x => x != null && x !== false));
  return el;
}

const NS = "http://www.w3.org/2000/svg";
export function svg(tag, attrs, ...kids) {
  const el = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) k.startsWith("on") ? el.addEventListener(k.slice(2), v) : el.setAttribute(k, v);
  el.append(...kids.flat().filter(x => x != null));
  return el;
}

const ICONS = {
  chat: "M4 5h16v11H9l-5 4z", board: "M4 4h4.5v16H4zM10 4h4.5v10H10zM16 4h4v13h-4z", meetings: "M4 6h16v14H4zM4 10h16M8 3v4M16 3v4", decisions: "M5 12.5l4.5 4.5L19 7",
  knowledge: "M6 6l12 2M6 6l3 12M18 8l-9 10M6 6h.01M18 8h.01M9 18h.01", wiki: "M12 6c-2-2-5-2-8-1v13c3-1 6-1 8 1m0-13c2-2 5-2 8-1v13c-3-1-6-1-8 1M12 6v13",
  bots: "M5 9h14v10H5zM12 9V5M9 13.5v1M15 13.5v1M12 4.5h.01", data: "M12 4v12M7 9l5-5 5 5M4 20h16", connect: "M9 15l6-6M10 6l2-2a4.2 4.2 0 0 1 6 6l-2 2M14 18l-2 2a4.2 4.2 0 0 1-6-6l2-2",
  team: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM3 20c0-3.5 2.5-6 6-6s6 2.5 6 6M16 4.5a3.5 3.5 0 0 1 0 6M17.5 14.5c2.200.8 3.500 2.800 3.500 5.500", plus: "M12 5v14M5 12h14", send: "M12 19V5M6 11l6-6 6 6", stop: "M8 8h8v8H8z", folder: "M3 6h6l2 2.500h10V19H3z", menu: "M4 7h16M4 12h16M4 17h16",
};
export const icon = name => svg("svg", {viewBox: "0 0 24 24", "aria-hidden": "true"}, svg("path", {d: ICONS[name]}));

export async function api(method, path, body) {
  let r;
  try {
    r = await fetch("/api/" + path, {method, headers: {"X-Key": S.key, ...(body !== undefined && {"Content-Type": "application/json"})}, body: body !== undefined ? JSON.stringify(body) : undefined});
  } catch { throw new Error("The app is not answering. Check that you are on Tailscale and try again."); }
  const out = await r.json().catch(() => ({}));
  if (r.status === 401 && S.me) { S.signOut(); throw new Error("Please sign in again."); }
  if (!r.ok) throw new Error(out.error || "Something went wrong");
  return out;
}
export const enc = encodeURIComponent;

export function toast(text, {bad = false, action, label} = {}) {
  let box = document.querySelector(".toasts") || document.body.appendChild(h(".toasts", {role: "status", "aria-live": "polite"}));
  const t = h(".toast" + (bad ? ".bad" : ""), {}, h("span", {}, text), action && h("button", {onclick: () => { t.remove(); action(); }}, label));
  box.append(t);
  setTimeout(() => t.remove(), action ? 9000 : bad ? 7000 : 3800);
}
// Runs a click: shows the error if it fails, and stops a double press.
export const run = fn => async e => {
  const b = e?.currentTarget; e?.preventDefault?.();
  if (b?.dataset?.busy) return;
  if (b?.dataset) b.dataset.busy = "1";
  const sub = b?.tagName === "FORM" ? b.querySelector("button.go") : b?.tagName === "BUTTON" ? b : null, was = sub?.disabled;
  if (sub) sub.disabled = true;
  try { return await fn(e); } catch (err) { toast(err.message, {bad: true}); } finally { if (b?.dataset) delete b.dataset.busy; if (sub) sub.disabled = was; }
};

export async function copy(text) {
  try { await navigator.clipboard.writeText(text); }
  catch {                                                    // browsers only offer the clipboard on https; this older way works on our private address
    const t = h("textarea", {value: text, style: "position:fixed;opacity:0"});
    (document.querySelector(".dlg,.sheet") || document.body).append(t); t.select(); document.execCommand("copy"); t.remove();
  }
  toast("Copied");
}
export const command = text => h(".cmd", {}, h("pre", {}, text), h("button.btn.small", {type: "button", onclick: () => copy(text)}, "Copy"));

// ---- dialogs and the side sheet ----
let closer = null;
function open(cls, title, kids) {
  closer?.();
  const back = document.activeElement, veil = h(".veil", {onclick: () => close()});
  const el = h(cls, {role: "dialog", "aria-modal": "true", "aria-label": title, tabindex: "-1"}, h(".row", {}, h("h2.grow", {}, title), h("button.btn.quiet.small.close", {type: "button", onclick: () => close()}, "Close")), ...kids);
  const esc = e => { if (e.key === "Escape") close(); };
  function close() { veil.remove(); el.remove(); document.removeEventListener("keydown", esc); closer = null; back?.focus?.(); }
  document.addEventListener("keydown", esc);
  document.body.append(veil, el);
  (el.querySelector("input:not([type=checkbox]),textarea,select") || el).focus();
  closer = close;
  return Object.assign(el, {close});
}
export const dialog = (title, ...kids) => open(".dlg", title, kids);
export const sheet = (title, ...kids) => open(".sheet", title, kids);
export const closeAll = () => closer?.();
export const sure = (title, text, label, fn) => {
  const d = dialog(title, h("p", {}, text), h(".row", {}, h("button.btn.go", {onclick: run(async () => { await fn(); d.close(); })}, label), h("button.btn", {onclick: () => d.close()}, "Cancel")));
};

// ---- form parts ----
export const field = (label, input, hint) => h("label.f", {}, label, input, hint && h("small", {}, hint));
export const pick = (opts, value, attrs) => { const s = h("select", attrs, opts.map(o => { const [v, t] = Array.isArray(o) ? o : [o, o]; return h("option", {value: v}, t); })); s.value = value ?? opts[0]?.[0] ?? ""; return s; };
export const levels = (value, attrs) => pick(["all", "staff", "leads", "exec-only"].filter((l, i) => i <= S.me.clearance).map(l => [l, S.me.levels[l]]), value, attrs);
export const projects = value => pick([["", "No project"], ...S.me.projects], value || "");
// Approved topics as buttons to switch on and off. `.values()` gives the chosen ones.
export function topicPick(chosen = []) {
  const on = new Set(chosen), el = h(".row", {style: "gap:6px"}, S.me.topics.map(t => { const b = h("button.btn.small" + (on.has(t) ? ".on" : ""), {type: "button", "aria-pressed": String(on.has(t)), onclick: () => { on.has(t) ? on.delete(t) : on.add(t); b.classList.toggle("on", on.has(t)); b.setAttribute("aria-pressed", String(on.has(t))); }}, t); return b; }));
  return Object.assign(el, {values: () => [...on]});
}
export const can = what => S.me.can.includes(what);
export const person = id => S.me.people.find(p => p.id === id)?.name || (id === "unassigned" || !id ? "Nobody yet" : id);
export const face = (id, small) => h("span.face" + (small ? ".s" : ""), {title: person(id)}, id && id !== "unassigned" ? person(id).slice(0, 2) : "?");
// A saved time is the server's wall clock. Without its offset a browser elsewhere reads it as its own and is hours out.
export const at = iso => new Date(/T[\d:.]+$/.test(iso) ? iso + (S.me?.utc_offset || "") : iso);
// The time zone in someone's profile, else this browser's. A name the browser does not know falls back to the browser's own.
export const zone = id => {
  const z = (id ? S.me.people.find(p => p.id === id) : S.me?.person)?.timezone;
  try { return z ? (new Intl.DateTimeFormat(undefined, {timeZone: z}), z) : undefined; } catch { return undefined; }
};
// A moment, as a clock in the reader's own time zone shows it ("17 Dec, 9:42 pm IST"), or in person `id`'s zone.
export const when = (iso, id, opts = {}) => iso ? at(iso).toLocaleString(undefined, {day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: zone(id), timeZoneName: "short", ...opts}) : "";
export const ago = iso => {
  if (!iso) return "";
  const d = at(iso), s = (Date.now() - d) / 1000;
  return s < 60 ? "just now" : s < 3600 ? Math.floor(s / 60) + " min ago" : s < 86400 ? Math.floor(s / 3600) + " h ago" : d.toLocaleDateString(undefined, {day: "numeric", month: "short", timeZone: zone()});
};
export const day = iso => iso ? new Date(iso + "T12:00").toLocaleDateString(undefined, {weekday: "short", day: "numeric", month: "short"}) : "";
export const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };
export const many = (n, w) => `${n.toLocaleString()} ${w}${n === 1 ? "" : "s"}`;
export const empty = (text, ...kids) => h(".stack.tight", {style: "padding:26px 0;justify-items:start"}, h("p.mute", {}, text), ...kids);

// ---- how far back the action items and Needs you look. Kept on this computer, one choice for both ----
const RANGES = [["14", "Last 2 weeks"], ["30", "Last month"], ["90", "Last 3 months"], ["all", "All time"], ["custom", "Date range"]];
const range = () => { try { return {r: "30", ...JSON.parse(localStorage.getItem("crescer-range"))}; } catch { return {r: "30"}; } };
const daysBefore = n => new Date(Date.parse(today()) - n * 864e5).toISOString().slice(0, 10);
// Something with no date is always shown. Work that is not yet due stays, however old it is, unless exact dates were picked.
export function inRange(date, due) {
  const {r, from, to} = range();
  if (r === "all") return true;
  if (r === "custom") return !date || (!from || date >= from) && (!to || date <= to);
  return !date || date >= daysBefore(Number(r)) || !!due && due >= today();
}
export function rangePick(changed) {
  const now = range(), keep = more => { try { localStorage.setItem("crescer-range", JSON.stringify({...range(), ...more})); } catch {} changed(); };
  const date = (key, label) => h("input", {type: "date", value: now[key] || "", "aria-label": label, style: "width:auto", onchange: e => keep({[key]: e.target.value})});
  return h(".row", {}, pick(RANGES, now.r, {"aria-label": "Period", style: "width:auto", onchange: e => keep({r: e.target.value})}),
    now.r === "custom" && [date("from", "From date"), h("span.mute", {}, "to"), date("to", "To date")]);
}

// ---- text with light formatting: paragraphs, lists, bold, code, tables, links, and [ids] that open the item ----
const TOKEN = /\[(src-\d+:[^\]\n]{1,400}|(?:problem|method|tool|client|project):[a-z0-9]+(?:-[a-z0-9]+)*|(?:task|mtg|dr|doc|exp|dst|rpt|cod|oth|ans|note)-\d{4}|D-\d{3,}|src-\d+)\]|\b((?:task|mtg|dr|doc|exp|dst|rpt|cod|oth|ans|note)-\d{4}|D-\d{3,})\b|\*\*(.+?)\*\*|`([^`\n]+)`|(https?:\/\/[^\s)<>\]]+)/g;
export function inline(text) {
  const out = []; let at = 0;
  for (const m of text.matchAll(TOKEN)) {
    if (m.index > at) out.push(text.slice(at, m.index));
    const id = m[1] || m[2];
    out.push(id ? h("button.ref", {onclick: () => S.openItem(id), title: "Open " + id}, id.includes(":") ? id.split("/").pop().split(":").pop() : id)
      : m[3] ? h("b", {}, inline(m[3])) : m[4] ? h("code", {}, m[4]) : h("a", {href: m[5], target: "_blank", rel: "noopener noreferrer"}, m[5].length > 60 ? m[5].slice(0, 57) + "..." : m[5]));
    at = m.index + m[0].length;
  }
  if (at < text.length) out.push(text.slice(at));
  return out;
}
export function md(text) {
  const out = [], lines = String(text || "").replace(/\r/g, "").split("\n"); let i = 0, p = [];
  const flush = () => { if (p.length) out.push(h("p", {}, p.flatMap((l, k) => k ? [h("br"), ...inline(l)] : inline(l)))); p = []; };
  while (i < lines.length) {
    const l = lines[i];
    if (/^\s*```/.test(l)) { flush(); const c = []; while (++i < lines.length && !/^\s*```/.test(lines[i])) c.push(lines[i]); i++; out.push(h("pre", {}, h("code", {}, c.join("\n")))); continue; }
    const li = /^\s*([-*•]|\d+[.)])\s+(.*)$/;
    if (li.test(l)) {
      flush(); const num = /\d/.test(l.match(li)[1]), items = [];
      while (i < lines.length && li.test(lines[i])) items.push(h("li", {}, inline(lines[i++].match(li)[2])));
      out.push(h(num ? "ol" : "ul", {}, items)); continue;
    }
    if (/^\s*\|.*\|\s*$/.test(l) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || "")) {
      flush(); const cells = r => r.trim().slice(1, -1).split("|").map(c => c.trim()), rows = [h("tr", {}, cells(l).map(c => h("th", {}, inline(c))))]; i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(h("tr", {}, cells(lines[i++]).map(c => h("td", {}, inline(c)))));
      out.push(h("table", {}, rows)); continue;
    }
    const hd = l.match(/^\\?#{1,5}\s+(.*)$/);
    if (hd) { flush(); out.push(h("h3", {}, inline(hd[1].replace(/\*\*/g, "")))); } else if (!l.trim()) flush(); else p.push(l);
    i++;
  }
  flush();
  return out;
}

// Depth contours with soundings, drawn fresh each time. The quiet part of the chart.
export function sea() {
  const W = 1400, H = 900, out = [], cx = W * .5, cy = H * .46, ph = [.4, 1.7, 3.1].map(x => x + Math.random() * .6);
  for (let k = 0; k < 11; k++) {
    const pts = [], R = 190 + k * 66;
    for (let a = 0; a <= 72; a++) {
      const t = a / 72 * Math.PI * 2, r = R * (1 + .085 * Math.sin(3 * t + ph[0]) + .055 * Math.sin(5 * t + ph[1] + k * .12) + .03 * Math.sin(8 * t + ph[2]));
      pts.push([(cx + r * 1.3 * Math.cos(t)).toFixed(1), (cy + r * .86 * Math.sin(t)).toFixed(1)]);
    }
    out.push(svg("path", {d: "M" + pts.map(p => p.join(" ")).join("L") + "Z", opacity: (.95 - k * .055).toFixed(2)}));
    const [x, y] = pts[(k * 17 + 5) % 72], t = svg("text", {x, y}); t.textContent = String(4 + k * 3); out.push(t);
  }
  return svg("svg", {class: "sea", viewBox: `0 0 ${W} ${H}`, preserveAspectRatio: "xMidYMid slice", "aria-hidden": "true"}, out);
}
