// Needs you: everything waiting for this person in one list, each with its buttons right there.
import {S, h, api, toast, run, empty, sure, dialog, field, pick} from "./lib.js";
import {head} from "./data.js";
import {confirmDraft} from "./work.js";
import {addTag} from "./knowledge.js";

const NAME = {decision: "Decision", task: "Board item", tag: "New tag", library: "Library proposal"};

export async function needsView() {
  const items = await api("GET", "needs");
  const again = () => S.refresh();
  const review = async (x, approve, feedback = "") => {
    const result = await api("POST", "library/proposals/" + x.id + "/review", {approve, feedback});
    toast(approve ? "Published to the library" : "Proposal dismissed", {label: "Undo", action: result.undo && run(async () => {
      await api("POST", "undo/" + result.undo, {}); toast("Put back as it was"); again();
    })});
    again();
  };
  const dismiss = x => {
    const reason = pick([["", "Choose a reason"], ...x.feedback_reasons.map(r => [r.id, r.label])], "", {required: true});
    const d = dialog("Reject library proposal", h("form.stack", {onsubmit: run(async () => {
      await review(x, false, reason.value);
      d.close();
    })}, field("Reason", reason, "The librarian uses this reason on later runs."),
    h(".row", {}, h("button.btn.go", {type: "submit"}, "Reject"), h("button.btn", {type: "button", onclick: () => d.close()}, "Cancel"))));
  };
  const buttons = x => x.kind === "decision" ? [h("button.btn.go.small", {onclick: () => confirmDraft(x.draft)}, "Check and confirm"), h("button.btn.small", {onclick: () => S.openItem(x.id)}, "Open")]
    : x.kind === "task" ? [h("button.btn.go.small", {onclick: run(async () => { await api("PATCH", "tasks/" + x.id, {review: "reviewed"}); toast("Marked as checked"); again(); })}, "Looks right"), h("button.btn.small", {onclick: () => S.openItem(x.id)}, "Change")]
    : x.kind === "library" ? [h("button.btn.small", {onclick: () => S.openItem(x.source)}, "Open source"),
      h("button.btn.go.small", {onclick: () => sure("Publish to the library?", "This files the proposed pages and relationships shown here.", "Publish", () => review(x, true))}, "Publish"),
      h("button.btn.small", {onclick: () => dismiss(x)}, "Reject")]
    : [h("button.btn.go.small", {onclick: () => addTag(x.title, x.tag_kind)}, "Approve")];
  const row = x => h(".item", {}, h("div", {}, h(".row", {}, h("b", {}, x.title), h("span.pill", {}, NAME[x.kind]), x.mine && h("span.pill.warn", {}, "Yours")), h("p", {}, x.why),
    x.quote && h("p.small.mute", {}, "“" + x.quote + "”"), x.kind === "library" && h("ul", {}, x.links.map(link => h("li", {},
      h("b", {}, link.from + " · " + link.kind + " · " + link.to), h("p.small.mute", {}, "“" + link.quote + "”" + (link.date ? " (" + link.date + ")" : "")))))), h(".row", {}, buttons(x)));
  return h(".page", {}, head("Needs you", "Reviews and approvals for tasks, decisions, tags and library proposals.",
    h(".row", {}, h("button.btn", {onclick: () => S.go("board")}, "Action items"), h("button.btn", {onclick: () => S.go("decisions")}, "All decisions"))),
    items.length ? h("div", {}, items.map(row)) : empty("Nothing is waiting for you."));
}
