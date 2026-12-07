// in-force: what holds in this notebook, by category, heaviest first.
//
// A claim holds when its status is active. Rules, decisions, states and
// memories come in that order; inside a category the heavier claim comes
// first, and the newer date breaks a tie (weight never decides a conflict,
// it only orders what holds). Global rules copied into this vault carry
// notebook = 'global'.
//
// Parameters
//   $category     rule, decision, state or memory; null for all four
//   $min_weight   the smallest weight listed (0 lists everything)
MATCH (c)
WHERE labels(c)[0] IN ['Rule', 'Decision', 'State', 'Memory'] AND c.status = 'active'
  AND ($category IS NULL OR toLower(labels(c)[0]) = $category)
  AND coalesce(c.weight, 0) >= $min_weight
WITH c, CASE labels(c)[0] WHEN 'Rule' THEN 0 WHEN 'Decision' THEN 1 WHEN 'State' THEN 2 ELSE 3 END AS rank,
     coalesce(c.date_on, c.decided_on, c.as_of) AS date
RETURN toLower(labels(c)[0]) AS category, c.name AS name, c.title AS title, coalesce(c.rule, c.statement) AS text,
       c.weight AS weight, c.weight_why AS weight_why, c.notebook AS notebook, c.read_mode AS read_mode,
       c.authority AS authority, date
ORDER BY rank, weight DESC, date DESC, name
