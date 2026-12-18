// Team: who is here, what they may do, and their sign-in links.
import {S, h, toast, api, run, command, dialog, sheet, sure, field, pick, can, face, zone} from "./lib.js";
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
      ps.map(p => h(".item", {}, h(".row", {}, face(p.id), h("button.whoami", {onclick: () => S.profile(p.id), title: "Profile"}, h("b", {}, p.name), p.title && h("p", {}, p.title), h("p.small.mute", {}, place(p.timezone))), p.active === false && h("span.pill", {}, "Off")),
        boss && h(".row", {}, p.active !== false && h("button.btn.small", {onclick: () => sure(`New sign-in link for ${p.name}?`, "Their old key and link stop working at once." + (p.id === S.me.person.id ? " That is you: this browser stays signed in, others need the new link." : ""), "Make a link", async () => { const r = await api("POST", `people/${p.id}/reset-key`, {}); if (p.id === S.me.person.id) S.rekey(r.key); setTimeout(() => linkFor(p.name, r.key)); })}, "New sign-in link"), h("button.btn.small", {onclick: () => edit(p)}, "Change")))))));
}

// A person's profile: who they are and the time where they are. Their own time zone is theirs to set; the C-suite may set anyone's.
const place = tz => tz ? tz.split("/").at(-1).replace(/_/g, " ") + " time" : "Time zone not set";
// WHY: Chrome still lists some zones by old names (Asia/Calcutta). People look for the current ones.
const RENAMED = {"Asia/Calcutta": "Asia/Kolkata", "Europe/Kiev": "Europe/Kyiv", "Asia/Saigon": "Asia/Ho_Chi_Minh", "Asia/Katmandu": "Asia/Kathmandu", "Asia/Rangoon": "Asia/Yangon"};
const ZONES = (() => { let all; try { all = Intl.supportedValuesOf("timeZone"); } catch { all = ["UTC", "America/Detroit", "America/Los_Angeles"]; } return [...new Set([...all.map(z => RENAMED[z] || z), "Asia/Kolkata"])].sort(); })();
export function profile(id) {
  const p = S.me.people.find(x => x.id === id);
  if (!p) return toast("That person is not on the team list", {bad: true});
  const local = () => new Date().toLocaleTimeString(undefined, {hour: "numeric", minute: "2-digit", timeZone: zone(p.id), timeZoneName: "short"});
  const clock = h("dd", {}, local()), tick = setInterval(() => clock.isConnected ? clock.textContent = local() : clearInterval(tick), 20000);
  const mayEdit = p.id === S.me.person.id || can("manage_people");
  const tz = mayEdit && pick([["", "Not set (use this browser's)"], ...[...new Set([...ZONES, ...(p.timezone ? [p.timezone] : [])])].map(z => [z, z.replace(/_/g, " ")])], p.timezone || "", {"aria-label": "Time zone"});
  sheet(p.name, h(".row", {}, face(p.id), h("span.pill", {}, S.me.tiers[p.tier]), p.active === false && h("span.pill", {}, "Off")),
    h("dl.facts", {}, p.title && [h("dt", {}, "Role"), h("dd", {}, p.title)], p.email && [h("dt", {}, "Email"), h("dd", {}, p.email)],
      p.projects?.length > 0 && [h("dt", {}, "Projects"), h("dd", {}, p.projects.join(", "))],
      h("dt", {}, "Time zone"), h("dd", {}, p.timezone ? p.timezone.replace(/_/g, " ") : "Not set"), h("dt", {}, "Their time now"), clock),
    mayEdit && h("form.stack", {onsubmit: run(async () => {
      await api("PATCH", "people/" + p.id, {timezone: tz.value}); toast("Saved"); await S.reload();
    })}, field("Time zone", tz, "Times in the app are shown in this zone, so an update made in Detroit reads right in India."), h(".row", {}, h("button.btn.go", {type: "submit"}, "Save"))),
    p.id === S.me.person.id && security());
}

// Only on your own profile. The password goes to the server once and is kept there as a one-way hash: nobody can read it back.
function security() {
  const box = h("section.stack", {}, h("h3", {}, "Security"), h("p.small.mute", {}, "Checking..."));
  api("GET", "me/security").then(s => {
    const current = h("input", {type: "password", autocomplete: "current-password"});
    const fresh = h("input", {type: "password", autocomplete: "new-password", minlength: s.min, required: true});
    const again = h("input", {type: "password", autocomplete: "new-password", required: true});
    box.replaceChildren(h("h3", {}, "Security"),
      h("p.small.mute", {}, s.password_set ? "You have your own password. Nobody else can see it, the C-suite included. If you forget it, ask the C-suite for a new key; that removes the old password."
        : "You sign in with the key you were given. Set your own password: after that the key stops working, and nobody else can see the password, the C-suite included."),
      h("form.stack", {onsubmit: run(async () => {
        if (fresh.value !== again.value) throw new Error("The two new passwords do not match");
        const {token} = await api("POST", "me/password", {current: current.value, new: fresh.value});
        S.rekey(token); toast("Password saved. Other devices are signed out.");
        current.value = fresh.value = again.value = "";
      })}, s.password_set && field("Current password", current), field("New password", fresh, `At least ${s.min} characters.`), field("New password again", again),
        h(".row", {}, h("button.btn.go", {type: "submit"}, s.password_set ? "Change password" : "Set password"))));
  }).catch(e => box.replaceChildren(h("h3", {}, "Security"), h("p.small", {}, e.message)));
  return box;
}
