// Editing a note, the same way everywhere (the Reader and the note drawer): a plain text area, then the
// change shown as a diff, then a save that the server accepts only from the sha256 the note was read at.

import { api } from "../api.js";
import { changedCount, diffLines, hunks } from "../diff.js";
import { h, icon } from "../dom.js";
import { t } from "../i18n.js";

export function changed(before, after) {
  return changedCount(diffLines(before, after));
}

// A text area holding `text`, with the caret and the view at `line`.
export function editorArea(text, line, onInput) {
  const area = h("textarea", { class: "rd-edit", spellcheck: "false", "aria-label": t("edit") });
  area.value = text;
  area.addEventListener("input", () => onInput(area.value));
  requestAnimationFrame(() => {
    if (line) {
      const at = text.split("\n").slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
      area.setSelectionRange(at, at);
      area.scrollTop = Math.max(0, (line - 6) * 22);
    }
    area.focus({ preventScroll: true });
  });
  return area;
}

export function diffView(before, after) {
  const rows = hunks(diffLines(before, after)).map((o) => o.op === "gap"
    ? h("div", { class: "df gap", text: "⋯" })
    : h("div", { class: "df " + o.op }, [h("span", { class: "df-n", text: String(o.op === "add" ? o.b : o.a) }),
      h("span", { class: "df-s", "aria-hidden": "true", text: o.op === "add" ? "+" : o.op === "del" ? "−" : " " }),
      h("span", { class: "df-t", text: o.text || " " })]));
  return h("div", { class: "rd-diff" }, rows);
}

// Write the note and read it back. A 409 (the file changed on disk) comes back as an alert element to show.
export async function saveNote(note, text, ctx) {
  try {
    const saved = await api.save(note.path, text, note.sha256);
    ctx.toast(saved.changed ? t("saved") : t("unchanged"), { icon: "save" });
    return { note: await api.file(note.path) };
  } catch (err) {
    const conflict = err.status === 409;
    return { alert: h("div", { class: "rd-alert", role: "alert" }, [icon("alert"), h("span", { text: conflict ? t("conflictDisk") : err.message })]), conflict };
  }
}
