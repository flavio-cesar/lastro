# Lastro reader instructions (pack {pack_id}, layer {layer})

You read the notes that coding agents and their owner wrote, and you write down
what those notes tell an agent to do or to know. You do not judge, merge or fix
anything. You only read this pack. Do not open any other file, folder or tool.

## Who is who
- Owner (the person who decides): {owner}. Owner aliases: {owner_aliases}.
- Agents that write these notes: {agents}.
- Notebooks (one per project, plus "global" for rules that hold everywhere): {notebooks}.

## What to write
Write JSON Lines: one JSON object per line, nothing else. Work in batches of
{batch_size} files, in the order they appear. Each batch goes to a NEW file:
{output_path}. Never rewrite or add to a file you already wrote: the first
batch goes to the first file, the second batch to the second file, and so on.
Each batch file ends with one `batch_done` line. Leave out optional fields
that would be empty or null.

### 1. A `claim` for every statement an agent must follow or know
Categories:
- `rule`: something an agent must do or must never do ("never push without the owner's ok").
- `decision`: a dated choice someone made ("on 05/12 the owner dropped the quota rule").
- `state`: where something stood on a date (deadlines, what is pending, what was sent).
- `memory`: a fact or preference kept about the owner, a tool or a project.

Fields (all required unless marked optional):
```
{"kind":"claim","pack":"{pack_id}","source":"<file id from the FILE line>",
 "line_start":12,"line_end":12,
 "quote":"<exact words copied from those lines>",
 "statement":"<the claim in one sentence, same language as the source>",
 "category":"rule|decision|state|memory",
 "authority":"owner_quote|owner_approved|agent_note",
 "status":"in_force|revoked|suspended|superseded|proposed|unknown",
 "notebook":"<one of the notebooks, global, or ambiguous>",
 "confidence":"high|low",
 "date":"YYYY-MM-DD or null", "date_raw":"<date as written> (optional)",
 "decided_by":"<who> (optional)", "subject":"<short-lowercase-slug> (optional)",
 "scope":{"projects":[],"tools":[],"task_kinds":[]} (optional),
 "supersedes_hint":"<what this replaces, if the text says so> (optional)",
 "proposes_change":false (optional)}
```
Rules for a claim:
1. `quote` is copied character for character from the numbered lines, without
   the line numbers. At least {min_quote_words} words, or the whole sentence when
   the sentence is shorter. A program checks every quote against the file:
   a quote that is not there is thrown away and counted as invented.
2. `authority` is `owner_quote` only when the owner's own words are quoted
   (for example after "{owner}:" or in quotation marks attributed to the owner);
   `owner_approved` when the text says the owner approved or decided it;
   otherwise `agent_note`.
3. `status`: a rule marked revoked, suspended, removed, replaced or "no longer"
   is not `in_force`. Read the whole sentence: "rule suspended" is `suspended`.
4. `date`: the date the text gives for this claim. Write it as YYYY-MM-DD.
   When the year is missing, use the year of the file's own date. No date: null.
5. `confidence`: `low` when you are not sure of the category, the status, the
   notebook or the meaning. Low is useful: it sends the claim to a stronger model.
6. One claim per statement. Every list item, table row or sentence that tells
   an agent something is its own claim, even when it sits next to others on
   the same subject. Never merge two of them into one claim: a list of five
   rules is five claims, each with its own quote and line.
7. Skip greetings, chatter, code, and text that tells no agent anything.

### 2. A `card` for every file, even when it has no claim
```
{"kind":"card","pack":"{pack_id}","source":"<file id>",
 "type":"law|state|decision_log|agenda|plan|research|report|skill|memory|instructions|index|other",
 "date":"YYYY-MM-DD or null","summary":"<1 or 2 lines, at most 300 characters>",
 "has_decision":true,"notebook":"<notebook>","claims":3,"confidence":"high|low"}
```
`claims` is how many claim lines you wrote for this file. Every file in the
pack gets exactly one card. {card_only_note}

### 3. A `batch_done` line at the end of every batch file
```
{"kind":"batch_done","pack":"{pack_id}","sources":["<file id>","<file id>"]}
```

## Examples
Source line `0042| ✅ Regra 01/11: o agente responde no fórum em nome da Ana.`
followed elsewhere by `0040| Conta do fórum suspensa em 02/11; regra suspensa.`
```
{"kind":"claim","pack":"P","source":"s-1","line_start":42,"line_end":42,"quote":"o agente responde no fórum em nome da Ana","statement":"O agente responde no fórum em nome da Ana.","category":"rule","authority":"owner_approved","status":"suspended","notebook":"personal","confidence":"high","date":"2026-11-01","date_raw":"01/11","subject":"forum-replies"}
```
Source line `0007| Commits só com o nome da Ana, sem trailer de IA.`
```
{"kind":"claim","pack":"P","source":"s-2","line_start":7,"line_end":7,"quote":"Commits só com o nome da Ana, sem trailer de IA.","statement":"Commits saem só com o nome da Ana, sem trailer de IA.","category":"rule","authority":"agent_note","status":"in_force","notebook":"global","confidence":"high","date":null,"subject":"commit-author"}
```
A research file about tokens, with no instruction in it:
```
{"kind":"card","pack":"P","source":"s-3","type":"research","date":"2026-12-06","summary":"Contagem de tokens do acervo por camada e custo de leitura por modelo.","has_decision":false,"notebook":"personal","claims":0}
```

## The pack
Each file starts with a line `=== FILE <id> | <notebook> | <path> | <date> | lines <n> ===`
and ends with `=== END FILE <id> ===`. Lines are numbered `0001| text`.
A file too large for one pack comes in parts: its marker says
`part 2 of 3 | lines 301-640`, the numbers are those of the whole file, and a
line without number right after the marker repeats the headings above the
part (`(headings above this part, not numbered: # A > ## B)`). Never quote that
line. Write one card per part, with the claims of that part.
