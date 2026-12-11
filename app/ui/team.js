// Team: who is here, what they may do, and their sign-in links.
import {S, h, toast, api, run, command, dialog, sure, field, pick, can, face} from "./lib.js";
import {head} from "./data.js";

const MAY = {"c-suite": "Everything, including people, bots and connections", lead: "Adds files and notes, gives tasks to members and labellers", member: "Asks, sees the board, updates their own tasks", labeller: "Sees and updates only their own tasks"};
const tiers = v => pick(Object.entries(S.me.tiers).map(([k, t]) => [k, t + ": " + MAY[k].charAt(0).toLowerCase() + MAY[k].slice(1)]), v || "member");

function linkFor(name, key) {
  dialog("Sign-in link for " + name, h("p", {}, "Send this to them privately. Opening it signs them in, on any device on Tailscale. It is shown only now."), command(`${location.origin}/#key=${key}`),
    h("p.small.mute", {}, "Whoever has the link is " + name + " to the app. If it goes astray, make a new one and the old one stops working."));
}

function add() {
  const name = h("input", {placeholder: "First name, as it appears in meeting notes"}), title = h("input", {placeholder: "Optional"}), tier = tiers();
  const d = dialog("Add a person", field("Name", name), field("Role", title), field("They may", tier), h(".row", {}, h("button.btn.go", {onclick: run(async () => { const r = await api("POST", "people", {name: name.value, title: title.value, tier: tier.value}); const n = name.value.trim(); await S.reload(); linkFor(n, r.key); })}, "Add"), h("button.btn", {onclick: () => d.close()}, "Cancel")));
}

function edit(p) {
  const name = h("input", {value: p.name}), title = h("input", {value: p.title || ""}), tier = tiers(p.tier), also = h("input", {value: (p.aliases || []).join(", "), placeholder: "Full name, nickname"});
  const d = dialog("Change " + p.name, field("Name", name), field("Role", title), field("They may", tier), field("Also called, in meeting notes", also), h(".row", {}, h("button.btn.go", {onclick: run(async () => { await api("PATCH", "people/" + p.id, {name: name.value.trim(), title: title.value.trim(), tier: tier.value, aliases: also.value.split(",").map(x => x.trim()).filter(Boolean)}); d.close(); toast("Saved"); S.reload(); })}, "Save"), h("button.btn", {onclick: () => d.close()}, "Cancel"),
    h("button.btn" + (p.active === false ? "" : ".bad"), {style: "margin-left:auto", onclick: run(async () => { const set = async on => { await api("PATCH", "people/" + p.id, {active: on}); S.reload(); }; p.active === false ? (await set(true), d.close()) : sure(`Switch off ${p.name}?`, "They are signed out, and any agent they connected stops working. Their tasks stay.", "Switch off", () => set(false)); })}, p.active === false ? "Switch on" : "Switch off")));
}

export async function teamView() {
  const boss = can("manage_people");
  return h(".page", {}, head("Team", "Who is here and what each person may do.", boss && h("button.btn.go", {onclick: add}, "Add a person")),
    ...Object.entries(S.me.tiers).map(([k, t]) => [k, t, S.me.people.filter(p => p.tier === k)]).filter(x => x[2].length).map(([k, t, ps]) => h("section", {}, h("h2", {}, t), h("p.mute", {style: "margin:2px 0 10px"}, MAY[k]),
      ps.map(p => h(".item", {}, h(".row", {}, face(p.id), h("div", {}, h("b", {}, p.name), p.title && h("p", {}, p.title)), p.active === false && h("span.pill", {}, "Off")),
        boss && h(".row", {}, p.active !== false && h("button.btn.small", {onclick: () => sure(`New sign-in link for ${p.name}?`, "Their old key and link stop working at once." + (p.id === S.me.person.id ? " That is you: this browser stays signed in, others need the new link." : ""), "Make a link", async () => { const r = await api("POST", `people/${p.id}/reset-key`, {}); if (p.id === S.me.person.id) S.rekey(r.key); setTimeout(() => linkFor(p.name, r.key)); })}, "New sign-in link"), h("button.btn.small", {onclick: () => edit(p)}, "Change")))))));
}
