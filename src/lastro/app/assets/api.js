// The app's only door to the server. Every call carries the session token in a header.
// The token arrives once, in the opening URL (?t=...), and is kept for this tab only.

const KEY = "lastro-token";
let token = "";

export function takeToken() {
  const url = new URL(location.href);
  const given = url.searchParams.get("t");
  if (given) {
    token = given;
    try { sessionStorage.setItem(KEY, given); } catch (e) { /* storage off: keep it in memory */ }
    url.searchParams.delete("t");
    history.replaceState(null, "", url.pathname + (url.search || "") + url.hash);
  } else {
    try { token = sessionStorage.getItem(KEY) || ""; } catch (e) { token = ""; }
  }
  return token;
}


export class ApiFail extends Error {
  constructor(status, title, detail) {
    super(detail || title);
    this.status = status;
    this.title = title;
  }
}

async function call(method, path, body, opts) {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), (opts && opts.timeout) || 30000);
  try {
    const res = await fetch("/api/" + path, {
      method,
      headers: { "X-Lastro-Token": token, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
      keepalive: !!(opts && opts.keepalive),
      cache: "no-store",
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiFail(res.status, data.title || res.statusText, data.detail || "");
    return data;
  } catch (err) {
    if (err instanceof ApiFail) throw err;
    throw new ApiFail(0, "offline", err && err.name === "AbortError" ? "timeout" : String(err && err.message || err));
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  state: () => call("GET", "state"),
  queue: () => call("GET", "queue"),
  tree: () => call("GET", "tree"),
  graph: () => call("GET", "graph"),
  file: (path) => call("GET", "file?path=" + encodeURIComponent(path)),
  node: (nb, id) => call("GET", "node?nb=" + encodeURIComponent(nb) + "&id=" + encodeURIComponent(id)),
  graphData: (nb) => call("GET", "graph/data?nb=" + encodeURIComponent(nb), null, { timeout: 120000 }),
  graphDetail: (nb, group) => call("GET", "graph/detail?nb=" + encodeURIComponent(nb) + "&group=" + encodeURIComponent(group)),
  decide: (body, opts) => call("POST", "decide", body, opts),
  save: (path, text, sha256) => call("POST", "file", { path, text, sha256 }),
};
