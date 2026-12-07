// visibility-gap: claims in force that one agent reads and another does not.
//
// An agent reads a claim when a file it loads (always or on task) mentions
// it. Listed: every claim some agent reads and some other agent does not,
// with who reads it and who does not. A claim no agent reads is in
// `unreached`, not here.
//
// Parameters
//   $mode   'always' compares only what agents read at the start; null also counts on_task
MATCH (everyone_agent:Agent)
WITH collect(everyone_agent.name) AS everyone
MATCH (c)-[:MENTIONED_IN]->(:Source)<-[l:LOADS]-(a:Agent)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] AND c.status = 'active'
  AND ($mode IS NULL OR l.mode = $mode)
WITH everyone, c, collect(DISTINCT a.name) AS readers
WHERE size(readers) < size(everyone)
RETURN c.name AS claim, toLower(labels(c)[0]) AS category, c.title AS title, c.weight AS weight,
       readers AS read_by, [x IN everyone WHERE NOT x IN readers] AS not_read_by
ORDER BY weight DESC, claim
