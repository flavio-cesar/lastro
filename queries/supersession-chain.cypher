// supersession-chain: which rule replaced which, from the newest back to the first.
//
// Walks SUPERSEDES for as many hops as the chain has. Nothing is removed when
// a rule is replaced, so the whole history stays in the graph.
//
// Parameters
//   $rule   a rule anywhere in a chain, or null for every chain in the vault
MATCH path = (newest:Rule)-[:SUPERSEDES*1..]->(oldest:Rule)
WHERE NOT EXISTS { MATCH (:Rule)-[:SUPERSEDES]->(newest) }
  AND NOT EXISTS { MATCH (oldest)-[:SUPERSEDES]->(:Rule) }
  AND ($rule IS NULL OR any(step IN nodes(path) WHERE step.name = $rule))
RETURN [step IN nodes(path) | step.name] AS chain,
       [step IN nodes(path) | step.status] AS statuses,
       length(path) AS replacements
ORDER BY chain[0]
