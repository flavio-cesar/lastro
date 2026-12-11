// A new rule, written in the app (QA-2026-12-10 F-16): a short editor that keeps it as a DRAFT through the
// protocol's own capture (POST /api/capture). It is in force only once a person approves it, as for an agent.
//
//   openNewRule(ctx, { notebook, near })   near: the id of the note it is written beside, or null
//                                          resolves with the server's answer, or null when nothing was written
//   canNewRule(ctx)                        false in read-only: the editor does not even open
//
// The Map's right-click menu calls it (on a note, or on the empty map).

import { ApiFail, STATIC, takeToken, api } from "../api.js";
import { h, icon, iconButton } from "../dom.js";
import { t } from "../i18n.js";

const MAX = 400; // schema/contracts.py MAX_STATEMENT_CHARS: one rule, one sentence or two

export function canNewRule(ctx) { return !!ctx && !!ctx.state && !ctx.state.read_only; }

async function post(body) {
  if (STATIC) return api.capture(body); // the static demo: kept in this tab only (static-api.js)
  const res = await fetch("/api/capture", {
    method: "POST", cache: "no-store", body: JSON.stringify(body),
    headers: { "X-Lastro-Token": takeToken(), "Content-Type": "application/json" },
  }).catch((err) => { throw new ApiFail(0, "offline", String(err && err.message || err)); });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiFail(res.status, data.title || res.statusText, data.detail || "");
  return data;
}

export function openNewRule(ctx, opts) {
  const o = opts || {};
  if (!canNewRule(ctx)) {
    if (ctx && ctx.toast) ctx.toast(t("fileErr.readOnly"), { icon: "lock", tone: "bad" });
    return Promise.resolve(null);
  }
  const open = document.querySelector("dialog.rn[open]");
  if (open) open.close();
  let result = null, dialog = null, area = null;
  // closing with a text typed and not saved asks first
  function leave() {
    if (area.value.trim() && !result && !confirm(t("leave"))) return;
    dialog.close();
  }
  const names = [...new Set([...(ctx.state.notebooks || []), o.notebook].filter(Boolean))];
  const nb = h("select", { class: "rn-nb", "aria-label": t("ruleNotebook") },
    names.map((n) => h("option", { value: n, text: n, selected: n === o.notebook })));
  area = h("textarea", { class: "rn-text", rows: "4", "aria-label": t("ruleLabel"), placeholder: t("rulePlaceholder") });
  const count = h("span", { class: "rn-count", "aria-live": "polite", text: `0/${MAX}` });
  const err = h("p", { class: "rn-err", role: "alert", hidden: true });
  const save = h("button", { type: "submit", class: "opt primary rn-save", disabled: true }, [icon("save"), h("span", { text: t("ruleSave") })]);
  const near = o.near ? h("p", { class: "rn-near" }, [icon("target"), h("span", { class: "rn-near-text", text: o.near.split("/").pop() })]) : null;
  const form = h("form", { class: "rn-form", method: "dialog" }, [
    h("header", { class: "rn-head" }, [icon("law"), h("h2", { id: "rn-title", text: t("newRule") }),
      iconButton(t("close"), "x", { class: "ib rn-close", on: { click: () => leave() } })]),
    h("div", { class: "rn-meta" }, [h("span", { class: "rn-nb-wrap" }, [icon("book"), nb]), near]),
    h("div", { class: "rn-area" }, [area, count]),
    err,
    h("footer", { class: "rn-foot" }, [h("button", { type: "button", class: "opt", on: { click: () => leave() } }, [h("span", { text: t("cancel") })]), save]),
  ]);
  dialog = h("dialog", { class: "rn", "aria-labelledby": "rn-title" }, [form]);
  document.body.appendChild(dialog);

  // the note it is tied to, by its sentence (the id says little to a person)
  if (o.near && o.notebook) api.node(o.notebook, o.near).then((n) => {
    const words = n && (n.statement || n.label);
    if (words && near) near.querySelector(".rn-near-text").textContent = words;
  }).catch(() => { /* the id stays */ });

  const check = () => {
    const n = area.value.trim().length;
    count.textContent = `${area.value.length}/${MAX}`;
    count.classList.toggle("over", area.value.length > MAX);
    save.disabled = !n || area.value.length > MAX;
    err.hidden = true;
  };
  area.addEventListener("input", check);

  return new Promise((done) => {
    dialog.addEventListener("cancel", (ev) => { ev.preventDefault(); leave(); });
    dialog.addEventListener("close", () => { dialog.remove(); done(result); });
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      if (save.disabled) return;
      save.disabled = true;
      try {
        result = await post({ notebook: nb.value, text: area.value, near: o.near || null });
      } catch (e) {
        err.textContent = e instanceof ApiFail && e.status ? (e.message || e.title) : t("offline");
        err.hidden = false;
        save.disabled = false;
        return;
      }
      dialog.close();
      if (result.created) ctx.toast(t("ruleSaved", result.notebook), { icon: "law", ms: 5200 });
      else ctx.toast(t("ruleExists"), { icon: "info" });
      // the Map reads its vault again (it hears ctx.version), the counts too
      ctx.version = (ctx.version || 0) + 1;
      if (ctx.refreshCounts) ctx.refreshCounts();
      window.dispatchEvent(new CustomEvent("lastro-captured", { detail: result }));
    });
    dialog.showModal();
    area.focus();
  });
}
