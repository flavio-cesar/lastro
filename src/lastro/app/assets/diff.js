// Line diff for the reader's "check the change" step: what goes, what comes, with a little context.

export function diffLines(before, after) {
  const a = before.split("\n");
  const b = after.split("\n");
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let endA = a.length, endB = b.length;
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB--; }
  const midA = a.slice(start, endA), midB = b.slice(start, endB);
  const ops = [];
  for (let k = 0; k < start; k++) ops.push({ op: "same", text: a[k], a: k + 1, b: k + 1 });
  const n = midA.length, m = midB.length;
  if (n * m > 4_000_000) {
    midA.forEach((text, k) => ops.push({ op: "del", text, a: start + k + 1 }));
    midB.forEach((text, k) => ops.push({ op: "add", text, b: start + k + 1 }));
  } else {
    const table = Array.from({ length: n + 1 }, () => new Uint32Array(m + 1));
    for (let i = n - 1; i >= 0; i--) for (let j = m - 1; j >= 0; j--) {
      table[i][j] = midA[i] === midB[j] ? table[i + 1][j + 1] + 1 : Math.max(table[i + 1][j], table[i][j + 1]);
    }
    let i = 0, j = 0;
    while (i < n || j < m) {
      if (i < n && j < m && midA[i] === midB[j]) { ops.push({ op: "same", text: midA[i], a: start + i + 1, b: start + j + 1 }); i++; j++; }
      else if (i < n && (j >= m || table[i + 1][j] >= table[i][j + 1])) { ops.push({ op: "del", text: midA[i], a: start + i + 1 }); i++; }
      else { ops.push({ op: "add", text: midB[j], b: start + j + 1 }); j++; }
    }
  }
  for (let k = 0; k < a.length - endA; k++) ops.push({ op: "same", text: a[endA + k], a: endA + k + 1, b: endB + k + 1 });
  return ops;
}

// Groups of changes with `context` unchanged lines around them; a gap between groups is one marker.
export function hunks(ops, context = 3) {
  const keep = new Array(ops.length).fill(false);
  ops.forEach((o, k) => {
    if (o.op === "same") return;
    for (let x = Math.max(0, k - context); x <= Math.min(ops.length - 1, k + context); x++) keep[x] = true;
  });
  const out = [];
  let gap = false;
  ops.forEach((o, k) => {
    if (keep[k]) { if (gap && out.length) out.push({ op: "gap" }); out.push(o); gap = false; }
    else gap = true;
  });
  return out;
}

export function changedCount(ops) {
  // a line rewritten counts once: the larger of what went and what came
  return Math.max(ops.filter((o) => o.op === "add").length, ops.filter((o) => o.op === "del").length);
}
