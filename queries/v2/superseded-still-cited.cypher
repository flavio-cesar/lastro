// superseded-still-cited: a claim that was replaced or revoked, still read as in force every day.
//
// The claim is superseded or archived, and a file an agent reads always or
// on task still holds a copy that does not say so (copy_state stale). The
// line that records the revocation itself is not a citation: its copy is
// current. States are left out: an older state is history, not a mistake.
//
// Parameters: none
MATCH (c)-[m:MENTIONED_IN]->(s:Source)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'Memory']
  AND c.status IN ['superseded', 'archived']
  AND s.read_mode IN ['always', 'on_task']
  AND m.copy_state <> 'current'
OPTIONAL MATCH (w)-[:SUPERSEDES]->(c)
WITH c, m, s, collect(w.name) AS superseded_by,
     CASE s.read_mode WHEN 'always' THEN 0 ELSE 1 END AS rank
RETURN c.name AS claim, toLower(labels(c)[0]) AS category, c.status AS status, c.review_reason AS reason,
       superseded_by, s.path AS path, m.line_start AS line_start, m.line_end AS line_end,
       m.quote AS quote, s.read_mode AS read_mode
ORDER BY rank, claim, path, line_start
