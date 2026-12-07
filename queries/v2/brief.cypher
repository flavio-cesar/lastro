// brief: what holds for this agent, project, tool and task, and the blocking items that touch it.
//
// Holds: claims in force that the agent reads (a file it loads mentions
// them) and whose scope matches. A scope axis with no APPLIES_TO means
// "any"; a parameter left null matches any value. Blocking: open blocking
// items of the queue about a claim of the subject (all of them when no
// subject is given). Blocking items come first, then what holds by weight.
//
// Parameters
//   $agent       claude-code, codex, antigravity; null for any agent
//   $project, $tool, $task_kind   the situation; null when unknown
//   $subject     a subject slug or a word of the title; null for everything
CALL {
  MATCH (c)
  WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] AND c.status = 'active'
    AND ($agent IS NULL OR EXISTS { MATCH (c)-[:MENTIONED_IN]->(:Source)<-[:LOADS]-(:Agent {name: $agent}) })
    AND ($subject IS NULL OR c.subject = $subject OR toLower(coalesce(c.title, '')) CONTAINS toLower($subject))
  OPTIONAL MATCH (c)-[:APPLIES_TO]->(p:Project)
  WITH c, collect(p.name) AS projects
  OPTIONAL MATCH (c)-[:APPLIES_TO]->(t:Tool)
  WITH c, projects, collect(t.name) AS tools
  OPTIONAL MATCH (c)-[:APPLIES_TO]->(k:TaskKind)
  WITH c, projects, tools, collect(k.name) AS task_kinds
  WHERE (size(projects) = 0 OR $project IS NULL OR $project IN projects)
    AND (size(tools) = 0 OR $tool IS NULL OR $tool IN tools)
    AND (size(task_kinds) = 0 OR $task_kind IS NULL OR $task_kind IN task_kinds)
  RETURN 'holds' AS section, c.name AS name, toLower(labels(c)[0]) AS category,
         coalesce(c.rule, c.statement) AS text, c.weight AS weight, c.weight_why AS why
  UNION ALL
  MATCH (q:Resolution)-[:ABOUT]->(x)
  WHERE q.priority = 'blocking' AND q.status IN ['open', 'deferred']
    AND ($subject IS NULL OR x.subject = $subject OR toLower(coalesce(x.title, '')) CONTAINS toLower($subject))
  WITH DISTINCT q
  RETURN 'blocking' AS section, q.name AS name, q.kind AS category, q.proposal AS text,
         null AS weight, q.rule_applied AS why
}
RETURN section, name, category, text, weight, why
ORDER BY CASE section WHEN 'blocking' THEN 0 ELSE 1 END, weight DESC, name
