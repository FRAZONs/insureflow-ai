# InsureFlow AI: Engineering Skill Reference

> **Read this file before modifying any project file.** It is the binding implementation reference for humans and AI agents.
> If a task seems to need a deviation, **stop and propose it** (with the reason, alternatives and impact). Then record the approved change as an ADR in ARCHITECTURE.md §2. Do not deviate silently.

Version 1.0.0 · Status: **Approved** 2026-12-01, kept in sync with ADR-19 to ADR-22 · Source of truth for *what*: [REQUIREMENTS.md](REQUIREMENTS.md) · for *why*: [ARCHITECTURE.md](ARCHITECTURE.md)

---

## 1. Project overview

InsureFlow AI is an insurance management platform made of **six Flask microservices** (identity, customer, policy, quote, claims, billing), an **Nginx API gateway**, a **React frontend**, and an **AI assistant** (`ai-agent`). The assistant is built as a *model + harness*: the LLM proposes actions and a deterministic harness validates, authorizes, confirms, executes and audits them.

It is a demonstration of production engineering: real APIs, real databases, real tests. Pricing and payments are **simulated and labelled as such**.

## 2. Business requirements (pointer)

All functional and non-functional requirements live in REQUIREMENTS.md with IDs (`FR-*`, `NFR-*`). Rules:

- Every PR/feature names the requirement IDs it implements.
- Every test that verifies a requirement includes the ID in its docstring, for example `"""FR-CLM-03: invalid transition returns 409."""`.
- Do not implement behavior that is not in REQUIREMENTS.md. Propose an addition first.

## 3. Service responsibilities and boundaries

| Service | Owns (only it may write) | Must NOT |
|---|---|---|
| identity-service | users, credentials, tokens, roles, service clients | store customer profile data |
| customer-service | profiles, addresses, KYC docs/status, agent assignment | issue tokens, price anything |
| policy-service | products, policies, policy lifecycle | compute premiums (it copies them from the quote) |
| quote-service | quotes, pricing rules, underwriting decisions | create policies |
| claims-service | claims, claim documents, claim history | move money |
| billing-service | payments, invoices, refunds, payouts, idempotency keys | change policy/claim status directly (it emits events instead) |
| ai-agent | conversations, pending actions, tool audit, approved knowledge documents (reference only), advisory claim reviews (FR-AI-13) and KYC checks (FR-AI-16) | hold DB credentials for any domain DB, or call `/internal/*`. The exceptions (ADR-22, ADR-23): `ai-agent-worker` reads claims-service's review bundle and document content, and customer-service's KYC bundle and KYC document content, with the `ai-agent` SERVICE identity. Chat tools never do. |
| api-gateway | routing, edge security | contain business logic |

**Boundary rules**

1. A service touches **only its own database**. Other data comes from the owning service's API or events.
2. Cross-service references are UUIDs. There are never cross-DB foreign keys or joins.
3. Service-to-service calls use `/internal/*` endpoints with a `SERVICE` token, through `insureflow_common.http.ServiceClient` (never raw `requests`).
4. One agent or developer modifies one service directory per change set, unless the change is explicitly a cross-cutting contract change (see §15).

## 4. Technology stack (pinned majors)

| Area | Choice |
|---|---|
| Language | Python 3.13 in containers (local dev tooling may use 3.14) |
| Web | Flask 3.x, flask-smorest (OpenAPI 3 + validation), marshmallow 3 |
| Data | PostgreSQL 16, SQLAlchemy 2.x (2.0-style `select()`), Flask-Migrate/Alembic, psycopg 3 |
| Auth | PyJWT (RS256) + cryptography, argon2-cffi |
| Resilience | requests, urllib3 Retry, pybreaker |
| Messaging | RabbitMQ 3.13, pika (from M5) |
| Server | gunicorn (gthread workers) |
| Observability | python-json-logger, prometheus-flask-exporter |
| Tests | pytest, pytest-cov, schemathesis, responses (HTTP mocking) |
| Lint/format | ruff (lint + format), mypy on `libs/` and `ai-agent/harness` |
| Frontend | React 18, Vite, TypeScript, Tailwind CSS, React Router, TanStack Query, react-hook-form + zod, Recharts, Vitest + Testing Library, Playwright |
| AI | Provider adapters: `azure_foundry` (gpt-5-nano in Azure AI Foundry via the `openai` SDK, ADR-20), `demo` (no deps) |
| Infra | Docker, docker compose, Nginx, Kubernetes + Kustomize, GitHub Actions, Azure (AKS, ACR, Key Vault, PostgreSQL Flexible Server, Blob Storage) |

**Adding a dependency** needs a one-line justification in the PR and in the service README's "Dependencies" section. Prefer the standard library and the existing stack.

## 5. API contracts and conventions

### 5.1 General

- JSON only (`application/json; charset=utf-8`), except multipart uploads and the invoice HTML view.
- Resource names are plural and kebab-case: `/api/pricing-rules`. JSON fields are `snake_case`.
- IDs are UUIDv4 strings. Human-readable numbers (`policy_number`, `claim_number`) are separate fields.
- Timestamps are ISO-8601 UTC with `Z` (`2026-12-01T10:00:00Z`). Dates are `YYYY-MM-DD`.
- **Money:** an object `{"amount": 1250000, "currency": "INR"}`, where the amount is an integer in **paise**. Floats are never used for money.
- Enums are `UPPER_SNAKE_CASE` strings.
- Every response carries `X-Request-ID`. Services propagate the incoming value or generate one.

### 5.2 Pagination and filtering

Query params: `page` (1-based, default 1), `per_page` (default 20, max 100), `sort` (`created_at` or `-created_at`), plus resource-specific filters. Response:

```json
{ "items": [ ... ], "page": 1, "per_page": 20, "total": 134, "pages": 7 }
```

### 5.3 Status codes (use exactly these meanings)

| Code | When |
|---|---|
| 200 | Successful GET/PUT/PATCH, or an idempotent replay |
| 201 | Resource created (include a `Location` header) |
| 202 | Accepted for async processing (for example a payment pending at the gateway) |
| 204 | Success with no body (logout, delete) |
| 400 | Malformed JSON or schema validation failure |
| 401 | Missing, invalid or expired token |
| 402 | Payment declined (billing only) |
| 403 | Authenticated but not permitted (role or ownership) |
| 404 | Not found, **or** exists but the caller may not know it exists (use for other customers' resources to avoid enumeration) |
| 409 | State conflict: invalid transition, duplicate, idempotency key reused with a different body |
| 413 | Upload too large |
| 415 | Unsupported media type |
| 422 | Valid syntax but business rule violated (`KYC_NOT_VERIFIED`, `CLAIM_NOT_ELIGIBLE`) |
| 423 | Account locked |
| 429 | Rate limited (include `Retry-After`) |
| 500 | Unexpected error (generic message only) |
| 503 | Dependency unavailable or circuit open (include `Retry-After`) |

### 5.4 Error envelope (every non-2xx response)

```json
{
  "error": {
    "code": "CLAIM_NOT_ELIGIBLE",
    "message": "The policy is not active for the incident date.",
    "details": [{ "field": "incident_date", "issue": "outside coverage period" }],
    "request_id": "7f3c…"
  }
}
```

`code` is a stable machine-readable constant (the frontend and agent branch on it). `message` is safe to show to a user. Stack traces, SQL, internal hostnames and other users' data **never** appear in responses.

### 5.5 Idempotency

`POST /api/payments` and `POST /api/payments/{id}/refund` **require** an `Idempotency-Key` header (UUID). Other POSTs may accept one. The stored key is bound to the user and a request-body hash. The same key with a different body returns 409.

### 5.6 OpenAPI

Every service serves `/openapi.json`, generated by flask-smorest. A snapshot is committed at `services/<svc>/openapi.json`. CI fails if the generated spec differs from the snapshot without the snapshot being updated (contract drift check). Consumers' expectations are captured in contract tests (§12).

## 6. Database ownership and data rules

- One database and one DB role per service (`identity_db` / `identity_svc`, and so on). Credentials come only from env vars (`DATABASE_URL`).
- Every schema change is an Alembic migration with a meaningful message. **Never edit a merged migration.** Migrations must pass `upgrade head → downgrade -1 → upgrade head` in CI.
- Required columns on every entity table: `id UUID PK`, `created_at timestamptz`, `updated_at timestamptz`. Add `version INTEGER` (optimistic locking) on aggregates with state machines (policies, claims, payments).
- Append-only tables (`audit_log`, `claim_history`, `tool_audit`) never get UPDATE/DELETE grants.
- No raw SQL string building. If `text()` is unavoidable, use bound parameters only, with a reviewer comment.
- Soft delete is used only where the requirements say "deactivate" (products, users). Otherwise data is immutable or state-machine driven.

## 7. Folder structure

### 7.1 Service template (all six services identical)

```
services/<name>-service/
├── app/
│   ├── __init__.py          # create_app(config) factory: extensions, blueprints, error handlers
│   ├── config.py            # Config classes reading env vars, validated at startup
│   ├── extensions.py        # db, migrate, api (smorest), metrics
│   ├── models/              # SQLAlchemy models (persistence only)
│   ├── schemas/             # marshmallow request/response schemas
│   ├── routes/              # blueprints: thin HTTP layer (parse → call service → serialize)
│   ├── services/            # business logic, transactions, ownership checks
│   ├── domain/              # pure logic: state machines, pricing, rules (no Flask/DB imports)
│   ├── clients/             # typed wrappers around other services' /internal APIs
│   ├── events/              # outbox writers, consumers (from M5)
│   └── cli.py               # flask commands (seed, expire-policies, relay)
├── migrations/
├── tests/
│   ├── unit/                # domain + services with fakes
│   ├── integration/         # real Postgres, HTTP via test client, mocked peers
│   └── conftest.py
├── openapi.json             # committed spec snapshot
├── Dockerfile
├── requirements.txt         # pinned runtime deps (pip-compile output)
├── requirements-dev.txt
├── pyproject.toml           # ruff/pytest config (inherits root settings)
└── README.md                # purpose, endpoints, env vars, run/test commands, dependencies
```

**Layering rule:** `routes → services → domain/models/clients`. `domain/` imports nothing from Flask, SQLAlchemy or `requests`, which makes it fast to unit-test. Blueprints contain no business logic.

### 7.2 Shared library

`libs/insureflow-common/insureflow_common/`: `auth.py` (JWKS cache, `@require_roles`, `current_user`), `errors.py` (exception hierarchy + Flask handlers + envelope), `logging.py` (JSON logs, request-id, PII redaction), `http.py` (`ServiceClient` with timeouts/retry/breaker/service-token), `health.py`, `pagination.py`, `outbox.py`, `consumer.py`, `money.py`, `patterns.py` (ID number checks incl. the Aadhaar Verhoeff digit, phone check, free-text scan for instruction-like text and personal data, masking; 0.4.0). A change here is a **cross-cutting change** (§15).

## 8. Naming conventions

| Thing | Convention | Example |
|---|---|---|
| Service dir / image / K8s name | kebab-case `<name>-service` | `claims-service` |
| Python modules/functions/vars | snake_case | `submit_claim` |
| Classes | PascalCase | `ClaimStateMachine` |
| Constants / enums values | UPPER_SNAKE | `UNDER_REVIEW` |
| DB tables | plural snake_case | `claim_documents` |
| DB names / roles | `<svc>_db` / `<svc>_svc` | `claims_db` |
| Env vars | UPPER_SNAKE, service-agnostic names | `DATABASE_URL`, `POLICY_SERVICE_URL` |
| Error codes | UPPER_SNAKE nouns/states | `POLICY_NOT_ACTIVE` |
| Events | `<entity>.<past_tense_verb>` | `payment.succeeded` |
| Branches | `feat/<svc>-<topic>`, `fix/…`, `chore/…` | `feat/claims-status-machine` |
| Commits | Conventional Commits | `feat(claims): enforce status transitions (FR-CLM-03)` |
| React components | PascalCase files | `ClaimStatusBadge.tsx` |
| Frontend hooks | `useX` | `useClaims` |
| Agent tools | snake_case verbs | `get_claim_status` |

## 9. Configuration (environment variables)

Every service reads (and **fails fast at startup** when a required var is missing):

| Var | Example (dev) | Notes |
|---|---|---|
| `APP_ENV` | `development` / `staging` / `production` | Changes defaults (docs, log level) |
| `DATABASE_URL` | `postgresql+psycopg://claims_svc:…@postgres:5432/claims_db` | secret |
| `JWT_ISSUER` / `JWT_AUDIENCE` | `insureflow-identity` / `insureflow-api` | |
| `JWKS_URL` | `http://identity-service:5001/api/auth/.well-known/jwks.json` | not identity itself |
| `JWT_PRIVATE_KEY` (identity only) | PEM | secret (Key Vault in prod) |
| `SERVICE_CLIENT_ID` / `SERVICE_CLIENT_SECRET` | `claims-service` / … | secret |
| `<PEER>_SERVICE_URL` | `POLICY_SERVICE_URL=http://policy-service:5003` | |
| `HTTP_CONNECT_TIMEOUT` / `HTTP_READ_TIMEOUT` | `2` / `5` | seconds |
| `RABBITMQ_URL` | `amqp://…` | secret, from M5 |
| `STORAGE_BACKEND` / `AZURE_STORAGE_CONNECTION_STRING` / `AZURE_STORAGE_ACCOUNT_URL` / `STORAGE_CONTAINER` | `local` / `azure_blob` | customer/claims only; `azure_blob` needs the connection string (secret) or the account URL (managed identity) and fails fast without one (ADR-20) |
| `CORS_ALLOWED_ORIGINS` | `http://localhost:5173` | gateway |
| `LOG_LEVEL` | `INFO` | |
| `LLM_PROVIDER` / `AZURE_FOUNDRY_ENDPOINT` / `AZURE_FOUNDRY_API_KEY` / `AZURE_FOUNDRY_CHAT_DEPLOYMENT` | `demo` | agent only; `azure_foundry` = gpt-5-nano (ADR-20); any missing value means demo mode |
| `AI_AGENT_SERVICE_CLIENT_SECRET` / `CLAIM_REVIEW_DEBOUNCE_SECONDS` / `KYC_REVIEW_DEBOUNCE_SECONDS` | `change-me` / `30` / `20` | `ai-agent-worker` only (ADR-22, ADR-23): its `SERVICE_CLIENT_SECRET` (identity lists it in `SERVICE_CLIENTS`), and the wait after the last claim or KYC event before a review |
| `RAG_EMBEDDING_PROVIDER` / `AZURE_FOUNDRY_EMBEDDING_DEPLOYMENT` / `RAG_*` | `none` | agent only; `none` = full-text knowledge retrieval, `azure_foundry` = semantic (ADR-19, ADR-20) |

Templates live in `.env.example`. Real `.env` files are git-ignored. **Never** commit a real secret, even a "dev" one that resembles a real key format.

## 10. Authentication and authorization requirements

1. Every route declares its access explicitly: `@public`, `@require_roles("CLIENT", "ADMIN")`, or `@require_service`. A startup check **fails** if any route lacks a declaration (deny by default).
2. Token verification checks signature (RS256, `kid` from JWKS, cached 10 min, refreshed on an unknown `kid`), `exp`, `nbf`, `iss`, `aud`, and `typ` = `access`. Clock skew is 30 s.
3. Claims used: `sub` (user/customer UUID), `role`, `jti`, `exp`, `iat`. There is no PII in tokens beyond `sub` and `role`.
4. **Ownership** is checked in the service layer, not the blueprint. A CLIENT accessing another customer's resource gets **404** (not 403) to prevent enumeration. An AGENT is allowed only for assigned customers (checked via customer-service `/internal`, cached 60 s).
5. `SERVICE` tokens are accepted **only** on `/internal/*`, and user tokens are **rejected** on `/internal/*`.
6. The AI agent forwards the **user's** bearer token. It never uses a SERVICE token for user-facing tools. The only SERVICE token in ai-agent belongs to `ai-agent-worker` (claim review and KYC check), and claims-service and customer-service accept it on their two review endpoints each only (`sub == "ai-agent"`; ADR-22, ADR-23).

## 11. Security rules (non-negotiable)

- Never log or return: passwords, tokens, full identity numbers, card data, `DATABASE_URL`. Use the redacting logger.
- Never store card PAN or CVV, not even transiently in logs.
- Validate all input with marshmallow schemas using `unknown = RAISE`. Enforce length and range limits on every string and number.
- Uploads: allow-list MIME types checked by magic bytes, size ≤ 5 MB, random storage key (never the user's filename as a path), `Content-Disposition: attachment` on download.
- Passwords: Argon2id. Refresh tokens are stored as SHA-256 hashes.
- CORS: explicit allow-list from env. Never `*` with credentials.
- Rate limits at the gateway (and per-user in the agent).
- Security headers at the gateway (CSP, HSTS, X-Content-Type-Options, Referrer-Policy, X-Frame-Options).
- Dependencies pinned. Snyk + Trivy + gitleaks in CI. High or critical findings block merge unless there is a documented exception.
- Audit-log every: login success/failure, role change, KYC decision, policy state change, claim decision, payment, refund, config change, and agent tool execution.

## 12. Testing requirements

| Layer | Tooling | Requirement |
|---|---|---|
| Unit | pytest | Every `domain/` function and state machine, including every invalid transition. No network, no DB. |
| Integration | pytest + real Postgres (compose/CI service container) + `responses` for peers | Every endpoint: happy path, and 400/401/403/404 where applicable, plus at least one dependency-failure (503) test per sync dependency |
| Contract | schemathesis against `openapi.json` | All endpoints fuzzed for 5xx and schema conformance |
| Migration | harness script | upgrade → downgrade -1 → upgrade on an empty DB |
| Agent | pytest with `DemoProvider` + scripted fake provider | Arg validation, permission gate, confirmation single-use/expiry/arg-hash binding, grounding check, audit written |
| Frontend | Vitest + Testing Library; Playwright E2E against compose | Forms validation, loading/empty/error states, role-based routing |
| E2E smoke | `scripts/smoke.py` | Register → KYC → quote → apply → pay → active → claim → approve → settled, through the gateway |

Coverage gate: **≥ 80% lines** on `app/domain` and `app/services` per service.

**Definition of Done** (a feature is not complete until all of these hold):

1. Code + migration + schema + tests are written.
2. `python scripts/validate.py --service <svc>` passes, **and its real output is reported** (pass/fail counts). Never claim a pass that did not happen.
3. The OpenAPI snapshot is updated, and the service README endpoint table is updated.
4. CHANGELOG.md has an entry under `[Unreleased]` with the requirement IDs.
5. Security-relevant changes are reviewed by security-agent.

## 13. Error-handling standards

- Raise domain exceptions from `insureflow_common.errors` (`ValidationError`, `NotFound`, `Forbidden`, `Conflict`, `BusinessRuleViolation(code)`, `DependencyUnavailable`). Do not build responses by hand.
- Global handlers map exceptions to the envelope and status code (§5.3). Unknown exceptions give 500 with a generic message. The full traceback is logged with `request_id`.
- External calls: catch `requests` timeouts and breaker-open errors and convert them to `DependencyUnavailable` (503 + `Retry-After`). Apply the documented fallback (ARCHITECTURE §4.1) where one exists.
- DB: wrap each use case in one transaction (`with db.session.begin():`). Unique violations become 409. Optimistic-lock failures become 409 `CONCURRENT_MODIFICATION`.
- Consumers: a poison message goes to the DLQ after 5 attempts. Never ack before the transaction commits.
- Frontend: TanStack Query error boundaries map `error.code` to user-friendly messages. A 401 triggers one silent refresh, then a redirect to login.

## 14. Logging and observability

- JSON logs to stdout: `timestamp, level, service, request_id, user_id (sub), method, path, status, duration_ms, message`, with redaction applied.
- `/health/live` (no dependencies), `/health/ready` (DB + migrations at head + broker), `/metrics`.
- Never `print()`. Never log request bodies for auth, payment or KYC endpoints.

## 15. Agent collaboration and change control

- Specialized agents (`.claude/agents/`) own directories:
  - **architecture-agent**: `*.md` at root, `docs/`
  - **backend-agent**: `services/`, `libs/`, `ai-agent/`, `database/`
  - **frontend-agent**: `frontend/`
  - **testing-agent**: `**/tests/`, `scripts/validate.py`, `scripts/smoke.py`
  - **security-agent**: review only; it edits only when the orchestrator assigns a fix
  - **devops-agent**: `api-gateway/`, `k8s/`, `.github/`, `docker-compose*.yml`, `**/Dockerfile`
- Only **one agent writes to a given path at a time**. Parallel work is allowed only on disjoint directories.
- **Cross-cutting changes** (API contracts, event schemas, `libs/insureflow-common`, env var names) need: (1) a proposal with impact, (2) approval, (3) updates to ARCHITECTURE.md and skill.md in the same change set, (4) a version bump of the shared lib.
- Do not change a technology, a service boundary or a DB ownership rule without an ADR.

## 16. Deployment instructions (summary; full detail in DEPLOYMENT.md)

> **Current (ADR-21):** servers run the docker compose stack with released GHCR images; see DEPLOYMENT.md for setup, release, rollback, backups and monitoring. The Minikube/AKS commands below apply only once M9 is built.

```bash
# Local
cp .env.example .env            # fill in local values; generate JWT keys: python scripts/gen_keys.py
docker compose up -d --build    # gateway http://localhost:8080
docker compose run --rm migrate # apply all migrations
python scripts/seed_demo.py     # demo data through the public APIs
python scripts/validate.py      # full harness

# Minikube
kubectl apply -k k8s/overlays/minikube

# AKS (CI does this on main → staging; prod needs manual approval)
kubectl apply -k k8s/overlays/prod
kubectl rollout status deploy/<svc> -n insureflow
kubectl rollout undo deploy/<svc> -n insureflow   # rollback
```

Images are tagged with the git SHA. Migrations run as a pre-deploy Job. Secrets come from Key Vault (prod) or K8s Secrets created out-of-band (Minikube). They are never committed manifests.
