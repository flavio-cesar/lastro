// timeline: the history of one claim, by date.
//
// What the claim says and when (stated), every file that mentions it (the
// date is the file's last change), every claim that replaced it and every
// claim it replaced, along the whole chain, and every queue item about it
// with what was decided.
//
// Parameters
//   $claim   the name of the claim node
MATCH (c)
WHERE c.name = $claim AND labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory']
CALL {
  WITH c
  RETURN coalesce(c.date_on, c.decided_on, c.as_of) AS date, 'stated' AS event, c.name AS other,
         c.status AS detail, null AS line
  UNION ALL
  WITH c
  MATCH (c)-[m:MENTIONED_IN]->(s:Source)
  RETURN substring(coalesce(s.mtime, ''), 0, 10) AS date, 'mentioned' AS event, s.path AS other,
         m.copy_state AS detail, m.line_start AS line
  UNION ALL
  WITH c
  MATCH (n)-[:SUPERSEDES*1..]->(c)
  RETURN coalesce(n.date_on, n.decided_on, n.as_of) AS date, 'superseded_by' AS event, n.name AS other,
         n.status AS detail, null AS line
  UNION ALL
  WITH c
  MATCH (c)-[:SUPERSEDES*1..]->(o)
  RETURN coalesce(o.date_on, o.decided_on, o.as_of) AS date, 'supersedes' AS event, o.name AS other,
         o.status AS detail, null AS line
  UNION ALL
  WITH c
  MATCH (q:Resolution)-[:ABOUT]->(c)
  RETURN q.decided_on AS date, 'queue' AS event, q.name AS other,
         q.status + ' · ' + q.rule_applied AS detail, null AS line
}
RETURN c.name AS claim, date, event, other, detail, line
ORDER BY date, event, other
