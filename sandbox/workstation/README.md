# Example workstation

A small stand-in for a real project. Lastro uses it for two things:

- `package.json` is the target of an anchor. The rule "install with pnpm" depends on this file declaring pnpm; change the `packageManager` line and `lastro check` sends the rule to review.
- `.claude/settings.json` wires a Claude Code hook that only exists inside this folder. Start Claude Code here and the session opens with the rules in force for this project. The repository root has no hook on purpose.

The hook reads `.lastro/index.json` at the repository root. Run `python -m lastro sync` once to create it.
