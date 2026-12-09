/* Two ways to reach a note without the mouse: the search box (a combobox over the
 * labels) and the list of every note, as folders by kind, opened on demand and
 * filled lazily (150 at a time), so a giant map costs nothing until asked.
 * Pointing at an item lights it on the map; a click flies there. */

import { h, norm } from "./dom.js";
import { catOf, humanLabel } from "./state.js";
import { kindDot } from "./questions.js";

const TREE_ORDER = ["rule", "decision", "state", "memory", "reference", "resolution", "source", "agent"];

export function installTree(v) {
  var T = v.T, treeGroups = [], searchIndex = -1;

  v.buildTree = function () {
    var box = v.$("tree"), byCat = {};
    box.replaceChildren();
    treeGroups = [];
    var host = !!v.opts.queue;
    v.nodes.forEach(function (n, i) {
      // the queue folder lists cases as the queue panel does: a twin is its leader's case, not a row of its own
      if (n.type === "Group" || v.HIDE[i] || v.isTwin(i) || (host && v.isQueue(i))) return;
      var c = catOf(n);
      (byCat[c] = byCat[c] || []).push(i);
    });
    // with the host's queue, the queue folder is the queue panel's list: every card, most urgent first, the
    // cards of another notebook as entries of their own (not on this map)
    if (host) {
      var cards = v.queueEntries().map(function (q) { return q.elsewhere != null || !v.byId.has(q.id) ? q : v.byId.get(q.id); });
      if (cards.length) byCat.resolution = cards;
    }
    TREE_ORDER.forEach(function (c) {
      var list = byCat[c];
      if (!list) return;
      if (!(host && c === "resolution")) list.sort(function (a, b) {
        return (v.NPR[b] - v.NPR[a]) || ((v.nodes[b].weight || 0) - (v.nodes[a].weight || 0)) || (humanLabel(v.nodes[a]) < humanLabel(v.nodes[b]) ? -1 : 1);
      });
      var count = h("span", { class: "n", text: String(list.length) });
      var head = h("button", { class: "tree-head", type: "button", "aria-expanded": "false" },
        [h("span", { class: "chev", "aria-hidden": "true" }), kindDot(c), h("span", { class: "name", text: T.groups[c] || c }), count]);
      var ul = h("ul", { class: "tree-list", hidden: true });
      var group = { cat: c, list: list, head: head, ul: ul, count: count, shown: list };
      head.addEventListener("click", function () { openGroup(group, head.getAttribute("aria-expanded") !== "true"); });
      treeGroups.push(group);
      box.appendChild(h("div", { class: "tree-group" }, [head, ul]));
    });
  };
  function openGroup(group, open) {
    group.head.setAttribute("aria-expanded", open ? "true" : "false");
    group.ul.hidden = !open;
    if (open) fillGroup(group, 0);
  }
  function fillGroup(group, from) {
    if (!from) group.ul.replaceChildren();
    var list = group.shown, to = Math.min(list.length, from + 150), added = [];
    for (var k = from; k < to; k++) { var item = treeItem(list[k]); added.push(item.firstChild); group.ul.appendChild(item); }
    requestAnimationFrame(function () { if (!v.dead) added.forEach(fullName); });
    if (to < list.length) {
      var more = h("li", null, [h("button", { class: "link more", type: "button", text: T.showMore(list.length - to),
        on: { click: function () { more.remove(); fillGroup(group, to); } } })]);
      group.ul.appendChild(more);
    }
  }
  // a row is a note of this map (its index) or a card of another notebook (the queue entry itself)
  function rowName(x) { return typeof x === "number" ? humanLabel(v.nodes[x]) : x.proposal || x.title || String(x.id).split("/").pop(); }
  function elsewhereItem(q) {
    var rank = q.priority === "blocking" ? "blocking" : q.priority === "important" ? "important" : null;
    return h("li", null, [h("button", { class: "tree-item", type: "button", on: { click: function () { v.openElsewhere(q); } } }, [
      kindDot("resolution"), h("span", { class: "txt", text: rowName(q) }), v.whereMark(q),
      rank ? h("span", { class: "dot alert " + rank, title: T.prio[rank] }) : null])]);
  }
  function treeItem(i) {
    if (typeof i !== "number") return elsewhereItem(i);
    var n = v.nodes[i], look = function () { if (v.VT[i] && !v.isQueue(i)) v.hoverIntent(i); }, away = function () { v.hoverIntent(-1); };
    var mark = v.NPR[i] >= 2 ? h("span", { class: "dot alert " + (v.NPR[i] === 3 ? "blocking" : "important"), title: T.prio[v.NPR[i] === 3 ? "blocking" : "important"] }) : null;
    return h("li", null, [h("button", { class: "tree-item", type: "button",
      on: { click: function () { openFromTree(i); }, mouseenter: look, mouseleave: away, focus: look, blur: away } },
      [v.noteDot(i, v.FADED[i] ? "faded" : ""), h("span", { class: "txt", text: humanLabel(n) }), mark])]);
  }
  // a name the column cuts says itself whole on hover: in the host's tooltip (data-tip, the app's brand
  // tooltip) when embedded, in the browser's own on the static page; a name that fits needs neither
  function fullName(button) {
    var txt = button.querySelector(".txt");
    if (!txt || !txt.clientWidth || txt.scrollWidth <= txt.clientWidth + 1) return;
    button.setAttribute(v.opts.embedded ? "data-tip" : "title", txt.textContent);
  }
  function openFromTree(i) {
    if (v.isQueue(i)) { // a queue item lives on its notes: go to the first one
      var q = v.queueEntries().filter(function (e) { return e.id === v.nodes[i].id; })[0];
      var first = q && (q.about || []).map(function (id) { return v.byId.get(id); }).filter(function (x) { return x !== undefined; })[0];
      if (first === undefined && v.adjStart[i] < v.adjStart[i + 1]) first = v.other(v.adjList[v.adjStart[i]], i);
      if (first !== undefined) v.select(first, { focus: true, keyboard: true });
      return;
    }
    v.select(i, { focus: true, keyboard: true });
    if (v.W <= 760) v.$("side").removeAttribute("data-open");
  }
  v.filterTree = function () {
    var q = norm(v.$("tree-q").value.trim());
    treeGroups.forEach(function (group) {
      group.shown = q.length < 2 ? group.list : group.list.filter(function (i) { return norm(rowName(i)).indexOf(q) >= 0; });
      group.count.textContent = q.length < 2 ? String(group.list.length) : group.shown.length + " / " + group.list.length;
      group.head.parentNode.hidden = q.length >= 2 && !group.shown.length;
      openGroup(group, q.length >= 2 && group.shown.length > 0);
    });
  };

  // --- search ------------------------------------------------------------------
  v.runSearch = function () {
    var input = v.$("q"), q = norm(input.value.trim()), list = v.$("q-list");
    searchIndex = -1;
    input.removeAttribute("aria-activedescendant");
    if (q.length < 2) {
      v.searchSet = null; v.searchList = [];
      list.hidden = true; input.setAttribute("aria-expanded", "false");
      v.setEmphasis();
      return;
    }
    if (!v.normLabels) v.normLabels = v.nodes.map(function (n) { return norm(n.label + " " + n.id + " " + n.sector); });
    var hits = [];
    for (var i = 0; i < v.N; i++) {
      if (!v.VT[i]) continue;
      var at = v.normLabels[i].indexOf(q);
      if (at >= 0) hits.push({ i: i, score: (at === 0 ? 0 : 1) * 1000 - (v.nodes[i].weight || 0) });
    }
    hits.sort(function (a, b) { return a.score - b.score || (v.nodes[a.i].id < v.nodes[b.i].id ? -1 : 1); });
    v.searchList = hits.map(function (x) { return x.i; });
    v.searchSet = new Set(v.searchList.slice(0, 500));
    if (v.selected >= 0) { v.selected = -1; if (v.$("panel").hasAttribute("data-open")) v.openPanel(null); }
    v.setEmphasis();
    list.replaceChildren();
    if (!hits.length) list.appendChild(h("li", { class: "empty", role: "option", "aria-disabled": "true", text: T.noMatch }));
    // each result is an option of the list box; the first is the active one, what Enter opens
    hits.slice(0, 8).forEach(function (x, k) {
      var n = v.nodes[x.i];
      list.appendChild(h("li", { role: "option", id: v.p + "q-opt-" + k, "aria-selected": k === 0 ? "true" : "false",
        "aria-label": humanLabel(n) + ", " + T.cat[catOf(n)],
        on: { mousedown: function (ev) { ev.preventDefault(); v.pickSearch(x.i); } } },
        [v.noteDot(x.i), h("span", { class: "txt", text: humanLabel(n) }), h("span", { class: "meta", text: T.cat[catOf(n)] })]));
    });
    if (hits.length) { searchIndex = 0; input.setAttribute("aria-activedescendant", v.p + "q-opt-0"); }
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
  };
  v.pickSearch = function (i) {
    v.$("q-list").hidden = true;
    v.$("q").setAttribute("aria-expanded", "false");
    v.$("q").removeAttribute("aria-activedescendant");
    v.select(i, { keyboard: true });
  };
  v.moveSearch = function (step) {
    var items = v.$("q-list").querySelectorAll("li[role=option]:not([aria-disabled])");
    if (!items.length) return;
    searchIndex = (searchIndex + step + items.length) % items.length;
    items.forEach(function (li, k) { li.setAttribute("aria-selected", k === searchIndex ? "true" : "false"); });
    v.$("q").setAttribute("aria-activedescendant", items[searchIndex].id);
  };
  v.searchPick = function () { var pick = searchIndex >= 0 ? searchIndex : 0; if (v.searchList[pick] !== undefined) v.pickSearch(v.searchList[pick]); };
}
