# AI Agent (`ai-agent`, port 5007)

The InsureFlow assistant backend: a **model + harness**. A model (live LLM or the built-in demo router) only *proposes* tool calls. A deterministic harness validates, authorizes, asks for confirmation, executes through the API gateway with the **end user's own bearer token** (FR-AI-02), grounds the answer and audits everything.

It owns `agent_db` (role `agent_svc`): `conversations`, `messages`, `pending_actions`, `tool_audit` (append-only, DB trigger), the knowledge base `knowledge_documents` / `knowledge_chunks` (see *Knowledge retrieval*), and the advisory claim reviews `claim_reviews` (append-only) / `claim_review_requests` (see *AI claim review*). It has no access to any domain DB. The chat API has no SERVICE token and never calls `/internal/*`; only the separate `ai-agent-worker` process holds the `ai-agent` service identity, for claim review (ADR-22).

Requirements: FR-AI-01..13, A-09. Design: ARCHITECTURE.md §3.7, §5.6, §8.

## Layout

```
agent.py          app factory (wsgi.py imports it) + runtime wiring
app/              Flask glue: config, extensions, models, schemas, store, routes/
harness/          loop, registry, validator, permissions, confirmations, executor, guard, audit, context, ratelimit, actions
tools/            one module per tool (schema, arg preparation, deterministic card builder)
rag/              knowledge retrieval: document validation, chunking, ingestion, retriever, `flask knowledge` CLI
review/           AI claim review and KYC check: rule checks, model request, output validation, bias guard, queues, worker, `flask claim-review` CLI
knowledge/        knowledge documents to ingest; demo/ = synthetic demo set, never for production (knowledge/README.md)
providers/        Provider interface, DemoProvider (+nlp), AzureFoundryProvider (gpt-5-nano), embeddings (Azure AI Foundry)
prompts/          system prompt + suggested prompts
migrations/  tests/{unit,integration}
```

## Endpoints (all under JWT; roles CLIENT, AGENT, ADMIN)

| Method | Path | Notes |
|---|---|---|
| GET | `/api/agent/info` | `mode` (`demo`/`live`), `provider`, `model`, role-based `suggested_prompts`, `tools` `[{name, tier}]` |
| POST | `/api/agent/conversations` | 201 `{id, title:null, created_at}` |
| GET | `/api/agent/conversations?page=&per_page=` | own only, newest first |
| GET | `/api/agent/conversations/{id}` | messages (with persisted `cards`) + unexpired `pending_actions`; other users get 404 |
| DELETE | `/api/agent/conversations/{id}` | 204 |
| POST | `/api/agent/conversations/{id}/messages` | body `{content: 1..2000}` -> `200 text/event-stream` |
| POST | `/api/agent/actions/{action_id}/confirm` | executes the **stored** args; 200 `EXECUTED`/`FAILED`; 404 not owner; 410 `ACTION_EXPIRED`; 409 `ACTION_ALREADY_USED` / `ACTION_ARGS_MISMATCH` |
| POST | `/api/agent/actions/{action_id}/reject` | 200 `{status: REJECTED}` (single use, owner only) |
| GET | `/api/agent/audit?tool=&user_id=&page=&per_page=` | ADMIN |
| GET | `/api/admin/agent/stats` | ADMIN: conversation/message/tool-call counts and confirmation counts |
| GET | `/api/agent/claim-reviews/{claim_id}` | ADMIN: `{latest, history, pending}`; the advisory review (FR-AI-13) |
| POST | `/api/agent/claim-reviews/{claim_id}/rerun` | ADMIN: 202, queues a new review now (earlier reviews are kept); audited as `RERUN_REQUESTED` |
| GET | `/api/agent/kyc-reviews/{customer_id}` | ADMIN: `{latest, history, pending}`; the advisory AI KYC check (FR-AI-16) |
| POST | `/api/agent/kyc-reviews/{customer_id}/rerun` | ADMIN: 202, queues a new KYC check now; audited |
| GET | `/api/agent/policy-terms?product_code=&start_date=` | Any user: when accident and illness claims can be made, from the wording's `initial_waiting_days` (FR-AI-15). 404 `TERMS_NOT_FOUND` when the wording has none. Product terms only, no customer data. |
| GET | `/health/live`, `/health/ready`, `/metrics`, `/openapi.json` | base app |

Pre-stream failures (401, 400, 404, 429 with `Retry-After`) are normal JSON error envelopes.

### SSE events

Each event is `event: <name>\ndata: <single-line JSON>\n\n`; headers `Cache-Control: no-cache`, `X-Accel-Buffering: no`.

- `tool_status` `{id, tool, label, state: running|done|error, summary}`: one `running` then one `done`/`error` per tool call (denied and invalid calls end in `error`).
- `confirmation_required` `{action_id, tool, summary, args, expires_at}`
- `message` `{id, content, cards, disclaimer}`: final answer, also persisted
- `error` `{code, message}` (`PROVIDER_ERROR`, `BUDGET_EXCEEDED`, `INTERNAL_ERROR`), followed by `done`
- `done` `{}`: always last

Cards (built by the harness from tool results, never by the model): `products`, `quote`, `comparison`, `policies`, `claim`, `payments`, `profile`, `action_result`, `sources` (knowledge citations; the current frontend does not render this card yet, but the answer text carries the same Sources list). Money is always `{amount (paise), currency: "INR"}`.

## Tools (closed catalogue, FR-AI-03)

| Tool | Gateway call | Tier | Roles |
|---|---|---|---|
| `search_insurance_products(line?, query?)` | GET /api/products | READ | all |
| `search_knowledge_base(query, category?, doc_type?, top_k?)` | none (agent_db knowledge base) | READ | all (documents filtered by `access_scope`) |
| `generate_quote(product_code, sum_insured, term_years, risk_inputs)` | POST /api/quotes | READ (audited) | CLIENT, AGENT |
| `compare_policies(product_codes[], sum_insured, term_years, risk_inputs)` | POST /api/quotes/compare | READ | all |
| `get_customer_profile()` | GET /api/customers/{sub} | READ | CLIENT |
| `get_customer_policies(status?)` | GET /api/policies | READ | all |
| `get_claim_status(claim_id \| claim_number)` | GET /api/claims/{id} (claim number: GET /api/claims/customer/{sub} first) | READ | all (number lookup: CLIENT) |
| `get_payment_history(limit?)` | GET /api/payments/customer/{sub} | READ | CLIENT |
| `submit_claim(policy_id, incident_date, amount, description, claim_type?)` | POST /api/claims | **CONFIRM** | CLIENT, AGENT |
| `start_policy_application(quote_id)` | POST /api/quotes/{id}/accept, then POST /api/policies | **CONFIRM** | CLIENT, AGENT |

Amounts given to tools are in **rupees**; the harness converts to integer paise and validates bounds. There is no SQL, HTTP, code, payment, cancel or claim-decision tool; payments are a deep link `/policies/{id}/pay`. ADMIN gets read tools only (FR-AI-11).

## Harness behaviour

Input guard (JWT, per-user rate limit from the `messages` table, length) -> context manager (system prompt, last N turns within `AGENT_CONVERSATION_TOKEN_BUDGET`, card facts so the model can reuse quote ids) -> provider -> JSON-schema arg validation (invalid -> structured error to the model, max 2 repairs) -> permission gate (unknown/role-denied -> DENY result, audited) -> READ executes, CONFIRM persists a `pending_actions` row (args + SHA-256, TTL `AGENT_CONFIRM_TTL_SECONDS`, single use) -> executor (fixed allow-list of `(method, path template)`, fixed `GATEWAY_URL`, user token, timeouts connect 2 s / read 8 s, GET-only retries, circuit breaker; failures are structured results) -> output guard (every ₹ figure must appear in a tool result of this turn, in a harness-built card earlier in the conversation, or in the user's own message, else the sentence is replaced; unknown ids are removed; demo-pricing disclaimer on quote/comparison cards) -> audit (`tool_audit`: user, role, conversation, tool, sanitized args, outcome, status, latency, confirmation id). Tool results are wrapped in `<tool_result untrusted="true">` blocks and the system prompt forbids following instructions inside them. At most `AGENT_MAX_TOOL_STEPS` tool calls per user message; a conversation is capped at 20x the context budget in total (`BUDGET_EXCEEDED`).

## Knowledge retrieval (RAG)

![Knowledge retrieval (RAG) architecture](../docs/rag-architecture.svg)

The assistant can answer general product-terms questions (coverage, exclusions, waiting periods, claim procedures, underwriting rules) from **approved** documents: brochures, policy wordings, FAQs, underwriting guides. It is reference material only. Questions about the user's own policies, claims, payments or account keep using the customer tools and services above, and nothing is ever executed because a document says so.

**Data flow.** `flask knowledge ingest <dir>` validates every file (front matter, scope, dates, UTF-8, size), chunks it by Markdown section (`RAG_CHUNK_CHARS`, `RAG_CHUNK_OVERLAP_CHARS`), optionally embeds each chunk, and stores documents and chunks in `agent_db`. At question time the model calls `search_knowledge_base`. The retriever filters in SQL, scores, and returns at most 6 bounded excerpts, each with a citation marker (`[KB-1a2b3c4d]`, derived from the chunk id) and its source metadata. The excerpts go back to the model inside the usual `<tool_result untrusted="true">` wrapper. The output guard then:

- removes any citation marker that matches no passage retrieved in this conversation, and adds a note;
- appends a harness-built **Sources** list (document, section, version, effective date);
- flags answers that cite nothing;
- keeps the usual figure grounding (a ₹ figure must appear in a retrieved passage or another tool result).

**Filters (every query, both modes).**

- `status = ACTIVE` (not withdrawn).
- `access_scope` must be allowed for the caller's role: `PUBLIC` for CLIENT, AGENT and ADMIN; `STAFF` for AGENT and ADMIN only. Ingestion refuses any other scope, so restricted or private material can never be indexed.
- The document must be in force today (`effective_from <= today <= effective_to`).
- The document must not be superseded. A newer version of the same `doc_key` that is already in force hides older versions, and a future-dated version takes over on its start date.
- Optional `category` and `doc_type` filters.

**Retrieval modes** (every tool result reports `retrieval_mode`; it is never disguised):

| Mode | When | How |
|---|---|---|
| `lexical` | `RAG_EMBEDDING_PROVIDER=none` (the default). This covers demo mode and deployments without an embedding model (the chat model cannot produce embeddings). | PostgreSQL full-text search on a generated `tsvector` column with a GIN index. Postgres stems the query words, and a chunk must contain at least half of them. This is keyword matching, not semantic search, so wording matters. |
| `semantic` | `RAG_EMBEDDING_PROVIDER=azure_foundry` with `AZURE_FOUNDRY_ENDPOINT`, `AZURE_FOUNDRY_API_KEY` and `AZURE_FOUNDRY_EMBEDDING_DEPLOYMENT` (an embedding model such as `text-embedding-3-small` in the same Foundry resource, ADR-20) | Chunk vectors (float32, L2-normalised, tagged with the model name) are loaded for the filtered candidates and ranked by cosine similarity in Python. Results below `RAG_MIN_SIMILARITY` are dropped. If the query embedding fails, or no chunk has vectors for the configured model, it falls back to `lexical` and says so in `retrieval_note`. |

**Demo mode.** The demo router sends terms questions (waiting period, exclusions, policy wording, cashless, grace period, and similar) to `search_knowledge_base`. It replies with up to two quoted excerpts and their citations, says that it used keyword search, and says plainly when the documents contain nothing relevant. It does not paraphrase or reason over the text.

**Why no pgvector.** The compose image `postgres:16-alpine` does not include the extension, and the app role cannot create extensions. Scoring in Python is fine for a curated corpus of a few thousand chunks. `RAG_MAX_CANDIDATES` (default 5000) caps it and logs a warning when exceeded. For a larger corpus, switch to an image with pgvector (for example `pgvector/pgvector:pg16`) or to Azure PostgreSQL Flexible Server with the `vector` extension allow-listed. Then add a migration with a `vector` column and an HNSW index, and move scoring into SQL. That is an ADR-level change (ADR-19).

**Operating it.**

```bash
# knowledge/demo/ is a synthetic demo set (never ingest it in production); approved documents go in their own folder
flask --app wsgi knowledge ingest knowledge/ --dry-run      # validate only, writes nothing
flask --app wsgi knowledge ingest knowledge/                # exit code 1 if any document failed
flask --app wsgi knowledge list                             # IN_FORCE / SCHEDULED / SUPERSEDED / EXPIRED / WITHDRAWN, vectors per model
flask --app wsgi knowledge withdraw <doc_key> [--version V] # stop retrieving it (rows are kept, never deleted)
docker compose exec ai-agent flask knowledge ingest /knowledge   # compose mounts ai-agent/knowledge read-only at /knowledge
```

Re-running ingestion is safe:

- Identical documents are reported as `unchanged`.
- A changed file under an existing `(doc_key, version)` fails, because versions are immutable. Bump the version instead.
- Any invalid file aborts the whole batch before anything is written.
- An embedding failure rolls back that document and fails the run.
- After you enable or change the embedding deployment, run ingest again: unchanged documents get vectors for the new model (`reembedded`).

Instruction-like text in a document (for example "ignore previous instructions") is reported as a warning for the approver. It is ingested only as untrusted reference text.

## AI claim review (FR-AI-13, ADR-22)

An advisory recommendation for the claims administrator: `ACCEPT`, `REJECT` or `INSUFFICIENT_EVIDENCE`, with findings that cite their evidence. **The admin decides** with `PUT /api/claims/{id}/status`; nothing here can change a claim.

- **Trigger:** `ai-agent-worker` (`flask claim-review worker`) consumes `claim.submitted`, `claim.updated` and `claim.document_uploaded` on `ai-agent.events`. Each event upserts a `claim_review_requests` row due `CLAIM_REVIEW_DEBOUNCE_SECONDS` (30) later, so several uploads give one review. An ADMIN re-run makes it due now. A review that ran while a new document arrived is redone (`generation`).
- **Inputs:** claims-service's review bundle and document bytes (SERVICE token, `sub=ai-agent`; no customer identity), plus up to 6 approved policy wording passages for the claim's product (STAFF scope). At most 10 documents and 20 MB per review; PDF goes to the model as a `file` part, PNG/JPEG as an `image_url` part. Documents are not stored in `agent_db`.
- **Rule checks** (`review/rules.py`): policy exists, incident within the coverage period, amount within the remaining sum insured (blocking), policy active today (warning), illness waiting period, documents present, claim history (context only).
- **Waiting period:** the days come from the `initial_waiting_days` metadata of the product's policy wording in force on the policy start date (`service.waiting_terms`). An incident inside the window is settled by the `cause` the model reads from the documents: `ILLNESS` (backed by a document or the claim) makes the check a blocking failure, so the review is `REJECT`; `ACCIDENT` (backed by a document) passes; `UNKNOWN`, or demo mode, keeps it a warning and an `ACCEPT` becomes `INSUFFICIENT_EVIDENCE`. Without wording metadata the check is skipped, not guessed.
- **Validation** (`review/validation.py`): JSON only; findings without a known evidence id (`DOC-n`, `CLAIM`, `POLICY`, `RULES`, `HISTORY`, `KB-...`) are dropped; currency figures must be in the data, the wording or `extracted_figures` tied to a document; no evidence-backed finding means `INSUFFICIENT_EVIDENCE`; the suggested amount is capped at the claimed amount and the remaining sum insured; emails, phone numbers, long numbers, PAN and UUIDs are redacted. A blocking rule failure forces `REJECT`.
- **Storage and audit:** each run appends a `claim_reviews` row (`COMPLETED` or, after 4 failed attempts, `FAILED` with `error_code`) and a `tool_audit` row (`claim_review`, `REVIEWED` / `REVIEW_FAILED`).
- **Demo mode:** the documents are not read; the review says so and applies only the rule checks (`mode: rules_only`).
- **Bias guard** (`review/fairness.py`, FR-AI-14): text about personal traits is removed, a `HISTORY`-only finding cannot count against the claim, and `REJECT` without a contradicting finding becomes `INSUFFICIENT_EVIDENCE`. The description arrives PII-redacted with `description_flags`.
- **One-off:** `docker compose exec ai-agent-worker flask claim-review run <claim_id>`.

## AI KYC check (FR-AI-16, ADR-23)

Advisory `VERIFY`, `REJECT` or `INSUFFICIENT_EVIDENCE` for the KYC administrator; the admin decides in customer-service.

- **Trigger:** the same worker consumes `kyc.document_uploaded`, debounced per customer in `kyc_review_requests` (`KYC_REVIEW_DEBOUNCE_SECONDS`, 20). Customers already `VERIFIED` are skipped.
- **Inputs:** customer-service's KYC bundle (name, date of birth, address, document list with masked numbers) and document bytes (SERVICE token), plus approved KYC guidelines from the knowledge base (STAFF, GENERAL; demo: `knowledge/demo/kyc-guidelines.md`).
- **Rules and overrides** (`review/kyc.py`): identity document present (FAIL blocks `VERIFY`), number entered, 18+, address present; the model's per-document reading becomes a `DOC_MATCH_DOC-n` check (type, name, date of birth, last 4 of the number, expiry, editing signs, legibility). `VERIFY` needs one passing identity document and no FAIL; `REJECT` needs a cited contradiction or concern. Only the last 4 characters of a number are kept.
- **Storage:** append-only `kyc_reviews` (migration 0005) and `tool_audit` (`kyc_review`). One-off: `flask claim-review kyc <customer_id>`.

## Demo mode

`LLM_PROVIDER=demo` (default), or `azure_foundry` with any Foundry setting missing, selects `DemoProvider`: a deterministic regex/keyword router with slot extraction (line, lakh/crore/₹ amounts, term, age, smoker, dates) that drives the **same** tools and harness, with no network. `/api/agent/info` reports `mode: "demo"`. It handles products, quotes (asks for age/smoker when the quote service needs them), comparison, premium explanation, applying for the last quote, policies, payments, profile, claim status, filing a claim (asks for missing slots), and refuses cancel/approve/payment requests.

## Environment variables

`DATABASE_URL`, `JWKS_URL`, `JWT_ISSUER`, `JWT_AUDIENCE`, `GATEWAY_URL` (default `http://api-gateway`), `LLM_PROVIDER` (`demo`|`azure_foundry`, default `demo`), `AZURE_FOUNDRY_ENDPOINT` (`https://<resource>.services.ai.azure.com`; `/openai/v1` is appended, HTTPS only), `AZURE_FOUNDRY_API_KEY`, `AZURE_FOUNDRY_CHAT_DEPLOYMENT` (e.g. `gpt-5-nano`), `AGENT_RATE_PER_MIN` (20), `AGENT_RATE_PER_DAY` (200), `AGENT_CONFIRM_TTL_SECONDS` (300), `AGENT_MAX_TOOL_STEPS` (6), `AGENT_CONVERSATION_TOKEN_BUDGET` (6000), `RAG_EMBEDDING_PROVIDER` (`none`|`azure_foundry`, default `none`), `AZURE_FOUNDRY_EMBEDDING_DEPLOYMENT`, `RAG_TOP_K` (4), `RAG_MIN_SIMILARITY` (0.35), `RAG_MAX_CANDIDATES` (5000), `RAG_CHUNK_CHARS` (1200), `RAG_CHUNK_OVERLAP_CHARS` (150), plus shared `APP_ENV`, `LOG_LEVEL`, `HTTP_CONNECT_TIMEOUT` (2), `HTTP_READ_TIMEOUT` (8 here), `ENABLE_API_DOCS`. The chat API has no `SERVICE_CLIENT_*` and no RabbitMQ. `ai-agent-worker` adds `SERVICE_CLIENT_ID=ai-agent`, `SERVICE_CLIENT_SECRET` (from `AI_AGENT_SERVICE_CLIENT_SECRET`), `RABBITMQ_URL`, `CLAIMS_SERVICE_URL` (`http://claims-service:5005`), `CLAIM_REVIEW_DEBOUNCE_SECONDS` (30), `CLAIM_REVIEW_MAX_ATTEMPTS` (4), `CLAIM_REVIEW_POLL_SECONDS` (2), `CUSTOMER_SERVICE_URL` (`http://customer-service:5002`), `KYC_REVIEW_DEBOUNCE_SECONDS` (20).

## Run and test

```bash
# from the repo root, with the test Postgres on localhost:55432
.venv/Scripts/python -m pip install -r ai-agent/requirements-dev.txt
cd ai-agent && ../.venv/Scripts/python -m pytest -q --cov          # unit + integration (DB agent_test), coverage gate 80% on harness/ and tools/
cd .. && .venv/Scripts/python -m ruff check ai-agent && .venv/Scripts/python -m ruff format ai-agent
docker build -f ai-agent/Dockerfile -t insureflow/ai-agent:dev .
```

Tests never touch the network: the gateway is mocked with `responses`, the model with a scripted fake or the demo provider.

## Dependencies

- `jsonschema` - validates tool arguments against each tool's JSON schema (FR-AI-07).
- `gunicorn` - production WSGI server (gthread workers for SSE).
- `openai` (>=3,<4) - official SDK, pointed at the Azure AI Foundry `/openai/v1` route for `AzureFoundryProvider` and the Foundry embedder; lazily imported, only needed with `LLM_PROVIDER=azure_foundry` or `RAG_EMBEDDING_PROVIDER=azure_foundry`. (The `anthropic` SDK was removed with the Anthropic provider, ADR-20.)
- Flask, SQLAlchemy, PyJWT, requests, pybreaker come from `insureflow-common`.
- Knowledge retrieval adds **no** dependency. Full-text search is built into PostgreSQL 16, vectors use the standard library (`array`, `math.sumprod`), and embeddings reuse the `openai` SDK above.
