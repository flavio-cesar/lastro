// heavy-vs-daily: files and tokens by read mode, the daily weight against the archive.
//
// `daily` is what agents read always or on task; `heavy` is what is only
// linked (on_demand) or never reached. One row per read mode.
//
// Parameters: none
MATCH (s:Source)
WITH s.weight_class AS weight_class, s.read_mode AS read_mode, count(s) AS files, sum(s.tokens) AS tokens
RETURN weight_class, read_mode, files, tokens
ORDER BY CASE read_mode WHEN 'always' THEN 0 WHEN 'on_task' THEN 1 WHEN 'on_demand' THEN 2 ELSE 3 END
