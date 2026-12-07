// coverage: files of this notebook with no card, and claims with no mention. Both must be zero.
//
// A file of the notebook was read when a claim of this vault mentions it
// or its card is here as a Reference (the load keeps the card of every
// file whose claims went elsewhere). A claim always points at the file and
// the line it was read in. Files of other notebooks or of an agent memory
// that are here because an agent loads them are counted in their own vault.
//
// Parameters
//   $notebook   the notebook of the vault (`lastro query` reads it from the vault marker)
OPTIONAL MATCH (s:Source)
WHERE s.notebook = $notebook
WITH s, CASE WHEN s IS NULL THEN 1
             ELSE COUNT { (s)<-[:MENTIONED_IN]-() } + COUNT { (s)<-[:FROM_SOURCE]-(:Reference) } END AS evidence
WITH count(s) AS sources, collect(CASE WHEN evidence = 0 THEN s.path END) AS sources_without_card
OPTIONAL MATCH (c)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory']
WITH sources, sources_without_card, c,
     CASE WHEN c IS NULL THEN 1 ELSE COUNT { (c)-[:MENTIONED_IN]->(:Source) } END AS mentions
WITH sources, sources_without_card, count(c) AS claims, collect(CASE WHEN mentions = 0 THEN c.name END) AS claims_without_mention
RETURN sources, size(sources_without_card) AS missing_cards, sources_without_card,
       claims, size(claims_without_mention) AS missing_mentions, claims_without_mention
