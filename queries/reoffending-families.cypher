// reoffending-families: the kinds of mistake that keep coming back.
//
// A family groups the rules about one kind of mistake. Every rule points at
// the incident that created it, so a family with several incidents is a
// mistake that happened again after a rule about it already existed. Those
// are the families where the rules are not reaching the agent, or are not
// enough.
//
// Parameters
//   $min_incidents   smallest number of incidents for a family to be listed
//                    (2 means the mistake came back at least once)
MATCH (f:Family)<-[:IN_FAMILY]-(r:Rule)
OPTIONAL MATCH (r)-[:BORN_FROM]->(i:Incident)
WITH f, r, i
ORDER BY i.name
WITH f, count(DISTINCT r) AS rules, count(DISTINCT i) AS incidents,
     count(DISTINCT CASE WHEN r.status = 'active' THEN r.name END) AS in_force,
     collect(DISTINCT i.name) AS incident_names
WHERE incidents >= $min_incidents
RETURN f.name AS family, f.title AS title, incidents, rules, in_force, incident_names
ORDER BY incidents DESC, family
