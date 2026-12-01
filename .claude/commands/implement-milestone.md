---
description: Orchestrate the specialized agents to implement one milestone from docs/MILESTONES.md
argument-hint: "<M1..M11>"
---

Implement milestone **$ARGUMENTS** from `docs/MILESTONES.md`. You are the orchestrator. Delegate work to the subagents in `.claude/agents/` and never let two agents write the same path at the same time (skill.md §15).

## Workflow

1. **Plan (architecture-agent).** Map the milestone scope to requirement IDs. List the contract decisions needed (endpoints, schemas, events, env vars). Anything not already in ARCHITECTURE.md or skill.md must be shown to the user for approval **before** coding.
2. **Build (backend-agent / frontend-agent).** One service or package per task, in dependency order. Agents may run in parallel only on disjoint directories (for example backend on `services/x` while devops works on `api-gateway/`).
3. **Test (testing-agent).** Write tests for the delivered code, run them, and report the real output. Failures go back to the owning build agent. Loop until green or blocked.
4. **Secure (security-agent).** Review the milestone's changes. Critical and High findings must be fixed (by the owning agent) before the gate.
5. **Ship (devops-agent).** Dockerfiles, compose, gateway, manifests and CI changes for the milestone.
6. **Gate.** Run the milestone's verification gate commands yourself. Record the actual results in CHANGELOG.md. Update the "Current state" section in CLAUDE.md.
7. **Report** to the user: what was built (with FR IDs), the gate results verbatim, skipped checks with reasons, known gaps, and the next milestone. Stop and wait for approval.

Do not commit unless the user asks.
