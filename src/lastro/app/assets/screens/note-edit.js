// Editing a note, the same way everywhere (the Reader and the note drawer): a plain text area, then the
// change shown as a diff, then a save that the server accepts only from the sha256 the note was read at.

import { api } from "../api.js";
import { changedCount, diffLines, hunks } from "../diff.js";
import { h, icon } from "../dom.js";
import { t } from "../i18n.js";
import { fileProblem } from "./note-view.js";

export function changed(before, after) {
  return changedCount(diffLines(before, after));
}

// A text area holding `text`, with the caret and the view at `line`, and that line marked for a few
// seconds: a text area cannot colour one line, so a layer behind it (the area is transparent) is set
// at the line with the same measure that places the view, and follows the area's own scroll.
// Returns the holder of both; the text area is its `.rd-edit`.
export function editorArea(text, line, onInput) {
  const area = h("textarea", { class: "rd-edit", name: "text", spellcheck: "false", "aria-label": t("edit") });
  const mark = h("div", { class: "ed-mark", hidden: true });
  const wrap = h("div", { class: "rd-edit-wrap" }, [h("div", { class: "ed-clip", "aria-hidden": "true" }, [mark]), area]);
  area.value = text;
  const fade = () => { // typing moves the lines: the mark leaves from where its own fade is
    if (mark.hidden || mark.dataset.gone) return;
    mark.dataset.gone = "1";
    const from = getComputedStyle(mark).opacity;
    mark.style.setProperty("animation", "none");
    mark.animate([{ opacity: from }, { opacity: 0 }], { duration: 220, fill: "forwards" });
  };
  area.addEventListener("input", () => { onInput(area.value); fade(); });
  const follow = () => { mark.style.setProperty("transform", `translateY(${-area.scrollTop}px)`); };
  area.addEventListener("scroll", follow, { passive: true });
  setTimeout(() => { // after the area is in the page (a timer still runs when the tab is in the background)
    if (line) {
      const lines = text.split("\n");
      const at = lines.slice(0, line - 1).join("\n").length + (line > 1 ? 1 : 0);
      const end = text.indexOf("\n", at);
      const top = offsetOf(area, text.slice(0, at));
      const bottom = offsetOf(area, text.slice(0, end < 0 ? text.length : end)) + (parseFloat(getComputedStyle(area).lineHeight) || 22);
      mark.style.setProperty("top", top + "px");
      mark.style.setProperty("height", Math.max(bottom - top, 1) + "px");
      mark.hidden = false;
      area.setSelectionRange(at, at);
      area.scrollTop = Math.max(0, top - area.clientHeight / 3);
      follow();
    }
    area.focus({ preventScroll: true });
  });
  return wrap;
}

// How far down the text area `before` reaches, measured with a hidden copy that wraps the same way,
// so long wrapped lines do not throw the view off the line asked for.
function offsetOf(area, before) {
  const cs = getComputedStyle(area);
  const mirror = document.createElement("div");
  for (const p of ["fontFamily", "fontSize", "fontWeight", "lineHeight", "letterSpacing", "tabSize",
    "paddingTop", "paddingLeft", "paddingRight", "borderLeftWidth", "borderRightWidth", "boxSizing"]) mirror.style[p] = cs[p];
  Object.assign(mirror.style, { position: "absolute", visibility: "hidden", top: "0", left: "-9999px",
    width: area.clientWidth + "px", whiteSpace: "pre-wrap", overflowWrap: "break-word" });
  mirror.textContent = before + "​";
  document.body.appendChild(mirror);
  const height = mirror.scrollHeight;
  mirror.remove();
  return height - parseFloat(cs.lineHeight || "22");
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
    return { alert: h("div", { class: "rd-alert", role: "alert" }, [icon("alert"), h("span", { text: conflict ? t("conflictDisk") : fileProblem(err).message })]), conflict };
  }
}
