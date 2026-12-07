// stale-copies: copies of a claim that fell behind, with the file and the line.
//
// A mention is stale when it is an older wording of the same claim (two
// copies a judge called the same), or when it still reads as in force
// while the claim was revoked or replaced in another place. Divergent
// copies are listed too. Copies in files read every day come first: those
// are the ones an agent follows today.
//
// Parameters: none
MATCH (c)-[m:MENTIONED_IN]->(s:Source)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] AND m.copy_state IN ['stale', 'divergent']
WITH c, m, s, CASE s.read_mode WHEN 'always' THEN 0 WHEN 'on_task' THEN 1 WHEN 'on_demand' THEN 2 ELSE 3 END AS rank
RETURN c.name AS claim, toLower(labels(c)[0]) AS category, c.status AS status,
       coalesce(c.rule, c.statement) AS current_text, s.path AS path, m.line_start AS line_start,
       m.line_end AS line_end, m.quote AS copy_text, m.copy_state AS copy_state, s.read_mode AS read_mode
ORDER BY rank, claim, path, line_start
