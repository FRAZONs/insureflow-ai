---
description: Run a security-agent review over a path (default: changes since last commit)
argument-hint: "[path]"
---

Delegate to **security-agent** to review `$ARGUMENTS` (if empty: the files listed by `git diff --name-only HEAD` plus untracked files).

The agent must follow its checklist and output format: a findings table, the areas confirmed clean, the areas not checked, and any scanners that could not run.

Relay the findings to the user unchanged. Do not apply fixes unless the user asks. Fixes are then assigned to the agent that owns the path (skill.md §15).
