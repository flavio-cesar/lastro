/* The static page written by `lastro graph`: the data came in by <script>
 * (data/skeleton.js, data/sectors.js) and the graph mounts into #lastro-graph.
 * window.LastroGraph.mountGraph stays available for anyone embedding the bundle. */

import { mountGraph } from "./main.js";

window.LastroGraph = { mountGraph: mountGraph };
var host = document.getElementById("lastro-graph");
if (host) {
  var saved = null;
  try { saved = localStorage.getItem("lastro-theme"); } catch (e) { /* storage may be off for files */ }
  window.LASTRO_VIEW = mountGraph(host, {
    data: window.LASTRO_GRAPH, sectors: window.LASTRO_SECTORS || {}, theme: saved, hash: true
  });
}
