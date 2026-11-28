// open-conflicts: two rules in force that pull in opposite directions and can both apply at once.
//
// CONFLICTS_WITH links two rules a person marked as saying opposite things.
// A conflict is settled when one of the two is no longer in force, or when
// their scopes never meet: a rule for short videos and a rule for long videos
// cannot apply to the same task. What is left is open: both rules are in
// force and some situation matches both, so an agent that gets them together
// has to ask which one wins.
//
// Two rules meet on an axis when either of them leaves the axis open or they
// share a value. They can apply at once when they meet on all three axes.
//
// Parameters
//   $include_settled   when true, also return the pairs their scope keeps apart
MATCH (a:Rule)-[:CONFLICTS_WITH]-(b:Rule)
WHERE a.name < b.name AND a.status = 'active' AND b.status = 'active'
WITH DISTINCT a, b
OPTIONAL MATCH (a)-[:APPLIES_TO]->(ap:Project)
WITH a, b, collect(ap.name) AS a_projects
OPTIONAL MATCH (a)-[:APPLIES_TO]->(at:Tool)
WITH a, b, a_projects, collect(at.name) AS a_tools
OPTIONAL MATCH (a)-[:APPLIES_TO]->(ak:TaskKind)
WITH a, b, a_projects, a_tools, collect(ak.name) AS a_kinds
OPTIONAL MATCH (b)-[:APPLIES_TO]->(bp:Project)
WITH a, b, a_projects, a_tools, a_kinds, collect(bp.name) AS b_projects
OPTIONAL MATCH (b)-[:APPLIES_TO]->(bt:Tool)
WITH a, b, a_projects, a_tools, a_kinds, b_projects, collect(bt.name) AS b_tools
OPTIONAL MATCH (b)-[:APPLIES_TO]->(bk:TaskKind)
WITH a, b, a_projects, a_tools, a_kinds, b_projects, b_tools, collect(bk.name) AS b_kinds
WITH a, b,
     (size(a_projects) = 0 OR size(b_projects) = 0 OR any(x IN a_projects WHERE x IN b_projects)) AS same_project,
     (size(a_tools) = 0 OR size(b_tools) = 0 OR any(x IN a_tools WHERE x IN b_tools)) AS same_tool,
     (size(a_kinds) = 0 OR size(b_kinds) = 0 OR any(x IN a_kinds WHERE x IN b_kinds)) AS same_task
WHERE $include_settled OR (same_project AND same_tool AND same_task)
RETURN a.name AS rule, b.name AS other, a.title AS rule_title, b.title AS other_title,
       (same_project AND same_tool AND same_task) AS open,
       CASE WHEN NOT same_project THEN 'project'
            WHEN NOT same_tool THEN 'tool'
            WHEN NOT same_task THEN 'kind of task'
            ELSE null END AS kept_apart_by
ORDER BY rule, other
