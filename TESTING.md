# Testing guide

The rules (layers, coverage gate, Definition of Done) are in skill.md §12. This file explains how to run things.

## Validation harness

`scripts/validate.py` is the single command that checks the project. Every check ends as **PASS**, **FAIL** or **SKIP**. A SKIP always carries a reason and is never a pass. The exit code is 1 if any check fails.

```bash
python scripts/validate.py                              # everything
python scripts/validate.py --service identity-service   # one service
python scripts/validate.py --only lint                  # checks whose name contains "lint"
python scripts/validate.py --list                       # list checks without running them
python scripts/validate.py -v                           # print each command's output
```

| Check | What it does | Skips when |
|---|---|---|
| `docs` | Required documents exist | never |
| `claude-config` | Subagents, skill and commands have valid frontmatter | never |
| `secrets` | Built-in secret scanner plus gitleaks if installed; `.env.example` holds placeholders only | never (gitleaks itself runs in CI) |
| `lint` | `ruff check` and `ruff format --check` | no Python sources |
| `harness-selftest` | `pytest scripts/tests` | no `scripts/tests` |
| `compose` | `docker compose config` | no `docker-compose.yml` (M1) or no Docker |
| `frontend` | `npm run lint/test/build` | no `frontend/package.json` (M7) |
| `k8s` | `kubectl kustomize` on every overlay | no overlays (M9) or no kubectl |
| `<svc>:structure` | Standard service layout | never |
| `<svc>:tests` | pytest with coverage (fail under 80%) | never |
| `<svc>:migrations` | Migration round-trip | until wired up in M1 |

## Test database

Integration tests use a real PostgreSQL 16. Each test session creates and drops its own database. By default the tests connect to `postgresql+psycopg://postgres:postgres@localhost:55432/postgres`; override it with `TEST_DATABASE_URL`.

```bash
docker run -d --name insureflow-testdb -e POSTGRES_PASSWORD=postgres -p 55432:5432 postgres:16-alpine
```

These are throwaway local test credentials, not secrets. CI starts the same database as a service container.

## Service tests

```bash
cd services/identity-service
python -m pytest                 # unit + integration
python -m pytest tests/unit      # no database needed
```

## Continuous integration

`.github/workflows/ci.yml` runs on every push to `main` and every pull request:

- `gitleaks`: secret scan over the full git history.
- `validate`: installs tooling and every service's dev requirements, then runs `python scripts/validate.py` against a Postgres service container.

The full pipeline (contract tests, migration checks, image builds, Snyk, Trivy, deploys) arrives in M10.
