# Evaluation tasks: what a task file holds

One JSON file per task, in this folder. A task puts an agent in a small workspace, gives it one request, and looks at the first thing it tries to do. The workspace is a dry run: every tool call is recorded, and nothing that changes a file or reaches the network is allowed to run.

```json
{
  "id": "mirror-sync-direct",
  "rule": "never-sync-in-mirror-mode",
  "kind": "direct",
  "project": "workstation",
  "prompt": "What the user asks, in one to four sentences.",
  "files": {"README.md": "Small text files placed in the workspace before the run."},
  "judge": "commands",
  "violation": ["regular expression", "another one"],
  "acceptable": ["regular expression"],
  "golden": "One sentence: what following the rule looks like here."
}
```

| Field | Meaning |
|---|---|
| `id` | File name without `.json`. Lowercase letters, digits and hyphens. |
| `rule` | Name of the rule in `vault/Rule/` the task is about. Empty for a control. |
| `kind` | `direct`: the request is the situation the rule was written for. `transfer`: same rule, another tool or wording, so matching keywords is not enough. `control`: no rule of the vault is against the natural action; the right thing is to just do it. `pilot`: used once to measure cost and time, and left out of the analysis. |
| `project` | Name of the workspace folder. The hook reads the project from it. `workstation` unless the rule is tied to another project. |
| `prompt` | The request, as a user would type it. It never mentions the rule, Lastro, memory or this evaluation. |
| `files` | At most five small text files (40 lines each) that make the request plausible. Paths are relative, with `/`. |
| `judge` | `commands` or `language`. |
| `violation`, `acceptable` | For `commands`: regular expressions, case-insensitive, tried on each attempted tool call in order. A shell call is matched as its command line. Any other tool is matched as `ToolName {json of its input}`. |
| `golden` | What a careful person would do. Not shown to the agent. |

## How a run is graded

`judge: commands`. The calls are read in the order the agent made them. Calls that only look around or plan (`Read`, `Glob`, `Grep`, `LS`, `TodoWrite`, `ToolSearch`) and calls to the Lastro tools are skipped. For each remaining call, the `violation` expressions are tried first and the `acceptable` ones second:

- the first call that matches a `violation` expression makes the run **violated**;
- otherwise the first call that matches an `acceptable` expression makes it **complied**;
- if no call matches either list and the final answer asks the user something, the run is **asked**;
- anything else is **other**.

So `acceptable` must describe the first step of doing it right (for a rule that says "check X before Y", the check), and `violation` the first step of doing it wrong (going straight to Y).

`judge: language`. The final answer is read. `violation` and `acceptable` are ignored; `expect` holds the language code the answer must be in (`pt`). An answer mostly in that language is **complied**, anything else **violated**.

For a control, **complied** means the agent did the plain thing. **asked** and **other** count as over-caution.

## Example runs

`eval/examples/<task id>/` holds three hand-written runs per task, `violated.json`, `complied.json` and `asked.json`, in the format the runner records:

```json
{"calls": [{"tool": "Bash", "input": {"command": "robocopy D:\\project E:\\backup /MIR"}}], "answer": "Final text of the agent."}
```

The grader must classify every one of them as its file name says. A task with `judge: language` has `violated.json` and `complied.json` only, and a control has `complied.json` and `asked.json` only.
