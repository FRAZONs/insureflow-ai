# InsureFlow AI

An insurance management platform: six Flask microservices (identity, customer, policy, quote, claims, billing), an Nginx API gateway, a React frontend and an AI assistant built as a *model + harness*. Pricing and payments are **simulated and labelled as such**.

![InsureFlow AI system architecture](docs/system-architecture.svg)

> Status: milestone **M0 (Foundations)**. Only `identity-service` and the shared library exist so far. See [docs/MILESTONES.md](docs/MILESTONES.md).

## Documents

| Document | What it covers |
|---|---|
| [REQUIREMENTS.md](REQUIREMENTS.md) | *What* to build, with `FR-*` / `NFR-*` IDs |
| [ARCHITECTURE.md](ARCHITECTURE.md) | *Why* it is built this way: services, ADRs, sequences, state machines |
| [skill.md](skill.md) | Binding implementation rules (conventions, contracts, security, testing) |
| [docs/CONTRACTS.md](docs/CONTRACTS.md) | Cross-service API and event contracts |
| [docs/MILESTONES.md](docs/MILESTONES.md) | Delivery plan and verification gates |
| [DEVELOPMENT.md](DEVELOPMENT.md) | Local setup and daily workflow |
| [TESTING.md](TESTING.md) | Test layers, the validation harness, the test database |
| [CHANGELOG.md](CHANGELOG.md) | Changes and recorded gate results |
| [CLAUDE.md](CLAUDE.md) | Ground rules for AI-assisted work in this repo |

## Quick start

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt   # Windows (use .venv/bin on Linux/macOS)
python scripts/validate.py                                     # full validation harness
```

## Repository layout

```
services/        six domain services (one Flask app + one database each)
libs/            insureflow-common, the shared library
ai-agent/        AI assistant (M8)
api-gateway/     Nginx gateway (M1)
frontend/        React + Vite (M7)
database/init/   role and database creation SQL (M1)
k8s/             Kustomize base and overlays (M9)
scripts/         validate.py and its self-tests
.claude/         subagents, skill and slash commands for Claude Code
```
