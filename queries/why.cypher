// why: the incident behind a rule.
//
// Follows BORN_FROM from the rule to what actually went wrong, and IN_FAMILY
// to the kind of mistake it belongs to. One row per incident; a rule with no
// recorded incident still returns one row, with the incident columns null.
//
// Parameters
//   $rule   the name of the rule
MATCH (r:Rule {name: $rule})
OPTIONAL MATCH (r)-[:BORN_FROM]->(i:Incident)
OPTIONAL MATCH (r)-[:IN_FAMILY]->(f:Family)
RETURN r.name AS rule, r.title AS title, r.status AS status, r.rule AS text, r.why AS why,
       r.how_to_apply AS how_to_apply, r.origin AS origin, r.created_on AS created_on,
       r.confirmed_on AS confirmed_on, r.review_reason AS review_reason,
       i.name AS incident, i.title AS incident_title, i.happened_on AS happened_on,
       i.what_happened AS what_happened, f.name AS family
ORDER BY happened_on, incident, family
