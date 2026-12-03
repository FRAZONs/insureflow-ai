# Implementation Milestones

Status: **Approved** 2026-12-01; v1.0.0 released from it on 2026-12-03 (see "Status at v1.0.0" below). Each milestone ends with a **verification gate**. The next milestone does not start until the gate's commands have actually been run and their output recorded in CHANGELOG.md.

| # | Milestone | Scope | Verification gate (exit criteria) |
|---|---|---|---|
| **M0** | Foundations | Repo init, `.gitignore`, `.env.example`, CLAUDE.md, `.claude/agents` (6), `.claude/skills/insureflow` (wraps skill.md), `.claude/commands` (`/validate`, `/new-service`, `/review-security`), `scripts/validate.py` skeleton, DEVELOPMENT.md, TESTING.md, CHANGELOG.md, minimal CI (lint + gitleaks) | `python scripts/validate.py` runs and reports "0 services". CI is green on the first push. |
| **M1** | Platform + Identity | `libs/insureflow-common` (auth, errors, logging, http client, health), Postgres + `database/init` (7 DBs/roles), Nginx gateway, **identity-service** complete, JWT key generation script | Unit and integration tests pass. Register → login → me → refresh → logout works via curl through the gateway. A test proves cross-DB access is denied. A schemathesis run is clean. |
| **M2** | Customer | customer-service: profile, addresses, KYC upload (local storage), admin KYC decisions, agent assignment, `/internal/customers/{id}/summary` | Tests pass. The upload rejects bad MIME types and size limits. The ownership-returns-404 test passes. |
| **M3** | Policy (catalogue) | policy-service: products CRUD, seed catalogue (4 lines), policy model + state machine (transitions unit-tested), `/internal/policies/{id}` | State machine: 100% transition coverage. Product endpoints have contract tests. |
| **M4** | Quote | quote-service: versioned pricing rules, premium breakdown, underwriting decision, compare, accept/withdraw. Policy creation from a quote (sync to Quote + Customer). | A golden-file test reproduces the pricing exactly. A 503 test runs with Customer down (degraded path) and with Policy down (cache path). |
| **M5** | Billing + events | billing-service: simulated gateway, idempotency, invoices, refunds. **RabbitMQ + outbox + consumers**. Policy activation on `payment.succeeded`. Expiry cron. | Duplicate-delivery test (event processed once). Idempotent replay test. Kill-RabbitMQ test (outbox drains after recovery). E2E: quote → policy ACTIVE. |
| **M6** | Claims | claims-service: eligibility, status machine, documents, history, `claim.approved` → payout → `SETTLED` | Full smoke script passes end-to-end through the gateway. |
| **M7** | Frontend | Auth, client dashboard, products, quote calculator, apply + pay (simulator), policies, claims, payments. Admin dashboard (KPIs + charts), customers/KYC review, applications, claims review, transactions, audit, config. | Vitest + Playwright E2E against compose. Axe accessibility check. Mobile viewport check. |
| **M8** | AI agent | agent_db, harness (context, registry, validator, gate, confirmation, executor, output guard, audit), DemoProvider, Azure AI Foundry (gpt-5-nano) provider (ADR-20), SSE endpoint, chat UI with tool status and confirmation cards | Harness test suite (demo + scripted provider). Red-team tests: prompt injection in a claim description, cross-customer data request, confirmation replay with altered args. All are blocked. |
| **M9** | Kubernetes | Kustomize base + overlays (minikube/staging/prod), probes, resources, HPA, PDB, migration Job, expiry CronJob, RabbitMQ StatefulSet, PVCs | `kubectl apply -k overlays/minikube`, then the smoke script passes in-cluster. A rollback drill is executed and documented. |
| **M10** | CI/CD + security | Full `ci.yml` (lint, unit, integration with service containers, contract, migration check, build, Snyk, Trivy, push to ACR, deploy staging, manual-approval prod), Key Vault CSI + Workload Identity, security-agent review, k6 load smoke | A pipeline run link is recorded with real results. Scans run (or are explicitly reported as *skipped: token not configured*). |
| **M11** | Production readiness | Monitoring dashboards, alerts, backup/restore procedure (tested restore), environment separation, DEPLOYMENT.md, runbooks | Restore drill output is recorded. DEPLOYMENT.md has been walked through from scratch. |

**M9/M10/M11 scope change (2026-12-02, ADR-21):** M9 (Kubernetes) is skipped by decision. M10 is delivered as GitHub Actions + GitHub Container Registry with a manually approved release workflow, instead of ACR and AKS deploys; Key Vault is deferred with AKS. M11 is delivered on the docker compose deployment: Prometheus/Alertmanager/Grafana, alert runbooks in `docs/runbooks/`, `scripts/backup.py` with a restore drill, and DEPLOYMENT.md.

## Status at v1.0.0 (2026-12-03)

Evidence is the validation harness (`python scripts/validate.py`: 34 passed, 0 failed, 1 skipped for k8s) and CI on `main` (run 47055689213: 12 of 12 jobs, including the e2e smoke test through the gateway and the k6 load smoke). Gate items with no test or recorded run are listed as **open**; they were not verified and are not claimed.

| # | Status | Gate evidence | Open gate items |
|---|---|---|---|
| M0 | Done | Harness runs; CI green (run 47039549490) | None |
| M1 | Built | identity tests, migration round-trip, smoke register/login/refresh/logout through the gateway | schemathesis contract run (not set up); a dedicated cross-DB access-denied test is not recorded |
| M2 | Built | customer tests (MIME, size, ownership 404) | None known |
| M3 | Built | policy tests, state machine transitions | Transition coverage figure not recorded |
| M4 | Built | golden pricing test, degraded and cached peer paths | None known |
| M5 | Built | duplicate-delivery and idempotent replay tests, smoke quote → ACTIVE | Kill-RabbitMQ (outbox drains after recovery) test |
| M6 | Built | claims tests, full smoke to SETTLED | None |
| M7 | Built | Vitest (30 tests), production build | Playwright E2E, axe accessibility check, mobile viewport check |
| M8 | Built | ai-agent suite (212 tests) incl. injection, cross-customer and replay red-team tests; live gpt-5-nano checks | None |
| M9 | Skipped | ADR-21 | Not built |
| M10 | Done (scope per ADR-21) | CI run 47039549490; release workflow behind a required reviewer | Snyk skipped until `SNYK_TOKEN` is set |
| M11 | Built | Restore drill, alert test (CHANGELOG gate results) | DEPLOYMENT.md walk-through on a real server |

**Ordering rationale:** Identity comes first because every other service depends on token verification. Customer comes next because quote prefill and policy KYC depend on it. Quote precedes Billing because payments need a policy, which needs a quote. RabbitMQ arrives with Billing (M5) because that is the first genuinely asynchronous workflow (payment → activation). The frontend comes after the backend flows exist, so it is never built on mocks. Basic screens can be pulled forward to M2 if you want visual progress earlier.

**Environment notes (checked 2026-12-01):** Python 3.14, Node 24, Docker 29, kubectl 1.36 and Azure CLI are installed. **Minikube, GNU make and the GitHub CLI are not installed.** The harness is therefore a cross-platform Python script (not a Makefile), and Minikube must be installed before M9.
