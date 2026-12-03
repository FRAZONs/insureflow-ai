# CLAUDE.md: InsureFlow AI

This file is loaded automatically at the start of every Claude Code session in this repo.

## Binding reference

@skill.md

`skill.md` (imported above) is the binding implementation reference. REQUIREMENTS.md defines *what* to build. ARCHITECTURE.md explains *why* it is built this way. Read the relevant ARCHITECTURE.md section before touching a service.

## Ground rules

1. **No silent architecture changes.** Do not change a technology, service boundary, DB ownership rule, API contract, event schema or env var name without: proposing it (reason, alternatives, impact), getting user approval, and recording an ADR in ARCHITECTURE.md §2.
2. **Six domain services stay six separate Flask apps.** Never merge them, share a DB between them, or let one read another's database.
3. **Never claim success that was not observed.** "Done" means `python scripts/validate.py` (or the relevant subset) was run in this session and its real output is quoted. When a step could not run (missing tool, token or Docker), say **skipped** and give the reason. Never say "passed" for a skipped step.
4. **Never commit secrets.** Only `.env.example` holds placeholders. Use `change-me` values in examples.
5. **Work one milestone at a time** (docs/MILESTONES.md). Finish its verification gate before starting the next one.
6. **Keep the docs in sync.** When behavior changes, update the service README, OpenAPI snapshot, CHANGELOG.md `[Unreleased]` and, if relevant, ARCHITECTURE.md and skill.md in the same change set.
7. **Git:** commit only when the user asks. Use Conventional Commits that reference requirement IDs, for example `feat(claims): enforce transitions (FR-CLM-03)`.

## Current state

- Release: **v1.0.0** (2026-12-03). M0 to M8, M10 and M11 are built; M9 (Kubernetes) is skipped by decision (ADR-21). Status per milestone, and the gate items still open, are in docs/MILESTONES.md ("Status at v1.0.0"). CI is green on `main`; gate results are in CHANGELOG.md.
- Built: six services, gateway, frontend, compose stack (end-to-end smoke test passes in CI), the AI assistant with knowledge retrieval (live: gpt-5-nano in Azure AI Foundry; demo mode without keys), the advisory AI claim review (FR-AI-13, ADR-22), Azure Blob Storage for documents, CI/CD to GHCR with a release workflow behind a required reviewer on the `production` environment, monitoring and backup/restore (ADR-21). Code is on GitHub: `FRAZONs/insureflow-ai`.
- New work goes under CHANGELOG.md `[Unreleased]` and ships in the next version.
- Approved: REQUIREMENTS.md, ARCHITECTURE.md, skill.md v0.1.0 (2026-12-01); they are v1.0.0 with the release, including the approved amendments ADR-19 to ADR-22
- Resolved defaults: `AGENT` = human agent. ai-agent is a 7th, non-domain component with `agent_db`. `start_policy_application` tool added. LLM provider is gpt-5-nano in Azure AI Foundry behind an adapter (ADR-20; Anthropic removed 2026-12-02), plus demo mode. Snyk and Azure steps are reported as *skipped* until credentials exist.

## Commands

| Task | Command |
|---|---|
| Full validation harness | `python scripts/validate.py` |
| One service | `python scripts/validate.py --service identity-service` |
| List checks without running | `python scripts/validate.py --list` |
| Tooling setup | `python -m venv .venv && .venv/Scripts/python -m pip install -r requirements-dev.txt` |

Slash commands: `/validate`, `/new-service <name>`, `/review-security [path]`, `/implement-milestone <Mx>`.

## Multi-agent orchestration

The specialized subagents live in `.claude/agents/`. VS Code Copilot workspace profiles for the same roles, plus a milestone orchestrator, live in `.github/agents/`; select `insureflow-orchestrator` to coordinate a milestone there. The directory ownership table is in skill.md §15. The orchestrator assigns work **sequentially per path**: the next agent starts on a path only after the previous one has finished with it. Agents may run in parallel only on disjoint directories. The Claude Code workflow for a milestone is in `.claude/commands/implement-milestone.md`.

## Environment notes

Windows Server host. Use the Bash tool (Git Bash) or PowerShell. Minikube, `make` and `gh` are not installed, which is why the harness is a Python script.
