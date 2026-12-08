# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Each entry names the requirement IDs it implements. Milestone gate results are recorded verbatim under the milestone that produced them.

## [Unreleased]

### Added

- **Docker Hub publish workflow.** `.github/workflows/docker-hub.yml` builds the eight images (six services, ai-agent, api-gateway), scans each with Trivy (fixable HIGH/CRITICAL blocks), and pushes `<user>/insureflow-<service>` to Docker Hub: `latest` and `sha-<12>` on `main`, plus `X.Y.Z` and `X.Y` on a `vX.Y.Z` tag. Pull requests build and scan only. Needs repository secrets `DOCKERHUB_USERNAME` and `DOCKERHUB_TOKEN`; without them the push is skipped with a warning. The GHCR pipeline in `ci.yml` and `release.yml` is unchanged. Run the result with `docker-compose.hub.yml`.
- **Advisory AI KYC check (FR-AI-16, ADR-23).** After a KYC upload, `ai-agent-worker` reads the identity documents with approved KYC guidelines from the knowledge base and advises `VERIFY`, `REJECT` or `INSUFFICIENT_EVIDENCE` on the admin's customer page ("AI document check"). The model reports per document whether the type, name, date of birth and address match, the last 4 characters of the number, the expiry and signs of editing; rules decide what may be advised (`VERIFY` needs one fully matching identity document, `REJECT` a cited contradiction). Only the last 4 characters are kept. Append-only `kyc_reviews` (ai-agent migration 0005), audited; ADMIN `GET /api/agent/kyc-reviews/{customer_id}` and `POST .../rerun`. customer-service gains an outbox (migration 0002), the `kyc.document_uploaded` event, a `customer-worker` compose service, and `GET /internal/customers/{id}/kyc-bundle` and `.../documents/{doc_id}/content` for the `ai-agent` identity only. Synthetic STAFF guide `knowledge/demo/kyc-guidelines.md`. The admin's Verify / Reject stay the only decision.
- **ID number and text patterns (FR-CUS-04/05).** `insureflow-common` 0.4.0 `patterns`: Aadhaar (12 digits, not starting 0/1, Verhoeff check digit), PAN (holder-type 4th letter), passport, driving licence, phone (Indian mobile or `+` international), and `scan_text` for instruction-like text and personal data with redaction; the log redactor also masks PANs. customer-service uses them for uploads and profiles; the KYC form asks for the document number (only the last 4 characters are stored) and checks it in the browser too.
- **Bias guard for AI reviews (FR-AI-14).** Text about personal traits is removed from claim reviews and KYC checks (with a guard note), a finding based only on claim history cannot count against a claim, and `REJECT` without a contradicting finding becomes `INSUFFICIENT_EVIDENCE`. The claim description reaches the model PII-redacted, with flags for instruction-like text.
- **Claim timeline and risk signals for the admin (FR-CLM-10).** claims-service `GET /api/claims/{id}/insights` (ADMIN): policy period, policy day of the incident, report delay, claims and approved amount on the policy, and signals (early claim, late report, near the limit, frequent claims, repeated amount, the same document file on another claim by SHA-256 (migration 0002), instruction-like text, personal data in text). Shown on the admin claim page; never sent to the AI.
- **When you can claim (FR-AI-15).** `GET /api/agent/policy-terms?product_code&start_date` returns when accident and illness claims open, from the approved wording's waiting period. The customer's policy page shows it, the assistant's policy tool includes it per policy, and the claim review adds a policy-timeline check.
- **Typo-tolerant product search (FR-AI-03).** "medicl", "helth" or "moter" find the right line (close matches against line keywords and product words).

### Fixed

- **KYC document numbers never showed (FR-CUS-05).** The frontend read `masked_number`; the API field is `id_number_masked`.
- **Admins can open claim documents (FR-CLM-06).** claims-service adds `GET /api/claims/{id}/documents/{doc_id}` (the claim's owner or ADMIN; attachment, `no-store`; 404 for anyone else), like the KYC document download. The admin claim page lists the supporting documents with a View button, numbered `DOC-n` as in the AI review; the customer's claim page lists them too. Before, the admin saw only a document count.
- **Assistant product search understood only exact words (FR-AI-03).** "medical insurance" returned 0 products because every word, including "insurance", had to appear in a product's text. Filler words are now ignored, everyday words pick the line (medical, mediclaim, hospital -> HEALTH; car, bike -> MOTOR; term plan -> LIFE; trip, abroad -> TRAVEL), any remaining word may match, and words that match nothing in a known line list the whole line with a note instead of nothing.

## [1.0.0] - 2026-12-03

First release. Six Flask services (identity, customer, policy, quote, claims, billing), the Nginx gateway, the React frontend and the AI assistant (`ai-agent`: model + harness, knowledge retrieval, advisory claim review) on docker compose, with CI/CD to GHCR, monitoring and backup/restore. Kubernetes (M9) is not part of this release (ADR-21). Open milestone gate items (no contract fuzzing, Playwright, axe or broker-outage test yet) are listed in docs/MILESTONES.md under "Status at v1.0.0". Last code commit `aee6568`: CI run 47055689213, 12 of 12 jobs passed.

### Added (AI claim review)

- **Illness waiting-period rule in the claim review (FR-AI-13).** Policy wordings can state `initial_waiting_days` in their front matter (validated at ingestion: POLICY_WORDING with a product_code, 0 to 3650; migration 0004 adds the column and a check constraint). The review counts the policy day of the incident against the wording in force at policy start, and the model now reports the `cause` with evidence. An illness inside the window is a blocking rule failure (`REJECT`), an accident shown by a document passes, and an unknown cause cannot be `ACCEPT`. The demo Health Silver 2025.2/2026.2 and Health Gold 2026.2 wordings carry 30 days. Verified live with gpt-5-nano: a dengue claim on policy day 0 went from the model's `ACCEPT` to `REJECT`, and an accident claim on day 0 stayed `ACCEPT`.
- **Advisory AI claim review (FR-AI-13, ADR-22).** When a claim is submitted, edited or gets a document, `ai-agent-worker` reads the claim's documents (PDF and images, sent to gpt-5-nano), the policy coverage, claims-service's eligibility result, a minimized claim history and the product's approved policy wording, and stores `ACCEPT`, `REJECT` or `INSUFFICIENT_EVIDENCE` with evidence-cited findings. Rule failures override the model; unsupported amounts and findings without evidence are removed; output is PII-redacted; reviews are append-only (migration 0003) and audited. ADMIN sees it in an "AI review (advisory)" panel on the claim page and can ask for a new review; the admin's Approve/Reject stays the only decision. Demo mode gives a labelled rule-only review.
- claims-service: outbox events `claim.submitted`, `claim.updated`, `claim.document_uploaded`, and `GET /internal/claims/{id}/review-bundle` and `.../documents/{doc_id}/content` for the `ai-agent` service identity only (403 for other services).
- ai-agent: `GET /api/agent/claim-reviews/{claim_id}` and `POST .../rerun` (ADMIN), `flask claim-review worker|run`, `Provider.complete_json` with PDF/image parts (Azure AI Foundry adapter).
- Compose: `ai-agent-worker` service; identity lists `ai-agent=${AI_AGENT_SERVICE_CLIENT_SECRET}` in `SERVICE_CLIENTS`; `.env.example` gains `AI_AGENT_SERVICE_CLIENT_SECRET` (filled by `gen_keys.py`).

### Changed

- `insureflow-common` 0.3.0: dead letters go only to the DLQ of the queue they failed in. Before, every `*.dlq` was bound to the shared fanout `insureflow.events.dlx`, so each poison message was copied into all three DLQs. DLQs are now bound through the headers exchange `insureflow.events.dlx.by-queue` on `x-first-death-queue` (`all-with-x`, RabbitMQ 3.10+). Queue arguments are unchanged and the old binding is removed on worker start, so existing brokers migrate without losing messages. Verified on the live stack: one poison message each to policy and claims reached only their own DLQ (ADR-08).
- Validation harness `compose` check: without a `.env` (CI, fresh clones) it validates against `.env.example` and a placeholder JWT key instead of failing, and it now checks the base, prod and monitoring stacks.
- ai-agent output guard: currency figures written with a unit inside tool text (for example "₹50 lakh" in a knowledge excerpt) now ground the same figure in the answer. Before, only the bare number (50) was collected, so correct quotes from documents were removed. Figures absent from the tool results are still removed (FR-AI-06).
- **ADR-20: Azure AI Foundry and Azure Blob Storage.** The assistant's live LLM is gpt-5-nano deployed in Azure AI Foundry (`LLM_PROVIDER=azure_foundry`, `/openai/v1` route, HTTPS only). Semantic RAG uses a Foundry embedding deployment (`RAG_EMBEDDING_PROVIDER=azure_foundry`). The Anthropic provider, the `anthropic` SDK and `ANTHROPIC_API_KEY`/`LLM_MODEL` are removed, and `AZURE_OPENAI_*` is renamed `AZURE_FOUNDRY_*` (FR-AI-09).
- `insureflow-common` 0.2.0: `AzureBlobStorage` creates its private container on first use, maps missing blobs to `FileNotFoundError` (404) and Azure failures to `DependencyUnavailable` (503), and supports managed identity via `AZURE_STORAGE_ACCOUNT_URL`. `STORAGE_BACKEND=azure_blob` without credentials fails fast at startup. The `azure` extra adds `azure-identity` (FR-CUS-04, FR-CLM-06).
- ai-agent output guard: amounts the user typed without a currency sign ("10 lakh cover", "50k") may be echoed; ranges such as "₹10–50 lakh" apply the unit to both ends, and "₹10L" reads as 10 lakh. Invented figures are still removed (FR-AI-06).
- ai-agent tool results: every INR money object sent to the model also carries a pre-formatted `rupees` string (amount stays in paise), and the system prompt tells the model to use it. gpt-5-nano was reading paise as rupees (100x too high), which the guard removed (FR-AI-06).
- ai-agent `get_claim_status` schema: "exactly one identifier" is now `minProperties`/`maxProperties` = 1 instead of a top-level `oneOf`, which Azure AI Foundry rejects (FR-AI-07).
- customer-service and claims-service images install `insureflow-common[azure]`. docker compose passes `STORAGE_BACKEND`, the Azure storage settings and the Foundry settings through from `.env`.

### Added

- **Synthetic demo knowledge base** (FR-AI-03): 10 labelled synthetic documents in `ai-agent/knowledge/demo/` (8 products' wordings and brochures, claims FAQ, servicing FAQ, STAFF-only underwriting guide, and a superseded Health Silver 2025.1 version). Ingested 10 documents / 69 chunks into the dev stack; live gpt-5-nano answers cite them, use the current version, and CLIENT users do not see the STAFF guide. Must not be ingested in production.
- **M10 CI/CD (ADR-21).** `ci.yml` now runs gitleaks, the full validation harness (Python 3.13, Node 22, Postgres service), an 8-image matrix (build, Trivy gate on fixable HIGH/CRITICAL, push `sha-<12>` and `main` to GHCR on `main`), Snyk when `SNYK_TOKEN` is set (otherwise reported as skipped), and an e2e job (compose stack, `scripts/smoke.py`, k6 load smoke with p95 < 800 ms and < 1% errors). `release.yml` re-tags tested images as `vX.Y.Z` and `latest` behind the `production` environment approval. Dependabot for pip, npm, Docker and Actions. `.trivyignore` (no exceptions).
- Validation harness: real migration round-trip checks (upgrade, downgrade -1, upgrade on a fresh database) and OpenAPI snapshot drift checks for all six services and ai-agent (`scripts/service_checks.py`); new snapshots for billing, identity, policy and ai-agent.
- Images: every runtime image applies OS security updates and removes pip; the gateway uses `nginx:1.30-alpine`. Compose images are parameterised (`IMAGE_REGISTRY`, `IMAGE_TAG`), plus `APP_ENV` and `GATEWAY_PORT`.
- **M11 production readiness.** `docker-compose.prod.yml` (restart, log rotation, resource limits, no broker port). `docker-compose.monitoring.yml` with Prometheus, Alertmanager, Grafana (provisioned *InsureFlow overview* dashboard) and a PostgreSQL exporter, all bound to 127.0.0.1; eight alert rules. Service metrics are aggregated across gunicorn workers (`PROMETHEUS_MULTIPROC_DIR`). `scripts/backup.py` (backup, restore drill, restore). DEPLOYMENT.md and runbooks for service-down, database, messaging, high error rate and backup/restore. `GRAFANA_ADMIN_PASSWORD` in `.env.example`.
- M0 foundations: `.gitignore`, `.gitattributes`, `.env.example`, CLAUDE.md, six subagents in `.claude/agents`, the `insureflow` skill, slash commands (`/validate`, `/new-service`, `/review-security`, `/implement-milestone`).
- `scripts/validate.py` validation harness and its self-tests in `scripts/tests` (12 tests).
- README.md, DEVELOPMENT.md, TESTING.md and this CHANGELOG.
- Minimal CI (`.github/workflows/ci.yml`): gitleaks over the full history, plus the validation harness against a Postgres 16 service container.
- `libs/insureflow-common` and `services/identity-service` (FR-ID-*), pulled forward from M1. The rest of M1 (gateway, `database/init`, docker compose, `scripts/gen_keys.py`, migration round-trip check) is not done yet.

- customer-service (FR-CUS-*): profiles, KYC document upload and admin decisions, agent assignment, internal summary endpoint. 88 tests.
- policy-service (FR-POL-*): seeded product catalogue (4 lines), policy state machine, apply from an accepted quote with KYC check, activation on `payment.succeeded`. 131 tests.
- quote-service (FR-QUO-*): deterministic versioned pricing, underwriting decision, degraded and cached peer paths, compare, accept/withdraw. 116 tests.
- claims-service (FR-CLM-*): eligibility, claim state machine with append-only history, documents, `claim.approved` outbox event, settlement on `payout.succeeded`. 116 tests.
- billing-service (FR-BIL-*): simulated gateway, idempotent payments, invoices, refunds, claim payouts, GST. 66 tests.
- React frontend: client area (dashboard, products, quotes, policies, pay, claims, payments, profile and KYC) and admin area (dashboard, KYC review, applications, claims, payments, users). Dark premium design system with page transitions, particle backdrop and animated counters; fonts bundled locally.
- AI assistant (FR-AI-01..12): `ai-agent` service with the model + harness design (input guard, tool registry, argument validator with repair loop, permission gate, single-use confirmation store bound to an argument hash, allow-listed executor using the user's own token, grounding output guard, append-only audit), demo provider that needs no API key plus Anthropic and Azure OpenAI providers, SSE chat endpoint, 115 tests at 97% coverage. Chat screen in the frontend with history, suggested prompts, live tool status and confirmation cards; gateway streaming route; compose service; `ai-agent` check in `scripts/validate.py`.
- Full stack in `docker-compose.yml` (12 containers) and `scripts/smoke.py` end-to-end test.
- Knowledge retrieval for the assistant (FR-AI-01, FR-AI-03, FR-AI-06; ADR-19):
  - `search_knowledge_base` READ tool over approved documents in `agent_db` (migration `0002`).
  - `flask knowledge ingest|list|withdraw` commands.
  - Filtering by role scope, effective date and version supersession.
  - PostgreSQL full-text retrieval by default; optional Azure OpenAI semantic retrieval.
  - Citation checking and a harness-built Sources list in the output guard.
  - Demo-mode routing for product-terms questions.
  - New config `RAG_*` and `AZURE_OPENAI_EMBEDDING_DEPLOYMENT`; compose mounts `ai-agent/knowledge` read-only. No new dependency.
  - 47 new tests (162 total, 96% coverage on harness/tools/rag).

### Changed

- `start_policy_application` now accepts the quote (`POST /api/quotes/{id}/accept`) and then creates the policy, both inside the one user-confirmed action, because the policy service requires an ACCEPTED quote. The executor allow-list gained that single path (documented in ARCHITECTURE.md §8).

- Applied `ruff --fix` and `ruff format` across `scripts`, `services` and `libs` (import order, formatting only; no behavior change).

### Full-stack check (2026-12-01)

`python scripts/smoke.py` through the gateway: register, profile, KYC, quote, accept, apply, pay (idempotent replay), policy ACTIVE, claim, approve, SETTLED, admin stats. Result: `SMOKE PASSED`.
`python scripts/validate.py`: 19 passed, 0 failed, 7 skipped (k8s manifests and migration round-trip not implemented yet).

## Gate results

### M10: CI/CD + security (GitHub Actions, 2026-12-03)

Run: https://github.com/FRAZONs/insureflow-ai/actions/runs/47039549490 (commit `7fdfea4` on `main`, attempt 2): **success, 12 of 12 jobs**.

- gitleaks (full history): passed.
- validate: harness on Python 3.13 / Node 22 with a Postgres 16 service container, every check passed except k8s (skipped, M9 not built).
- images ×8: built, Trivy (fixable HIGH/CRITICAL) passed, pushed `sha-7fdfea4deeaa` and `main` to GHCR.
- dependencies: Snyk *skipped: SNYK_TOKEN not configured*.
- e2e: full compose stack, `scripts/smoke.py` passed all 16 steps (register → KYC → quote → pay → ACTIVE → claim → SETTLED, plus the demo-mode assistant with confirmation and replay refusal), and the k6 load smoke met its thresholds (p95 < 800 ms, errors < 1%, checks > 99%).

The first runs failed on the `compose` check (no `.env` on the runner); fixed in `7fdfea4`. This also closes the M0 criterion "CI green on first push".

### M11: Production readiness (local, 2026-12-03)

Restore drill and live restore passed; output recorded in docs/runbooks/backup-restore.md. Monitoring stack verified: 11/11 Prometheus targets up, 8 alert rules loaded, `ServiceDown` reached Alertmanager 150 s after stopping quote-service. DEPLOYMENT.md written; not yet walked through on a real server.

### M0: Foundations (run 2026-12-01, local Windows host)

```
$ python scripts/validate.py
InsureFlow validation harness: 1 service(s) discovered, 11 check(s) selected

  PASS  docs                           0.00s  10 required documents present
  PASS  claude-config                  0.00s  6 agents, 1 skill(s), 4 commands
  PASS  secrets                        0.36s  built-in scanner: 79 files clean; gitleaks not installed locally (runs in CI)
  PASS  lint                           0.61s  ruff check + format clean on scripts, services, libs
  PASS  harness-selftest               1.92s  12 passed in 0.08s
  SKIP  compose                        0.00s  docker-compose.yml not created yet (M1)
  SKIP  frontend                       0.00s  frontend not scaffolded yet (M7)
  SKIP  k8s                            0.00s  k8s manifests not created yet (M9)
  PASS  identity-service:structure     0.00s  standard layout present
  PASS  identity-service:tests        25.15s  40 passed in 20.24s
  SKIP  identity-service:migrations    0.00s  migration round-trip check not implemented until M1

Summary: 7 passed, 0 failed, 4 skipped
```

- The gate expected "0 services"; it reports 1 because identity-service was built ahead of M1.
- **Not yet verified:** "CI is green on the first push". The repository has no commits and no remote yet, so CI has never run.
