// anchor-drift: rules that depend on something that changed.
//
// An anchor is a fact a rule was written for: a file that says the machine has
// 16 GB, a tool on PATH, a version, a date. `lastro check` looks at each one.
// This query walks from every anchor the last check found broken to the rules
// tied to it. A rule sent to review stays there after its anchor recovers,
// because a person has to decide, so those rules are listed too.
//
// Parameters: none
MATCH (r:Rule)-[:ANCHORED_ON]->(a:Anchor)
WHERE a.state = 'broken'
   OR (r.status = 'under_review' AND r.review_reason STARTS WITH 'anchor ' + a.name + ' ')
RETURN a.name AS anchor, a.kind AS kind, a.target AS target, a.state AS state, a.detail AS detail,
       toString(a.checked_on) AS checked_on, r.name AS rule, r.status AS rule_status,
       r.review_reason AS review_reason
ORDER BY anchor, rule
