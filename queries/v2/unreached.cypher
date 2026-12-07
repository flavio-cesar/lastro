// unreached: files and claims no agent ever gets to.
//
// A file is unreached when no agent loads it, no instruction or skill
// sends an agent to it and no other file links to it (read_mode from the
// inventory). A claim in force is unreached when every file that mentions
// it is unreached: it holds on paper, and nobody reads it.
//
// Parameters: none
CALL {
  MATCH (s:Source)
  WHERE s.read_mode = 'unreached' AND NOT EXISTS { MATCH (:Agent)-[:LOADS]->(s) }
  RETURN 'source' AS kind, s.name AS name, s.path AS path, s.tokens AS tokens, null AS status
  UNION ALL
  MATCH (c)
  WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] AND c.status = 'active'
    AND EXISTS { MATCH (c)-[:MENTIONED_IN]->(:Source) }
    AND NOT EXISTS { MATCH (c)-[:MENTIONED_IN]->(r:Source) WHERE r.read_mode <> 'unreached' }
  RETURN toLower(labels(c)[0]) AS kind, c.name AS name, [(c)-[:MENTIONED_IN]->(s:Source) | s.path][0] AS path,
         null AS tokens, c.status AS status
}
RETURN kind, name, path, tokens, status
ORDER BY CASE kind WHEN 'source' THEN 1 ELSE 0 END, kind, path, name
