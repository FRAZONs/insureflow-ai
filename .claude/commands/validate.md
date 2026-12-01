---
description: Run the InsureFlow validation harness and report real results
argument-hint: "[--service <name>] [--only <check>]"
---

Run the project validation harness from the repo root:

```
python scripts/validate.py $ARGUMENTS
```

Then report:
1. The summary table exactly as printed (check, status, duration).
2. For each FAIL: the failing command, the relevant error lines, and the likely cause.
3. For each SKIP: the stated reason. A skip is **not** a pass.

Do not fix anything unless asked. Do not describe the project as passing if any check failed.
