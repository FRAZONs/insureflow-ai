# Changelog

All notable changes to this project are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/). Each entry names the requirement IDs it implements. Milestone gate results are recorded verbatim under the milestone that produced them.

## [Unreleased]

### Changed

- **ADR-20: Azure AI Foundry and Azure Blob Storage.** The assistant's live LLM is gpt-5-nano deployed in Azure AI Foundry (`LLM_PROVIDER=azure_foundry`, `/openai/v1` route, HTTPS only). Semantic RAG uses a Foundry embedding deployment (`RAG_EMBEDDING_PROVIDER=azure_foundry`). The Anthropic provider, the `anthropic` SDK and `ANTHROPIC_API_KEY`/`LLM_MODEL` are removed, and `AZURE_OPENAI_*` is renamed `AZURE_FOUNDRY_*` (FR-AI-09).
- `insureflow-common` 0.2.0: `AzureBlobStorage` creates its private container on first use, maps missing blobs to `FileNotFoundError` (404) and Azure failures to `DependencyUnavailable` (503), and supports managed identity via `AZURE_STORAGE_ACCOUNT_URL`. `STORAGE_BACKEND=azure_blob` without credentials fails fast at startup. The `azure` extra adds `azure-identity` (FR-CUS-04, FR-CLM-06).
- ai-agent output guard: amounts the user typed without a currency sign ("10 lakh cover", "50k") may be echoed; ranges such as "₹10–50 lakh" apply the unit to both ends, and "₹10L" reads as 10 lakh. Invented figures are still removed (FR-AI-06).
- ai-agent tool results: every INR money object sent to the model also carries a pre-formatted `rupees` string (amount stays in paise), and the system prompt tells the model to use it. gpt-5-nano was reading paise as rupees (100x too high), which the guard removed (FR-AI-06).
- ai-agent `get_claim_status` schema: "exactly one identifier" is now `minProperties`/`maxProperties` = 1 instead of a top-level `oneOf`, which Azure AI Foundry rejects (FR-AI-07).
- customer-service and claims-service images install `insureflow-common[azure]`. docker compose passes `STORAGE_BACKEND`, the Azure storage settings and the Foundry settings through from `.env`.

### Added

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
