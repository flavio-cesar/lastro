// The small rules the note drawer and the Reader share (src/lastro/app/assets/screens/note-view.js),
// run by Node (tests/test_app_frame.py calls this). No DOM: these are pure.

import assert from "node:assert/strict";
import { barTip, fileProblem, groupFacts, openItems, sameSentence } from "../../src/lastro/app/assets/screens/note-view.js";
import { noteDecisionsHref } from "../../src/lastro/app/assets/dom.js";
import { itemCounts, itemsLine } from "../../src/lastro/app/assets/screens/decisoes-head.js";

const fact = (line, text, extra) => ({ line, line_end: line, claim: "Rule/" + line, category: "rule", status: "active", text, items: [], notebooks: ["studio"], ...extra });

const tests = {
  // QA-2026-12-09-011b: the same sentence on two lines is one entry with both lines; the text is not shown
  "facts that read the same become one"() {
    const lines = [
      fact(40, "Answer in English, short and direct."),
      fact(41, "Answer in English, short  and direct", { claim: "Rule/41b", items: [{ id: "r-1", priority: "important", kind: "duplicate" }] }),
      fact(42, "Something else entirely here."),
      fact(42, "A second rule on the same line.", { claim: "Rule/42b", items: [{ id: "r-2", priority: "blocking", kind: "conflict" }] }),
      fact(43, "A decision", { category: "decision" }),
    ];
    const got = groupFacts(lines);
    assert.deepEqual(got.map((f) => f.lines), [[40, 41], [42], [43]]);
    assert.deepEqual(got[0].claims, ["Rule/40", "Rule/41b"]);
    assert.deepEqual(got[0].items.map((i) => i.id), ["r-1"]);
    assert.deepEqual(got[1].items.map((i) => i.id), ["r-2"], "the same kind and state on one line look the same: one entry");
    assert.equal(got[2].category, "decision");
  },
  "facts with another state stay apart"() {
    const got = groupFacts([fact(7, "Same words here please"), fact(9, "Same words here please", { status: "superseded" })]);
    assert.equal(got.length, 2);
  },
  // QA-2026-12-09-011c
  "a title that repeats the lit sentence"() {
    assert.ok(sameSentence("Agents never edit this constitution.", "1. Agents never edit this constitution; they propose changes in the agenda of the day."));
    assert.ok(sameSentence("No agent sends anything to a client in my name again", "No agent sends anything to a client in my name again."));
    assert.ok(!sameSentence("The rule of reading the whole agenda folder at the start of every session was removed on 2026-12-02.",
      "Always read the whole agenda folder of the studio notebook at the start of every session."));
    assert.ok(!sameSentence("a b", "a b"), "too short to judge");
  },
  // QA-2026-12-09-010: only the items the server still lists (open or deferred), about the claim when the note has it
  "open items of a note"() {
    const note = { facts: { lines: [
      fact(7, "x", { claim: "Rule/a", items: [{ id: "r-2", priority: "important" }, { id: "r-1", priority: "blocking" }] }),
      fact(9, "y", { claim: "Rule/b", items: [{ id: "r-1", priority: "blocking" }, { id: "r-3", priority: "can_wait" }] }),
    ] } };
    assert.deepEqual(openItems(note, "Rule/a").map((i) => i.id), ["r-1", "r-2"]);
    assert.deepEqual(openItems(note, "Rule/zz").map((i) => i.id), ["r-1", "r-2", "r-3"], "a node not on the note's lines: the whole note");
    assert.deepEqual(openItems({ facts: { lines: [] } }, "Rule/a"), []);
    assert.deepEqual(openItems(null, null), []);
    // QA-2026-12-09-110: several claims (a Reader line that holds two), as the address's "no=a,b" gives them
    assert.deepEqual(openItems(note, ["Rule/a", "Rule/b"]).map((i) => i.id), ["r-1", "r-2", "r-3"]);
    assert.deepEqual(openItems(note, ["Rule/b"]).map((i) => i.id), ["r-1", "r-3"]);
  },
  // QA-2026-12-09-110: the address of the decisions about a note
  "the address of a note's decisions"() {
    assert.equal(noteDecisionsHref("studio/a b.md", "Rule/x"), "#/decisoes?nota=studio%2Fa+b.md&no=Rule%2Fx");
    assert.equal(noteDecisionsHref("studio/a.md", ["Rule/x", "Rule/y"]), "#/decisoes?nota=studio%2Fa.md&no=Rule%2Fx%2CRule%2Fy");
    assert.equal(noteDecisionsHref("studio/a.md", null), "#/decisoes?nota=studio%2Fa.md");
  },
  // QA-2026-12-09-031
  "a bar says what its colour means"() {
    assert.equal(barTip([fact(7, "x")]), "Rule in force");
    assert.equal(barTip([fact(7, "x", { status: "superseded", items: [{ id: "r", priority: "blocking", kind: "conflict" }] })]), "Rule replaced · Conflict (blocking)");
    assert.equal(barTip([fact(7, "x"), fact(7, "y", { category: "decision", status: null })]), "Rule in force · Decision");
  },
  // The CLI counts queue items, Decisions counts cards (an item and its twins): the head says both
  "cards and the items they hold"() {
    const state = { items: [
      { id: "a", priority: "blocking", twins: ["a2"] }, { id: "b", priority: "important", twins: [] }, { id: "c", priority: "can_wait" },
    ] };
    assert.deepEqual(itemCounts(state), { cards: 3, items: 4, blocking: 2 });
    assert.equal(itemsLine(state), "3 cards · 4 items (2 blocking): twin items share one card");
    assert.equal(itemsLine({ items: [{ id: "x", priority: "important", twins: [] }] }), "1 card · 1 item: twin items share one card");
  },
  // QA-2026-12-09-015: the server's fixed title becomes words of the app; anything else is kept
  "file errors in words"() {
    const gone = Object.assign(new Error("studio/x.md is not there any more"), { status: 404, title: "no such file" });
    assert.equal(fileProblem(gone).message, "This file is not there any more.");
    assert.equal(fileProblem(gone).status, 404);
    const offline = Object.assign(new Error("timeout"), { status: 0, title: "offline" });
    assert.equal(fileProblem(offline), offline);
    const other = Object.assign(new Error("odd"), { status: 500, title: "boom" });
    assert.equal(fileProblem(other), other);
  },
};

let failed = 0;
for (const [name, fn] of Object.entries(tests)) {
  try { fn(); console.log("ok", name); } catch (err) { failed++; console.log("FAIL", name, "\n", err.message); }
}
process.exitCode = failed ? 1 : 0;
