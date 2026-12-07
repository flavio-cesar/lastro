// research-for: the research and reports about a subject, only when asked.
//
// References come from the cards of research files (and of any file whose
// claims went to another vault). They stay out of the brief; this query is
// how an agent finds them. Research (tier T3) comes first, newest first.
//
// Parameters
//   $subject   words to look for in the title, the summary or the path; null lists every reference
MATCH (r:Reference)
WHERE $subject IS NULL
   OR toLower(coalesce(r.title, '')) CONTAINS toLower($subject)
   OR toLower(coalesce(r.summary, '')) CONTAINS toLower($subject)
   OR toLower(coalesce(r.source_path, '')) CONTAINS toLower($subject)
OPTIONAL MATCH (r)-[:FROM_SOURCE]->(s:Source)
WITH r, s, CASE s.layer WHEN 'T3' THEN 0 ELSE 1 END AS rank
RETURN r.name AS reference, r.title AS title, r.date_on AS date, r.summary AS summary, r.source_path AS path,
       r.tokens AS tokens, r.has_decision AS has_decision, s.layer AS layer
ORDER BY rank, date DESC, reference
