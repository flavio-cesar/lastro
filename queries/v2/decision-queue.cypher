// decision-queue: what waits for a person, most urgent first.
//
// blocking: two laws or decisions in force, read every day, that say
// opposite things, or anything about a public or irreversible action.
// important: a stale copy in a file read every day, a replaced rule still
// cited, a memory newer than the law. can_wait: the rest. Nothing changes
// until the person decides; `command` is what to type (or to hand an agent).
//
// Parameters
//   $include_decided   true also lists the items already decided
MATCH (q:Resolution)
WHERE $include_decided OR q.status IN ['open', 'deferred']
OPTIONAL MATCH (q)-[:ABOUT]->(x)
WITH q, collect(x.name) AS about
RETURN q.name AS item, q.priority AS priority, q.kind AS kind, q.status AS status, q.proposal AS proposal,
       q.rule_applied AS rule_applied,
       CASE WHEN q.title CONTAINS ' over ' THEN split(q.title, ' over ')[0] END AS winner,
       about, q.decided_by AS decided_by, q.decided_on AS decided_on,
       'lastro decide ' + q.name + ' --approve' AS command
ORDER BY CASE priority WHEN 'blocking' THEN 0 WHEN 'important' THEN 1 ELSE 2 END, kind, item
