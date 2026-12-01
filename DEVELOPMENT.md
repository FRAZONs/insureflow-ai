# Development guide

## Prerequisites

| Tool | Version | Needed from |
|---|---|---|
| Python | 3.13+ (local tooling may use 3.14) | M0 |
| Docker + docker compose | 24+ | M1 (test Postgres is needed now) |
| Node.js | 20+ | M7 |
| kubectl, Minikube | current | M9 (Minikube is not installed on the dev host yet) |

GNU make and the GitHub CLI are not assumed. Every task runs through Python scripts.

## First-time setup

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt          # repo tooling + shared lib (editable)
cd services/identity-service && ../../.venv/Scripts/python -m pip install -r requirements-dev.txt
cp .env.example .env                                                  # replace every change-me value
```

`.env` is git-ignored. Never commit a real secret; only `.env.example` holds placeholders.

## Daily workflow

1. Pick the next item from the current milestone in [docs/MILESTONES.md](docs/MILESTONES.md).
2. Read the relevant section of ARCHITECTURE.md and the rules in skill.md.
3. Branch: `feat/<svc>-<topic>`, `fix/…` or `chore/…`.
4. Write code and tests. Name requirement IDs in test docstrings (`"""FR-ID-03: …"""`).
5. Run `python scripts/validate.py --service <svc>` and then the full `python scripts/validate.py`.
6. Update the service README, the OpenAPI snapshot and `CHANGELOG.md` under `[Unreleased]`.
7. Commit with Conventional Commits that reference IDs, e.g. `feat(identity): lock account after failed logins (FR-ID-05)`.

## Lint and format

```bash
python -m ruff check scripts services libs ai-agent
python -m ruff format scripts services libs ai-agent
```

Configuration lives in the root `pyproject.toml`; services inherit it.

## Running a service locally

See each service's README. For identity-service:

```bash
cd services/identity-service
flask --app wsgi db upgrade --directory migrations
flask --app wsgi create-admin
flask --app wsgi run --port 5001
```

docker compose, the gateway and `scripts/gen_keys.py` arrive with milestone M1.

## Changing shared things

Changes to API contracts, event schemas, env var names or `libs/insureflow-common` are cross-cutting (skill.md §15). They need a proposal, approval, matching updates to ARCHITECTURE.md and skill.md, and a shared-lib version bump.
