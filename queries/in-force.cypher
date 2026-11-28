// in-force: what holds here and now.
//
// A rule points at any number of projects, tools and kinds of task with
// APPLIES_TO. An axis with no link means "any". A rule is in force for a
// situation when all three axes match: project AND tool AND kind of task.
//
// Parameters
//   $project, $tool, $task_kind   the situation; null when the caller does not know
//   $strict    when true, an unknown axis only matches rules that do not restrict it
//   $status    'active' for rules in force, 'under_review' for rules waiting on a person
//   $today     ISO date; a rule past its valid_until is not in force. A valid_until cut to
//              a year or a month covers the whole period, so $today is cut to the same length
MATCH (r:Rule)
WHERE r.status = $status
  AND ($status <> 'active' OR r.valid_until IS NULL
       OR toString(r.valid_until) >= substring($today, 0, size(toString(r.valid_until))))
OPTIONAL MATCH (r)-[:APPLIES_TO]->(p:Project)
WITH r, collect(p.name) AS projects
OPTIONAL MATCH (r)-[:APPLIES_TO]->(t:Tool)
WITH r, projects, collect(t.name) AS tools
OPTIONAL MATCH (r)-[:APPLIES_TO]->(k:TaskKind)
WITH r, projects, tools, collect(k.name) AS task_kinds
WHERE (size(projects) = 0 OR $project IN projects OR ($project IS NULL AND NOT $strict))
  AND (size(tools) = 0 OR $tool IN tools OR ($tool IS NULL AND NOT $strict))
  AND (size(task_kinds) = 0 OR $task_kind IN task_kinds OR ($task_kind IS NULL AND NOT $strict))
RETURN r.name AS rule, r.title AS title, r.status AS status, r.severity AS severity,
       r.rule AS text, r.why AS why, r.how_to_apply AS how_to_apply,
       r.review_reason AS review_reason, projects, tools, task_kinds
ORDER BY CASE r.severity WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, r.name
