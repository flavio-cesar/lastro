// conflicts-by-precedence: open conflicts, who wins and by which rule of precedence.
//
// Every open item of the queue (status open or deferred) about two claims,
// except plain duplicates, with the winner the precedence proposes and the
// rule it applied (contracts.PRECEDENCE_RULES). The title of a Resolution
// names the winner as "<winner> over <loser>"; "<a> or <b>" means no
// proposal: the person decides. A CONFLICTS_WITH with no item yet is listed
// too, with no winner. Blocking items come first.
//
// Parameters: none
CALL {
  MATCH (q:Resolution)-[:ABOUT]->(x)
  WHERE q.status IN ['open', 'deferred'] AND q.kind <> 'duplicate'
  WITH q, collect(x) AS about
  WITH q, about,
       CASE WHEN q.title CONTAINS ' over ' THEN split(q.title, ' over ')[0] END AS winner,
       CASE WHEN q.title CONTAINS ' over ' THEN split(q.title, ' over ')[1] END AS loser
  RETURN q.name AS item, q.kind AS kind, q.priority AS priority, q.status AS status, q.rule_applied AS rule_applied,
         q.proposal AS proposal, winner, loser,
         [x IN about WHERE x.name = winner | coalesce(x.rule, x.statement)][0] AS winner_text,
         [x IN about WHERE x.name = loser | coalesce(x.rule, x.statement)][0] AS loser_text,
         [x IN about | x.name + ' (' + x.status + ')'] AS claims
  UNION ALL
  MATCH (a)-[:CONFLICTS_WITH]->(b)
  WHERE NOT EXISTS { MATCH (a)<-[:ABOUT]-(:Resolution)-[:ABOUT]->(b) }
  RETURN null AS item, 'conflict' AS kind, null AS priority, 'open' AS status, 'owner_decides' AS rule_applied,
         null AS proposal, null AS winner, null AS loser, null AS winner_text, null AS loser_text,
         [a.name + ' (' + a.status + ')', b.name + ' (' + b.status + ')'] AS claims
}
RETURN item, kind, priority, status, rule_applied, proposal, winner, loser, winner_text, loser_text, claims
ORDER BY CASE priority WHEN 'blocking' THEN 0 WHEN 'important' THEN 1 WHEN 'can_wait' THEN 2 ELSE 3 END, kind, item
