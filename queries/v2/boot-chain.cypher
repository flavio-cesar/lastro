// boot-chain: what each agent reads when it starts, in order, with its tokens.
//
// From the deterministic inventory (no model): the agent's instruction
// files, the "read in this order" lists they hold, the memory index and
// the orchestrator skill. `always` is read at the start of every session,
// `on_task` when the agent is called for this notebook. An agent that
// reaches nothing of this notebook still gets one row, with no file.
//
// Parameters
//   $agent   claude-code, codex, antigravity; null for every agent
MATCH (a:Agent)
WHERE $agent IS NULL OR a.name = $agent
OPTIONAL MATCH (a)-[l:LOADS]->(s:Source)
RETURN a.name AS agent, l.order AS order, l.mode AS mode, s.path AS path, s.tokens AS tokens,
       s.notebook AS notebook
ORDER BY agent, order
