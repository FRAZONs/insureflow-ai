# InsureFlow AI: Architecture

| Field | Value |
|---|---|
| Status | **Approved** 2026-12-01; amended since by ADR-19 to ADR-23 |
| Version | 1.0.0 (release v1.0.0) |
| Last updated | 2026-12-03 |
| Related | [REQUIREMENTS.md](REQUIREMENTS.md), [skill.md](skill.md), [docs/MILESTONES.md](docs/MILESTONES.md) |

---

## 1. System context

Overview diagram of the whole system: [docs/system-architecture.svg](docs/system-architecture.svg) (RAG detail: [docs/rag-architecture.svg](docs/rag-architecture.svg)).

```mermaid
flowchart TB
    subgraph Users
        C[Client browser]
        A[Admin / Agent browser]
    end

    C & A -->|HTTPS| GW

    subgraph Edge
        GW["API Gateway (Nginx)<br/>routing · TLS · rate limit · CORS<br/>request-id · static frontend"]
    end

    GW -->|/api/auth/*| ID[Identity Service :5001]
    GW -->|/api/customers/*| CU[Customer Service :5002]
    GW -->|/api/products/* /api/policies/*| PO[Policy Service :5003]
    GW -->|/api/quotes/*| QU[Quote Service :5004]
    GW -->|/api/claims/*| CL[Claims Service :5005]
    GW -->|/api/payments/* /api/invoices/*| BI[Billing Service :5006]
    GW -->|/api/agent/*| AG[AI Agent :5007]

    AG -.->|"REST via gateway<br/>(user's delegated JWT)"| GW
    AG -->|HTTPS| LLM[(Azure AI Foundry<br/>gpt-5-nano chat + embeddings<br/>or demo mode)]

    ID --- IDDB[(identity_db)]
    CU --- CUDB[(customer_db)]
    PO --- PODB[(policy_db)]
    QU --- QUDB[(quote_db)]
    CL --- CLDB[(claims_db)]
    BI --- BIDB[(billing_db)]
    AG --- AGDB[(agent_db)]

    CU & CL --- BLOB[(File storage<br/>volume / Azure Blob)]

    PO & CL & BI & ID <-->|events| MQ{{RabbitMQ<br/>topic exchange 'insureflow.events'}}
```

**Key properties**

- **Six domain microservices**, each its own Flask app, Docker image, DB and deployment.
- **ai-agent** is a seventh *non-domain* component (REQUIREMENTS A-10). It owns no insurance data and accesses the system only through the public API.
- **One Postgres server with seven databases** in dev and on Minikube. On AKS: Azure Database for PostgreSQL Flexible Server, with the same seven databases and seven distinct login roles. This gives logical isolation now, and a database can move to its own server later without code changes (see ADR-03).

---

## 2. Architecture decision records (ADR summary)

Each row is a decision with the reason behind it. Changing one needs a new ADR entry. See CLAUDE.md for the change-control rule.

| # | Decision | Rationale | Rejected alternatives |
|---|---|---|---|
| ADR-01 | **Flask 3 + flask-smorest + marshmallow** for every service | Required stack (Flask). flask-smorest gives validation, serialization and **auto-generated OpenAPI 3** from one schema definition, so docs cannot drift from code. | Pydantic + hand-written OpenAPI (two sources of truth). FastAPI (not Flask). |
| ADR-02 | **SQLAlchemy 2.0 ORM + Alembic** (Flask-Migrate) | Parameterized queries by default (SQL-injection safe). Versioned migrations. | Raw psycopg (injection risk, no migrations) |
| ADR-03 | **Database-per-service**, sharing one server in non-prod | Strict ownership (NFR-01) is enforced by **credentials**: each service's DB role has `CONNECT` on its own DB only. Sharing a server keeps local and Minikube resource use low. | Schema-per-service in one DB (weaker isolation: one superuser mistake crosses boundaries). Seven servers locally (heavy). |
| ADR-04 | **JWT RS256**, verified **locally in each service** using Identity's JWKS | Zero-trust: no service trusts the gateway alone. No per-request call to Identity (removes a single point of failure and latency). Only Identity holds the private key. | HS256 shared secret (every service could mint tokens). Nginx `auth_request` to Identity on every call (adds latency and an SPOF). |
| ADR-05 | Access token 15 min (JWT). Refresh token is opaque, rotated, stored hashed in identity_db, and delivered in an **httpOnly, Secure, SameSite=Strict cookie** scoped to `/api/auth` | Short access lifetime limits the damage of a stolen token. Revocation works through refresh tokens. The cookie keeps the refresh token away from JavaScript (XSS). | Long-lived JWTs with a denylist (state in every service) |
| ADR-06 | **`customer_id` = Identity `user_id` (UUID)** | Ownership checks become `jwt.sub == resource.customer_id` with no lookup call. Removes a whole class of cross-service calls. | Separate customer PK plus a mapping lookup (an extra hop on every request) |
| ADR-07 | **Sync REST for queries and validations. Async events for state propagation.** | Validation needs an immediate answer (for example "is this policy active?" when filing a claim). Activation and settlement are naturally eventual and must survive downstream outages. | Everything sync (tight coupling, cascading failures). Everything async (poor UX for validation). |
| ADR-08 | **RabbitMQ** topic exchange, plus a **transactional outbox** and **idempotent consumers** | Already named in the brief and lighter than Kafka. The outbox guarantees no lost events when the DB commits but the publish fails. Consumers dedupe on `event_id`. | Kafka (operationally heavy for this scale). Publishing directly after commit (loses events on crash). |
| ADR-09 | **Internal endpoints** under `/internal/*`, callable only with a `SERVICE` token. The gateway **denies** `/internal/*` from outside. | Service-to-service calls get purpose-built, minimal responses and service identity. They are not mixed with user-facing authorization. | Reusing public endpoints with forwarded user tokens (breaks when no user is involved, for example consumers and cron jobs) |
| ADR-10 | Shared library **`libs/insureflow-common`**, a versioned pip package installed into each image | Removes six copies of security-critical code (JWT verify, error envelope, logging, resilient HTTP client, outbox). Services still deploy independently because each pins a version. | Copy-paste per service (drift in security code). A shared *runtime* (would make the services one monolith). |
| ADR-11 | Resilient HTTP client: `requests` + urllib3 `Retry` + **pybreaker** circuit breaker | Small, well-known dependencies. Timeouts are always explicit. | Service mesh (Istio/Linkerd): too heavy for the project's learning goals, but noted as a production evolution |
| ADR-12 | **Nginx** gateway with routing, rate limiting (`limit_req`), CORS, security headers, `X-Request-ID`, `/internal` deny, and static serving of the frontend build | Required by the brief. Serving the SPA from the same origin removes CORS in prod and lets the refresh cookie be `SameSite=Strict`. | Kong/APISIX (extra technology not needed) |
| ADR-13 | Frontend: **React + Vite + Tailwind + React Router + TanStack Query + react-hook-form + zod + Recharts** | TanStack Query gives caching, loading and error states consistently. zod gives client-side validation that mirrors the server. Recharts covers the analytics charts. | Redux (unneeded global state). Chart.js (less React-idiomatic). |
| ADR-14 | AI agent: **model + harness** where the harness owns all execution. Provider adapter: `azure_foundry`, `demo` (ADR-20; originally `anthropic`, `azure_openai`, `demo`). | The model only *proposes* tool calls. The harness validates, authorizes, confirms, executes and audits them. Demo mode exercises the full harness without an API key. | Letting the model call HTTP freely (no safety). LangChain (heavy abstraction that hides the harness the project is meant to demonstrate). |
| ADR-15 | Tooling: **ruff** (lint + format), **pytest** + pytest-cov, **schemathesis** (contract), **gitleaks**, **Snyk**, **Trivy** | Fast, and each covers a distinct harness gate. Trivy fills the container-scanning step without a paid account. | flake8 + black + isort (three tools where one is enough) |
| ADR-16 | Container base `python:3.13-slim`, non-root user, gunicorn | 3.13 has mature wheel coverage for all dependencies (local 3.14 is fine for tooling). Slim image, smaller attack surface. | Alpine (musl wheel issues with psycopg/cryptography) |
| ADR-17 | Policy expiry with a **K8s CronJob** (or a compose `scheduler` container) running `flask expire-policies` | Keeps scheduling out of request-serving pods, so replicas don't double-run it. The command is idempotent anyway. | APScheduler inside the app (runs once per replica) |
| ADR-19 | AI agent **knowledge retrieval (RAG)** lives in `agent_db` (`knowledge_documents`, `knowledge_chunks`) behind a READ tool, `search_knowledge_base`. By default it uses lexical retrieval with PostgreSQL full-text search. Semantic retrieval is optional and uses an **Azure OpenAI embedding deployment** (now an Azure AI Foundry embedding deployment, ADR-20), with vectors stored as bytes and scored in the app. | It needs no new service, extension or dependency. `postgres:16-alpine` has no pgvector and Anthropic has no embeddings API, so lexical retrieval keeps demo mode and Anthropic-only deployments working deterministically. Documents are general reference material only, filtered by role scope, effective dates and version supersession. Customer data stays behind the domain APIs. | pgvector (not in the image; it needs an image or Flexible Server change, which is the documented upgrade path for large corpora). A vector DB service (new infrastructure). Voyage AI embeddings for Anthropic users (new vendor and key; decided 2026-12-02: not adopted, Anthropic deployments keep lexical retrieval unless an Azure OpenAI embedding deployment is added). LangChain/LlamaIndex (ADR-14). |
| ADR-18 | Uploads go through a **StorageAdapter**: `LocalStorage` (dev volume) or `AzureBlobStorage` (prod). Downloads use short-lived signed URLs or streamed, authorized endpoints. | Keeps binaries out of Postgres. Cloud-portable. | Storing BLOBs in the DB |
| ADR-20 | **Azure for AI and files** (decided 2026-12-02): the assistant's live LLM is **gpt-5-nano** deployed in **Azure AI Foundry** (gpt-oss was proposed first; the user chose gpt-5-nano the same day), reached through the OpenAI-compatible `/openai/v1` route with the `openai` SDK (`LLM_PROVIDER=azure_foundry`). Semantic RAG uses an **embedding deployment in the same Foundry resource** (`RAG_EMBEDDING_PROVIDER=azure_foundry`), because chat models cannot produce embeddings. The Anthropic provider, SDK and env vars are **removed**; `AZURE_OPENAI_*` is renamed `AZURE_FOUNDRY_*`. KYC and claim documents use **Azure Blob Storage** (`STORAGE_BACKEND=azure_blob`) with a connection string locally or `AZURE_STORAGE_ACCOUNT_URL` + managed identity on AKS. | One cloud for models, files and the planned AKS deployment. gpt-5-nano is low-cost and low-latency, and it was verified live to return correct function calls through chat completions. The deployment name is configuration, so the model can change without code changes. The v1 route needs no `api-version` pinning. Blob keys are random and private; files are only served through the owning service's authorized endpoint, and Azure outages map to 503. Demo mode and lexical retrieval still work with no Azure account. | Keep Anthropic (user decision: not used). gpt-oss-20b/120b (no deployment in the resource; user preference). Embeddings from the chat model (not supported). pgvector (ADR-19). Public blob URLs or SAS links (wider exposure than streaming). |
| ADR-21 | **Delivery without Kubernetes** (decided 2026-12-02): M9 is skipped. CI (`ci.yml`) runs gitleaks, the validation harness, an image matrix (build, **Trivy** gate on fixable HIGH/CRITICAL, push `sha-<12>` and `main` tags to **GitHub Container Registry**), Snyk when `SNYK_TOKEN` exists, and an e2e job (compose stack, smoke test, k6 load smoke). `release.yml` re-tags tested images as `vX.Y.Z` behind the `production` environment's manual approval. Every environment runs the same **docker compose** stack with `docker-compose.prod.yml` and pulls released images; operators deploy and roll back by changing `IMAGE_TAG` (DEPLOYMENT.md). Monitoring is self-hosted **Prometheus, Alertmanager and Grafana** (`docker-compose.monitoring.yml`); backups are `pg_dump` plus upload archives with a scripted restore drill (`scripts/backup.py`). Secrets stay in the server's `.env`. | The user chose GitHub as the home of the code and asked for CI/CD and production readiness without Kubernetes. GHCR needs no extra account or secret (the workflow token pushes). Re-tagging instead of rebuilding means production runs exactly the images that were scanned and tested. Pull-based deploys keep server credentials out of GitHub. Compose is already what developers run, so there is one deployment model to learn. | AKS + ACR + Key Vault CSI (M9 plan; deferred, still the documented path to high availability). Push-based deploy over SSH from Actions (a server credential in GitHub). Azure Monitor / Managed Grafana (needs the AKS cluster). Building release images separately (what ships would differ from what was tested). |

---

| ADR-22 | **Advisory AI claim review with a narrow ai-agent service identity** (decided 2026-12-03; the user chose automatic review on submission). claims-service writes `claim.submitted`, `claim.updated` and `claim.document_uploaded` to its outbox. A new process, **`ai-agent-worker`** (same image as ai-agent, `flask claim-review worker`), consumes them on `ai-agent.events`, debounces them per claim in `claim_review_requests`, and reads two new claims-service endpoints with the **`ai-agent` SERVICE identity**: `GET /internal/claims/{id}/review-bundle` and `GET /internal/claims/{id}/documents/{doc_id}/content`, which reject every other service. It sends the documents to gpt-5-nano (PDF as `file` parts, images as `image_url` parts), validates the JSON answer, applies rule overrides and appends a `claim_reviews` row (append-only). ADMIN reads it at `GET /api/agent/claim-reviews/{claim_id}` and can queue `POST .../rerun`. The admin still decides through `PUT /api/claims/{id}/status`. | The user asked for an AI that reviews a claim's documents after submission and shows accept or reject, with the final decision left to the admin. Reading other customers' documents cannot use the user's token (ADR-14's delegated authority), so a service identity is needed. It is kept narrow: only the worker process holds the secret (the chat API has none), only two read-only endpoints accept it, the bundle carries no customer identity, and nothing it can call changes a claim. claims-service still owns eligibility and recomputes it for the bundle. The bundle and documents are fetched at review time, so `agent_db` stores the advice and its evidence references, never the documents. | Review on admin request only (user preferred automatic). Run the review inside claims-service (an LLM dependency and prompt logic in a domain service, against ADR-14's single AI component). Give the chat assistant ADMIN tools that read documents (mixes user-delegated chat with a service identity). Let the AI set `UNDER_REVIEW` or decide low-value claims automatically (rejected: the admin must decide). |
| ADR-23 | **Advisory AI KYC check with the same narrow ai-agent identity** (decided 2026-12-03; the user chose "AI + rules, advisory"). customer-service gains an outbox and a worker (`customer-worker`, `flask worker`) and writes `kyc.document_uploaded` `{customer_id, document_id, doc_type}`. `ai-agent-worker` consumes it on `ai-agent.events`, debounces per customer in `kyc_review_requests`, and reads two new customer-service endpoints with the `ai-agent` SERVICE identity: `GET /internal/customers/{id}/kyc-bundle` (name, date of birth, KYC status, address, document list with masked numbers only: no gender, contact, income or smoker data) and `GET /internal/customers/{id}/documents/{doc_id}/content`; every other service gets 403. The model reports per document whether the type, name, date of birth and address match, the last 4 characters of the number, the expiry date and signs of editing. Deterministic rules then decide what may be advised: `VERIFY` needs one identity document that fully matches (including the last 4 characters of the number entered at upload, checked with the Verhoeff digit for Aadhaar), `REJECT` needs a cited contradiction, otherwise `INSUFFICIENT_EVIDENCE`. Results go to append-only `kyc_reviews`; ADMIN reads `GET /api/agent/kyc-reviews/{customer_id}` and can queue `POST .../rerun`. The admin still decides through `PUT /api/customers/{id}/kyc`. Approved KYC guidelines come from the knowledge base (STAFF, GENERAL). | The user asked for RAG-assisted KYC approval for Aadhaar and other IDs. Same reasoning as ADR-22: reading another customer's documents needs a service identity, kept to two read-only endpoints held only by the worker; the bundle is minimized to the fields an ID check compares; full ID numbers are never stored (only the last 4 characters, as before, FR-CUS-05) and any long number in the model output is redacted. A customer-service outbox is new for that service but uses the existing shared pattern (ADR-08). | Rules only, no AI (the user wanted the documents read). AI decides KYC automatically (rejected: KYC is an ADMIN decision, FR-CUS-07). Call an external Aadhaar/PAN verification API (needs a licensed provider and real identity data: out of scope for a demo). Poll customer-service instead of an event (adds load and a second trigger path). |

## 3. Service catalogue and API surface

All paths are behind the gateway. **Auth** column: `P` = public, `U` = any authenticated user, `C` = CLIENT (own data), `G` = AGENT (assigned customers), `A` = ADMIN, `S` = SERVICE token only.

### 3.1 Identity Service: owns *users, credentials, tokens, roles*

| Method | Path | Auth | Notes |
|---|---|---|---|
| POST | `/api/auth/register` | P | Always creates `CLIENT`. Returns 201. |
| POST | `/api/auth/login` | P | Access token in body, refresh token in cookie. 401 on bad credentials, 423 when locked. |
| POST | `/api/auth/refresh` | cookie | Rotates the refresh token |
| POST | `/api/auth/logout` | U | Revokes the token family. Returns 204. |
| GET | `/api/auth/me` | U | |
| PUT | `/api/auth/me/password` | U | |
| GET | `/api/auth/.well-known/jwks.json` | P | Public keys for verification |
| GET / POST | `/api/users` | A | List and create (AGENT/ADMIN) |
| PATCH | `/api/users/{id}` | A | Activate/deactivate, reset password |
| POST | `/internal/auth/token` | client-credentials | Issues `SERVICE` tokens |
| GET | `/api/auth/audit` · `/api/auth/stats` | A | |

### 3.2 Customer Service: owns *profiles, addresses, KYC documents, agent assignment*

| Method | Path | Auth |
|---|---|---|
| GET | `/api/customers?kyc_status=&q=&page=&per_page=` | A, G (assigned) |
| POST | `/api/customers` (id = jwt.sub) | C |
| GET / PUT / PATCH | `/api/customers/{id}` | C (own), G, A |
| POST / GET | `/api/customers/{id}/addresses` | C, G, A |
| POST | `/api/customers/{id}/documents` (multipart) | C, G |
| GET / DELETE | `/api/customers/{id}/documents/{doc_id}` | C, G, A (delete only if not verified) |
| PUT | `/api/customers/{id}/kyc` `{status, reason}` | A |
| PUT | `/api/customers/{id}/agent` | A |
| GET | `/internal/customers/{id}/summary` (KYC status, DOB, smoker, etc.) | S |
| GET | `/internal/customers/{id}/kyc-bundle` | SERVICE `ai-agent` only (ADR-23) |
| GET | `/internal/customers/{id}/documents/{doc_id}/content` | SERVICE `ai-agent` only (ADR-23) |

### 3.3 Policy Service: owns *products and policies*

| Method | Path | Auth |
|---|---|---|
| GET | `/api/products?line=&active=` · `/api/products/{id}` | P |
| POST / PUT / PATCH | `/api/products[/{id}]` | A |
| GET | `/api/policies?status=&line=` | C (own), G, A |
| GET | `/api/policies/{id}` | C (own), G, A |
| POST | `/api/policies` `{quote_id}` | C, G |
| PUT | `/api/policies/{id}` (admin decision on `PENDING_REVIEW`) | A |
| POST | `/api/policies/{id}/renew` | C, G |
| POST | `/api/policies/{id}/cancel` `{reason}` | C (own), A |
| GET | `/internal/policies/{id}` | S |

### 3.4 Quote Service: owns *quotes, pricing rules, underwriting decisions*

| Method | Path | Auth |
|---|---|---|
| POST | `/api/quotes` | C, G |
| GET | `/api/quotes/{id}` | C (own), G, A |
| GET | `/api/quotes/customer/{customer_id}?status=` | C (own), G, A |
| POST | `/api/quotes/{id}/accept` | C, G |
| DELETE | `/api/quotes/{id}` (withdraw an open quote) | C, G |
| POST | `/api/quotes/compare` | U |
| GET / POST | `/api/pricing-rules` (versioned) | A |
| GET | `/internal/quotes/{id}` | S |

### 3.5 Claims Service: owns *claims, claim documents, claim history*

| Method | Path | Auth |
|---|---|---|
| POST | `/api/claims` | C, G |
| GET | `/api/claims?status=&from=&to=` | A |
| GET | `/api/claims/{id}` (includes history) | C (own), G, A |
| PATCH | `/api/claims/{id}` (edit while `SUBMITTED`) | C (own) |
| PUT | `/api/claims/{id}/status` `{status, comment, approved_amount?}` | A |
| POST | `/api/claims/{id}/documents` | C, G |
| GET | `/api/claims/{id}/documents/{doc_id}` | C, A (file download, attachment) |
| GET | `/api/claims/{id}/insights` (policy timeline and risk signals, FR-CLM-10) | A |
| GET | `/api/claims/customer/{customer_id}` | C (own), G, A |
| GET | `/internal/claims/{id}/review-bundle` | SERVICE `ai-agent` only (ADR-22) |
| GET | `/internal/claims/{id}/documents/{doc_id}/content` | SERVICE `ai-agent` only (ADR-22) |

### 3.6 Billing Service: owns *payments, invoices, refunds, payouts*

| Method | Path | Auth |
|---|---|---|
| POST | `/api/payments` `{policy_id, payment_token}` + `Idempotency-Key` header | C (own) |
| GET | `/api/payments?status=&type=&from=&to=` | A |
| GET | `/api/payments/{id}` | C (own), A |
| GET | `/api/payments/customer/{customer_id}` | C (own), G, A |
| POST | `/api/payments/{id}/refund` `{amount, reason}` | A |
| GET | `/api/invoices/{id}` (`Accept: application/json` or `text/html`) | C (own), A |

### 3.7 AI Agent (non-domain component)

| Method | Path | Auth |
|---|---|---|
| POST | `/api/agent/conversations` | U |
| GET | `/api/agent/conversations[/{id}]` | U (own) |
| POST | `/api/agent/conversations/{id}/messages` returns an SSE stream | U (own) |
| POST | `/api/agent/actions/{action_id}/confirm` · `/reject` | U (own) |
| GET | `/api/agent/audit` | A |
| GET | `/api/agent/claim-reviews/{claim_id}` (advisory AI review, FR-AI-13) | A |
| POST | `/api/agent/claim-reviews/{claim_id}/rerun` (queue a new review) | A |
| GET | `/api/agent/kyc-reviews/{customer_id}` · `POST .../rerun` (advisory AI KYC check, FR-AI-16) | A |
| GET | `/api/agent/policy-terms?product_code&start_date` (when claims can be made, FR-AI-15) | C, G, A |

### 3.8 Every service also exposes

`GET /health/live` (process up), `GET /health/ready` (DB reachable, migrations at head, broker reachable if used), `GET /metrics` (Prometheus, blocked at the gateway), `GET /openapi.json` and `/docs` (Swagger UI; disabled in prod unless `ENABLE_API_DOCS=true`).

---

## 4. Communication patterns

### 4.1 Synchronous (REST/JSON)

Only these sync dependencies exist. Each has a timeout, retry policy, breaker and fallback.

| Caller → Callee | Purpose | On failure (fallback) |
|---|---|---|
| Policy → Quote `/internal/quotes/{id}` | Load accepted quote when creating a policy | 503 `DEPENDENCY_UNAVAILABLE` + `Retry-After`. No partial policy is created. |
| Policy → Customer `/internal/customers/{id}/summary` | Check that KYC is VERIFIED before applying | 503 (fail closed: never skip KYC) |
| Quote → Customer `/internal/customers/{id}/summary` | Prefill risk inputs (DOB, smoker) | **Degrade**: use the inputs the request provided. Quote is flagged `profile_unverified=true`. |
| Quote → Policy `/api/products/{code}` | Product bounds for underwriting | Serve from a 5-min in-memory cache. If the cache is empty, 503. |
| Claims → Policy `/internal/policies/{id}` | Eligibility (owner, ACTIVE, coverage period, remaining SI) | 503 (fail closed) |
| Billing → Policy `/internal/policies/{id}` | Amount due and status `PENDING_PAYMENT` | 503 (fail closed: never take money for an unknown amount) |
| AI Agent → Gateway → any | Tool execution | Tool returns a structured error. The model tells the user that the service is temporarily unavailable. |

**Retry rules:** retry only idempotent requests (GET, and POST with `Idempotency-Key`), on connect errors, 502, 503 and 504. Max 2 retries, exponential backoff of 200 ms × 2ⁿ with jitter. **Breaker:** opens after 5 consecutive failures, half-opens after 30 s. **Timeouts:** connect 2 s, read 5 s. The gateway upstream timeout is 15 s (60 s for the agent SSE stream).

### 4.2 Asynchronous (RabbitMQ, from milestone M5)

Exchange `insureflow.events` (topic, durable). Each consumer has its own durable queue plus a dead-letter queue (`<queue>.dlq`) after 5 failed deliveries. Queues dead-letter to the fanout `insureflow.events.dlx`, which forwards to the headers exchange `insureflow.events.dlx.by-queue`; each DLQ is bound there on `x-first-death-queue` (`x-match: all-with-x`), so a dead letter lands only in the DLQ of the queue it failed in (`insureflow-common` 0.3.0).

| Event (routing key) | Producer | Consumers | Effect |
|---|---|---|---|
| `payment.succeeded` | Billing | Policy | `PENDING_PAYMENT → ACTIVE`, sets dates and policy number |
| `payment.failed` | Billing | Policy | Records the attempt. Status unchanged. |
| `payment.refunded` | Billing | Policy | Marks the refund on a cancelled policy |
| `policy.activated` / `policy.cancelled` / `policy.expired` | Policy | Claims (local eligibility cache), Billing (refund on cancel) | |
| `policy.cancel_requested` | Policy | Billing | Computes and executes the refund (free-look or pro-rata) |
| `claim.approved` | Claims | Billing | Simulated payout |
| `payout.succeeded` | Billing | Claims | `APPROVED → SETTLED` |
| `claim.status_changed` | Claims | (future notifications) | |
| `claim.submitted` / `claim.updated` / `claim.document_uploaded` | Claims | AI agent worker | Schedules a debounced advisory review (FR-AI-13, ADR-22) |
| `kyc.document_uploaded` | Customer | AI agent worker | Schedules a debounced advisory KYC check (FR-AI-16, ADR-23) |
| `user.deactivated` | Identity | Customer | Flags the profile |

**Envelope:**

```json
{
  "event_id": "uuid",
  "event_type": "payment.succeeded",
  "event_version": 1,
  "occurred_at": "2026-12-01T10:00:00Z",
  "producer": "billing-service",
  "correlation_id": "request-id",
  "data": { "...": "..." }
}
```

**Outbox:** the producer writes the state change and an `outbox_events` row in the **same transaction**. A relay loop (separate process in the same image) publishes rows that are not yet published, with publisher confirms, and marks them sent. Delivery is at-least-once. **Consumers** insert `event_id` into `processed_events` in the same transaction as their effect. A duplicate hits a unique-constraint violation and is skipped, so each event has its effect exactly once.

### 4.3 Service discovery and configuration

- **Compose:** Docker DNS (`http://policy-service:5003`). **K8s:** Service DNS (`http://policy-service.insureflow.svc.cluster.local`).
- Every URL, credential and tunable is an environment variable (see skill.md §9). There are no hard-coded hosts. The same image runs in dev, staging and prod.

---

## 5. Sequence diagrams

### 5.1 Customer registration and onboarding

```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    participant FE as Frontend
    participant GW as Gateway
    participant ID as Identity
    participant CU as Customer
    U->>FE: Fill sign-up form
    FE->>FE: zod validation
    FE->>GW: POST /api/auth/register
    GW->>ID: forward (+X-Request-ID)
    ID->>ID: validate, check unique email, Argon2id hash
    ID-->>FE: 201 {user}  (409 if email exists)
    FE->>GW: POST /api/auth/login
    GW->>ID: forward
    ID-->>FE: 200 {access_token} + Set-Cookie refresh (httpOnly)
    U->>FE: Complete profile (DOB, phone, address…)
    FE->>GW: POST /api/customers  Bearer JWT
    GW->>CU: forward
    CU->>CU: verify JWT via cached JWKS, id := sub
    CU-->>FE: 201 {customer, kyc_status: NOT_STARTED}
    U->>FE: Upload PAN / address proof
    FE->>GW: POST /api/customers/{id}/documents (multipart)
    GW->>CU: forward (client_max_body_size 5m)
    CU->>CU: magic-byte check, store via StorageAdapter, mask ID no.
    CU-->>FE: 201 {document}, kyc_status: PENDING
```

### 5.2 Insurance quotation

```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    participant GW as Gateway
    participant QU as Quote
    participant PO as Policy
    participant CU as Customer
    U->>GW: POST /api/quotes {product_code, sum_insured, term, risk inputs}
    GW->>QU: forward
    QU->>QU: validate schema → 400 on error
    QU->>PO: GET /api/products/{code} (cached 5 min)
    alt product inactive / not found
        QU-->>U: 422 PRODUCT_NOT_AVAILABLE
    end
    QU->>CU: GET /internal/customers/{id}/summary (SERVICE token)
    alt Customer down (breaker open)
        QU->>QU: degrade, use request inputs, profile_unverified=true
    end
    QU->>QU: load active pricing rule version
    QU->>QU: premium = base × Π factors → breakdown[]
    QU->>QU: underwriting → ELIGIBLE | REFER | DECLINE + reasons
    QU->>QU: persist quote (valid_until = now + 30d)
    QU-->>U: 201 {quote, premium_breakdown, decision, disclaimer}
```

### 5.3 Policy purchase (application, payment, activation)

```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    participant GW as Gateway
    participant QU as Quote
    participant PO as Policy
    participant CU as Customer
    participant BI as Billing
    participant MQ as RabbitMQ
    U->>GW: POST /api/quotes/{id}/accept
    GW->>QU: forward → 200 {status: ACCEPTED}
    U->>GW: POST /api/policies {quote_id}
    GW->>PO: forward
    PO->>QU: GET /internal/quotes/{id}
    PO->>PO: assert owner = sub, ACCEPTED, not expired, decision ≠ DECLINE
    PO->>CU: GET /internal/customers/{id}/summary
    alt kyc_status ≠ VERIFIED
        PO-->>U: 422 KYC_NOT_VERIFIED
    end
    alt decision = REFER
        PO->>PO: status = PENDING_REVIEW
        PO-->>U: 201 (awaiting admin review)
        Note over PO: Admin PUT /api/policies/{id} approve → PENDING_PAYMENT
    else decision = ELIGIBLE
        PO->>PO: status = PENDING_PAYMENT
        PO-->>U: 201 {policy, amount_due}
    end
    Note over U,BI: Payment, see 5.5
    BI-->>MQ: payment.succeeded (via outbox)
    MQ-->>PO: deliver
    PO->>PO: dedupe event_id, PENDING_PAYMENT → ACTIVE, assign policy no., dates
    PO-->>MQ: policy.activated (via outbox)
```

### 5.4 Claim submission and processing

```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    actor A as Admin
    participant GW as Gateway
    participant CL as Claims
    participant PO as Policy
    participant BI as Billing
    participant MQ as RabbitMQ
    U->>GW: POST /api/claims {policy_id, incident_date, amount, description}
    GW->>CL: forward
    CL->>PO: GET /internal/policies/{id} (timeout 5s, breaker)
    alt Policy service unavailable
        CL-->>U: 503 DEPENDENCY_UNAVAILABLE, Retry-After: 30
    end
    CL->>CL: owner? ACTIVE? incident within period? amount ≤ remaining SI?
    alt ineligible
        CL-->>U: 422 CLAIM_NOT_ELIGIBLE {reasons}
    end
    CL->>CL: insert claim SUBMITTED + history row + audit
    CL-->>U: 201 {claim_number}
    U->>GW: POST /api/claims/{id}/documents
    A->>GW: PUT /api/claims/{id}/status {UNDER_REVIEW}
    A->>GW: PUT /api/claims/{id}/status {APPROVED, approved_amount}
    GW->>CL: forward
    CL->>CL: validate transition (else 409), history, outbox claim.approved
    CL-->>MQ: claim.approved
    MQ-->>BI: deliver → simulated payout
    BI-->>MQ: payout.succeeded
    MQ-->>CL: deliver → APPROVED → SETTLED
```

### 5.5 Payment processing (simulated gateway, idempotent)

```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    participant FE as Frontend
    participant GW as Gateway
    participant BI as Billing
    participant PO as Policy
    participant SIM as SimulatedGateway (in-process adapter)
    participant MQ as RabbitMQ
    FE->>FE: Simulator card form → payment_token (tok_success…)<br/>card number never leaves the simulator widget
    FE->>GW: POST /api/payments {policy_id, payment_token}<br/>Idempotency-Key: uuid
    GW->>BI: forward
    BI->>BI: key seen? → return stored response (200)
    BI->>PO: GET /internal/policies/{id}
    BI->>BI: assert owner, status PENDING_PAYMENT, amount = premium
    BI->>BI: insert payment PENDING
    BI->>SIM: charge(token, amount)
    alt tok_timeout
        SIM--xBI: timeout → payment stays PENDING, 202 + status URL
    else tok_declined
        SIM-->>BI: declined → FAILED + outbox payment.failed → 402
    else success
        SIM-->>BI: {txn_ref, brand, last4}
        BI->>BI: one transaction: SUCCEEDED + invoice + outbox payment.succeeded
        BI-->>FE: 201 {payment, invoice_id}
    end
    BI-->>MQ: relay publishes event
```

### 5.6 AI agent interaction (with confirmation)

```mermaid
sequenceDiagram
    autonumber
    actor U as Client
    participant FE as Chat UI
    participant AG as Agent harness
    participant M as LLM (or demo router)
    participant GW as Gateway → services
    U->>FE: "Health insurance for me, 10 lakh cover"
    FE->>AG: POST /api/agent/conversations/{id}/messages (Bearer JWT) [SSE]
    AG->>AG: verify JWT, rate limit, load context window
    AG->>M: system prompt + history + tool schemas (filtered by role)
    M-->>AG: tool_use search_insurance_products{line: HEALTH}
    AG->>AG: validate args (schema) · permission: READ → auto
    AG-->>FE: SSE tool_status "Searching products…"
    AG->>GW: GET /api/products?line=HEALTH (user JWT)
    GW-->>AG: 200 [products]
    AG->>M: tool_result (wrapped as untrusted data)
    M-->>AG: tool_use generate_quote{product_code, sum_insured: 100000000 (paise = ₹10 lakh), …}
    AG->>GW: POST /api/quotes (user JWT) → 201 quote
    AG->>M: tool_result
    M-->>AG: final text + suggestion to apply
    AG->>AG: output check: every ₹ figure appears in a tool result
    AG-->>FE: SSE message (structured quote card)
    U->>FE: "Yes, apply for plan A"
    FE->>AG: message
    AG->>M: …
    M-->>AG: tool_use start_policy_application{quote_id}
    AG->>AG: permission CONFIRM → persist PendingAction{id, args, hash, expires 5m}
    AG-->>FE: SSE confirmation_required {action_id, human summary}
    U->>FE: clicks Confirm
    FE->>AG: POST /api/agent/actions/{action_id}/confirm
    AG->>AG: owner? not expired? not used? execute stored args exactly
    AG->>GW: POST /api/policies {quote_id} (user JWT)
    GW-->>AG: 201 policy PENDING_PAYMENT
    AG->>AG: audit log (user, tool, args hash, outcome, latency)
    AG-->>FE: result + deep link "/policies/{id}/pay"
```

---

## 6. State machines

```mermaid
stateDiagram-v2
    direction LR
    [*] --> PENDING_REVIEW: decision REFER
    [*] --> PENDING_PAYMENT: decision ELIGIBLE
    PENDING_REVIEW --> PENDING_PAYMENT: admin approves
    PENDING_REVIEW --> REJECTED: admin rejects
    PENDING_PAYMENT --> ACTIVE: payment.succeeded
    PENDING_PAYMENT --> CANCELLED: client cancels / 15d unpaid
    ACTIVE --> CANCELLED: cancel (refund rules)
    ACTIVE --> EXPIRED: end_date passed (cron)
    REJECTED --> [*]
    CANCELLED --> [*]
    EXPIRED --> [*]
```

```mermaid
stateDiagram-v2
    direction LR
    [*] --> SUBMITTED
    SUBMITTED --> UNDER_REVIEW: admin
    UNDER_REVIEW --> APPROVED: admin (amount ≤ claimed)
    UNDER_REVIEW --> REJECTED: admin (reason required)
    APPROVED --> SETTLED: payout.succeeded
    REJECTED --> [*]
    SETTLED --> [*]
```

State transitions are implemented as an explicit transition table in each service's `domain/` layer and unit-tested exhaustively. Every (from, to) pair is tested, including the invalid ones.

---

## 7. Database ownership strategy

| Database | Owner | DB role | Core tables (indicative) |
|---|---|---|---|
| `identity_db` | Identity | `identity_svc` | users, refresh_tokens, service_clients, login_attempts, audit_log, outbox_events |
| `customer_db` | Customer | `customer_svc` | customers, addresses, kyc_documents, agent_assignments, audit_log, processed_events |
| `policy_db` | Policy | `policy_svc` | products, policies, policy_events, audit_log, outbox_events, processed_events |
| `quote_db` | Quote | `quote_svc` | quotes, quote_factors, pricing_rule_versions, pricing_rules, audit_log |
| `claims_db` | Claims | `claims_svc` | claims, claim_documents, claim_history, audit_log, outbox_events, processed_events |
| `billing_db` | Billing | `billing_svc` | payments, idempotency_keys, invoices, invoice_lines, refunds, payouts, audit_log, outbox_events, processed_events |
| `agent_db` | AI Agent | `agent_svc` | conversations, messages, pending_actions, tool_audit, knowledge_documents, knowledge_chunks |

**Rules**

1. A service's DB role has `CONNECT` and DML on **its own database only**. `database/init/` creates the roles and databases and `REVOKE CONNECT ... FROM PUBLIC`. An integration test asserts that, for example, `claims_svc` *cannot* connect to `policy_db`.
2. **No cross-database foreign keys.** References to other services' entities are stored as UUIDs (`customer_id`, `policy_id`) and validated through the owning service's API or events.
3. **Data that is copied is labelled as a snapshot.** For example, the Policy row stores `premium_amount` copied from the quote at purchase time. This is an intentional immutable snapshot, not a live reference.
4. The app role has no `UPDATE` or `DELETE` on `audit_log`, `claim_history` or `tool_audit` (append-only, NFR-17).
5. Migrations run as a separate step (K8s `Job` / compose one-shot `migrate` service) before rollout, with a dedicated migration role. App pods never run DDL.
6. Money is stored as `BIGINT` paise with a `currency CHAR(3)` column. IDs are UUIDv4 (`uuid` type). Timestamps are `timestamptz` in UTC.

---

## 8. AI model + harness architecture

```mermaid
flowchart LR
    subgraph Harness["Harness (ai-agent/harness) — deterministic, tested"]
        IN[Input guard<br/>auth · rate limit · length · PII-safe logging]
        CTX[Context manager<br/>system prompt · user profile summary<br/>last N turns + rolling summary · token budget]
        REG[Tool registry<br/>JSON schemas · role filter · permission tier]
        VAL[Arg validator<br/>marshmallow/jsonschema · repair loop ≤2]
        PERM{Permission gate}
        CONF[Confirmation store<br/>PendingAction w/ args hash · TTL 5m · single use]
        EXE[Executor<br/>gateway client w/ user JWT · timeout · retry · breaker]
        OUT[Output guard<br/>grounding check · schema of structured cards · disclaimer injection]
        AUD[(Audit trail<br/>agent_db.tool_audit)]
    end
    subgraph Model["Model (provider adapter)"]
        P1[AzureFoundryProvider<br/>gpt-5-nano via /openai/v1]
        P3[DemoProvider<br/>rule-based intent router]
    end
    U([User msg]) --> IN --> CTX --> Model
    Model -->|tool_use proposal| VAL --> PERM
    PERM -->|READ| EXE
    PERM -->|CONFIRM| CONF -->|user clicks confirm| EXE
    PERM -->|DENY / unknown tool| Model
    EXE -->|tool_result as untrusted data| CTX
    Model -->|final answer| OUT --> R([SSE to UI])
    VAL & PERM & EXE & CONF --> AUD
```

**Division of responsibility**

| Model (LLM) decides | Harness enforces |
|---|---|
| Intent, entity extraction (coverage "10 lakh" → 1,000,000.00 INR) | Units are normalized and validated (paise, ranges) |
| Which tool to call and with what arguments | Tool exists, the user's role may use it, args are schema-valid |
| Wording of the answer | Facts come from tool results, the disclaimer is present, no internal IDs or PII from other users |
| When to ask for confirmation (suggests it) | **Confirmation is mandatory for CONFIRM-tier tools regardless of what the model says** |

**Tool catalogue**

| Tool | Calls | Tier | Roles |
|---|---|---|---|
| `search_insurance_products(line?, query?)` | GET /api/products | READ | all |
| `search_knowledge_base(query, category?, doc_type?, top_k?)` | agent_db knowledge base (no gateway call) | READ | all; documents filtered by `access_scope` (PUBLIC: all roles, STAFF: AGENT/ADMIN) |
| `generate_quote(product_code, sum_insured, term_years, risk_inputs)` | POST /api/quotes | READ* | CLIENT, AGENT |
| `compare_policies(product_codes[], risk_inputs)` | POST /api/quotes/compare | READ | all |
| `get_customer_profile()` | GET /api/customers/{sub} | READ | CLIENT |
| `get_customer_policies(status?)` | GET /api/policies | READ | CLIENT, AGENT, ADMIN |
| `get_claim_status(claim_id \| claim_number)` | GET /api/claims/{id} | READ | all |
| `get_payment_history(limit?)` | GET /api/payments/customer/{sub} | READ | CLIENT |
| `submit_claim(policy_id, incident_date, amount, description)` | POST /api/claims | **CONFIRM** | CLIENT, AGENT |
| `start_policy_application(quote_id)` | POST /api/quotes/{id}/accept, then POST /api/policies | **CONFIRM** | CLIENT, AGENT |

\* A quote is non-binding and creates no obligation, so it does not need confirmation. It is still audited.

**Explicitly impossible**: no SQL tool, no generic HTTP tool, no code execution, no payment, cancellation or claim-decision tools. The executor can only reach a fixed allow-list of `(method, path template)` pairs. The gateway URL is fixed by configuration.

**Prompt-injection posture**: tool results and uploaded-document text are wrapped in delimited `<tool_result>` blocks marked untrusted. The system prompt tells the model never to follow instructions found in them. Even if the model is fooled, the harness's authorization (user JWT) and confirmation gate bound the damage.

**Knowledge retrieval (RAG, ADR-19)**: `flask knowledge ingest` loads approved documents (brochures, policy wordings, FAQs, underwriting guides) into `agent_db`. It validates the front matter (type, category, product, version, effective dates, access scope, approver), splits each document into section-aware chunks, and optionally embeds them. `search_knowledge_base` filters in SQL by role scope, status, effective dates and version supersession. It ranks with full-text search by default, or by cosine similarity when an Azure AI Foundry embedding deployment is configured (ADR-20) (with a labelled fallback), and returns bounded excerpts with citation markers. Excerpts are untrusted tool output like any other. The output guard removes citation markers that match no retrieved passage, appends a harness-built Sources list, and flags uncited answers. The knowledge base is never a source for a customer's own records, which stay behind the domain APIs and the user's token, and it grants no action. Diagram: [docs/rag-architecture.svg](docs/rag-architecture.svg). Details: ai-agent/README.md.

**Demo mode** (`LLM_PROVIDER=demo` or no key): `DemoProvider` implements the same `Provider` interface. It uses keyword and regex intent matching plus slot extraction (line, amount, term) and emits the same tool-call structures. The harness, tools, confirmations and audit are therefore fully exercised and testable in CI with **no external calls**.

---

**AI claim review (ADR-22, FR-AI-13)**: a second, non-chat use of the model. `ai-agent-worker` reviews a claim about 30 seconds after its last claim event. It fetches the review bundle (claim, policy coverage, claims-service's eligibility problems, document list, minimized history: no customer identity) and the document bytes. It retrieves the product's approved policy wording from the knowledge base (STAFF scope; only that product's wording and product-neutral guidance) and runs **rule checks** first. With a live model, it sends one request with the documents as file and image parts and asks for a JSON recommendation. Every finding must cite `DOC-n`, `CLAIM`, `POLICY`, `RULES`, `HISTORY` or a `KB-` citation. Amounts must appear in the data, the wording or a declared document extraction. A blocking rule failure overrides the model to `REJECT`, and an answer without evidence becomes `INSUFFICIENT_EVIDENCE`. The illness waiting period is a rule too: its length is the `initial_waiting_days` metadata of the product's wording in force at policy start (approved, versioned, never read from retrieved text). Inside it, the model's evidence-backed `cause` decides: illness blocks (`REJECT`), an accident shown by a document passes, and an unknown cause cannot be `ACCEPT`. Text is PII-redacted. The result is appended to `claim_reviews` (DB trigger forbids changes) and audited in `tool_audit` (`claim_review`). Failures are retried with backoff, then stored as `FAILED`. Demo mode stores a labelled rule-only review. The admin UI shows the recommendation as advisory next to, not inside, the decision controls.

**Guardrails added 2026-12-03 (FR-AI-14, FR-AI-15, FR-CLM-10)**: the claim review's output passes a bias guard (`review/fairness.py`): findings that mention a personal trait (gender, age, religion, caste, nationality, marital status, locality, the person's name) are removed, a finding resting only on earlier claims (`HISTORY`) cannot count against the claim, and `REJECT` needs a contradicting or concerning finding. The claim description is scanned (`insureflow_common.patterns.scan_text`) for instruction-like text and personal data, which is redacted before the model sees it. claims-service computes a policy timeline and **risk signals** (early claim, late report, near the limit, frequent claims, repeated amount, the same file on another claim by SHA-256, instruction-like text) for the ADMIN only; signals are never sent to the model. Claim timing (accident claims from day 1, illness claims after the wording's waiting period) is read from approved wording metadata and shown to the customer on the policy page and to the assistant's policy tool.

**AI KYC check (ADR-23, FR-AI-16)**: `ai-agent-worker` checks a customer's identity documents about 20 seconds after the last `kyc.document_uploaded`. Rule checks first (an identity document exists, a number was entered and passed its format check, the customer is 18 or older, an address exists); then, with a live model, one request with the documents and the approved KYC guidelines. The model's per-document readings are turned into deterministic `DOC_MATCH_DOC-n` checks; the model can never advise `VERIFY` unless one identity document matches on type, name, date of birth, last 4 characters of the number, expiry and has no editing signs. A KYC variant of the bias guard allows the identity fields being compared but removes every other trait. Demo mode gives a labelled rule-only result.

## 9. Security architecture

| Layer | Controls |
|---|---|
| Edge (Nginx) | TLS (cert-manager/Let's Encrypt on AKS), HSTS, CSP, X-Frame-Options DENY, `limit_req` (auth: 5 r/s per IP, API: 20 r/s per IP, agent: 2 r/s), body size limits, `/internal` and `/metrics` denied, request-id injection |
| Service | JWT RS256 verification (iss, aud, exp, nbf), role decorator on **every** route (deny by default), ownership check in the service layer, marshmallow validation (unknown fields rejected), parameterized ORM, structured errors with no stack traces |
| Data | Separate DB roles, least-privilege grants, Argon2id passwords, hashed refresh tokens, masked identity numbers, no PAN/CVV, PII redaction in logs |
| Secrets | `.env` locally (git-ignored). K8s Secrets on Minikube. **Azure Key Vault + Secrets Store CSI Driver + Workload Identity** on AKS. JWT key pair rotation via `kid` in the JWKS. |
| Supply chain | Pinned dependencies, Snyk (deps), Trivy (images), gitleaks (secrets), Dependabot, minimal non-root images |
| AI | Delegated auth, role-filtered tools, confirmation gate, arg validation, output grounding, audit, rate and token budgets. Claim review (ADR-22) and KYC check (ADR-23): only `ai-agent-worker` holds a SERVICE secret, only two read-only claims endpoints and two read-only customer endpoints accept it, no customer identity in the bundle, evidence-checked and PII-redacted output, ADMIN-only results |

---

## 10. Deployment topology

```mermaid
flowchart TB
    subgraph Dev["Local: docker compose"]
        direction LR
        d1[nginx gateway] --- d2[6 services + agent] --- d3[(postgres 16)] --- d4[(rabbitmq)]
    end
    subgraph AKS["Azure (staging & prod: separate namespaces/subscriptions)"]
        direction TB
        ING[Ingress NGINX + cert-manager] --> GWK[gateway Deployment]
        GWK --> S1[service Deployments ×7<br/>HPA · probes · PDB]
        S1 --> PG[(Azure DB for PostgreSQL<br/>Flexible Server)]
        S1 --> RMQ[(RabbitMQ StatefulSet<br/>or Azure Service Bus later)]
        S1 --> BLOBA[(Azure Blob Storage)]
        KV[Azure Key Vault] -.CSI driver.-> S1
        ACR[Azure Container Registry] -.images.-> S1
        MON[Azure Monitor / Managed Prometheus / Grafana] -.scrape/logs.-> S1
    end
    GH[GitHub Actions] -->|build, scan, push| ACR
    GH -->|kubectl apply / kustomize overlays| AKS
```

**Current deployment (ADR-21):** Kubernetes is not built. Staging and production each run the docker compose stack on their own host, with `docker-compose.prod.yml` (restart policy, log rotation, resource limits, no broker port) and `docker-compose.monitoring.yml` (Prometheus, Alertmanager, Grafana, PostgreSQL exporter). Images come from GHCR: CI pushes `sha-<12>`, a manually approved release re-tags it `vX.Y.Z`. A TLS reverse proxy sits in front of the gateway. Procedures: [DEPLOYMENT.md](DEPLOYMENT.md), runbooks in [docs/runbooks](docs/runbooks). The AKS topology above remains the target for high availability.

When M9 is built, manifests use **Kustomize**: `k8s/base` plus overlays `minikube`, `staging` and `prod`. Kustomize is built into kubectl, so it adds no new technology. Rollouts use `RollingUpdate` (maxUnavailable 0, maxSurge 1). Rollback is `kubectl rollout undo`, or redeploying the previous image tag. Images are tagged with the git SHA, never `latest`.

---

## 11. Repository layout

```
insureflow-ai/
├── frontend/                     React + Vite + Tailwind
├── services/
│   ├── identity-service/         ┐
│   ├── customer-service/         │ each: app/, migrations/, tests/,
│   ├── policy-service/           │ Dockerfile, requirements.txt,
│   ├── quote-service/            │ requirements-dev.txt, README.md,
│   ├── claims-service/           │ openapi snapshot
│   └── billing-service/          ┘
├── libs/insureflow-common/       shared pip package (ADR-10)
├── ai-agent/
│   ├── agent.py                  app entrypoint
│   ├── harness/                  context, registry, validator, gate, executor, audit
│   ├── tools/                    one module per tool
│   ├── providers/                azure_foundry, embeddings, demo
│   ├── prompts/                  versioned system prompts
│   └── tests/
├── api-gateway/                  nginx.conf, Dockerfile
├── database/init/                role + DB creation SQL (dev/minikube)
├── k8s/{base,overlays/*}
├── scripts/                      validate.py, seed_demo.py, smoke.py
├── .claude/{agents,skills,commands}/
├── .github/workflows/ci.yml
├── docs/                         MILESTONES.md, ADRs (expanded), runbooks
└── *.md, docker-compose.yml
```
