# Cross-Service Contracts (binding)

This file is the single source of truth for everything that crosses a service boundary: internal endpoints, event payloads, ports, env var names and gateway routes. It extends ARCHITECTURE.md §3–4 and skill.md §5. Changing anything here is a **cross-cutting change** (skill.md §15).

## 1. Ports, databases, env var names

| Component | Port | DB (prod/dev) | Test DB | Peer URL env var used by others |
|---|---|---|---|---|
| identity-service | 5001 | identity_db / identity_svc | identity_test | `IDENTITY_SERVICE_URL` |
| customer-service | 5002 | customer_db / customer_svc | customer_test | `CUSTOMER_SERVICE_URL` |
| policy-service | 5003 | policy_db / policy_svc | policy_test | `POLICY_SERVICE_URL` |
| quote-service | 5004 | quote_db / quote_svc | quote_test | `QUOTE_SERVICE_URL` |
| claims-service | 5005 | claims_db / claims_svc | claims_test | `CLAIMS_SERVICE_URL` |
| billing-service | 5006 | billing_db / billing_svc | billing_test | `BILLING_SERVICE_URL` |
| ai-agent | 5007 | agent_db / agent_svc | agent_test | `GATEWAY_URL` (agent → gateway) |
| api-gateway | 8080 (host) / 80 (container) | none | none | none |

Every service reads `DATABASE_URL`, `JWKS_URL` (= `http://identity-service:5001/api/auth/.well-known/jwks.json`), `JWT_ISSUER`, `JWT_AUDIENCE`, `SERVICE_CLIENT_SECRET`, `RABBITMQ_URL` (event producers/consumers), and the peer URLs it needs. The service's `SERVICE_CLIENT_ID` is its own name (for example `claims-service`).

Identity reads `SERVICE_CLIENTS`, a comma-separated list of `client_id=secret` pairs, for example `policy-service=…,claims-service=…`.

Test Postgres: `docker run -d --name insureflow-testdb -e POSTGRES_PASSWORD=postgres -p 55432:5432 postgres:16-alpine`. It is overridable with `TEST_DATABASE_URL`.

## 2. Common JSON shapes

- **Money:** `{"amount": <int paise>, "currency": "INR"}`
- **Page:** `{"items": [...], "page": 1, "per_page": 20, "total": 0, "pages": 0}`
- **Error:** see skill.md §5.4

## 3. Internal endpoints (SERVICE token only, under `/internal/*`)

### Identity
- `POST /internal/auth/token` `{client_id, client_secret}` → 200 `{access_token, token_type: "Bearer", expires_in}` · 401 `INVALID_CLIENT`
- `GET /internal/users/{user_id}` → 200 `{id, email, full_name, phone, role, is_active}` · 404

### Customer
- `GET /internal/customers/{customer_id}/summary` → 200
  ```json
  {"id": "uuid", "full_name": "str", "email": "str", "kyc_status": "NOT_STARTED|PENDING|VERIFIED|REJECTED",
   "date_of_birth": "YYYY-MM-DD", "age": 34, "gender": "MALE|FEMALE|OTHER", "smoker": false,
   "annual_income_band": "BELOW_5L|5L_10L|10L_25L|ABOVE_25L", "occupation": "str|null",
   "assigned_agent_id": "uuid|null"}
  ```
  · 404 when there is no profile. **Agent ownership checks in every service** use `assigned_agent_id == jwt.sub`.

### Policy
- `GET /internal/products/{code}` → 200 Product (below) · 404
- `GET /internal/policies/{policy_id}` → 200
  ```json
  {"id": "uuid", "policy_number": "IF-HEALTH-2026-000123|null", "customer_id": "uuid",
   "product_code": "HEALTH_SILVER", "product_line": "LIFE|HEALTH|MOTOR|TRAVEL",
   "status": "PENDING_REVIEW|PENDING_PAYMENT|ACTIVE|EXPIRED|CANCELLED|REJECTED",
   "sum_insured": Money, "premium": Money, "term_years": 1,
   "start_date": "YYYY-MM-DD|null", "end_date": "YYYY-MM-DD|null", "quote_id": "uuid"}
  ```
  · 404

**Product** (public `GET /api/products/{id}` and internal by code):
```json
{"id": "uuid", "code": "HEALTH_SILVER", "name": "str", "line": "HEALTH", "description": "str",
 "min_sum_insured": Money, "max_sum_insured": Money, "term_options_years": [1, 2, 3],
 "min_entry_age": 18, "max_entry_age": 65, "features": ["str"], "exclusions": ["str"], "is_active": true}
```

### Claims (ADR-22: only the `ai-agent` service identity; any other SERVICE token gets 403)
- `GET /internal/claims/{claim_id}/review-bundle` → 200
  ```json
  {"claim": {"id": "uuid", "claim_number": "CLM-2026-000001", "claim_type": "HOSPITALIZATION", "incident_date": "YYYY-MM-DD",
             "description": "str", "claimed_amount": Money, "status": "SUBMITTED", "submitted_on": "YYYY-MM-DD", "version": 1},
   "policy": {"product_code": "HEALTH_SILVER", "product_line": "HEALTH", "status": "ACTIVE", "start_date": "YYYY-MM-DD",
              "end_date": "YYYY-MM-DD", "sum_insured": Money, "remaining_sum_insured": Money} | null,
   "eligibility_problems": [{"field": "incident_date", "issue": "str"}],
   "documents": [{"id": "uuid", "document_type": "MEDICAL_BILL", "mime_type": "application/pdf", "size_bytes": 1234, "uploaded_on": "YYYY-MM-DD"}],
   "previous_claims": {"count": 2, "by_status": {"SETTLED": 1}, "recent": [{"same_policy": true, "claim_type": "str",
      "incident_date": "YYYY-MM-DD", "status": "str", "claimed_amount": Money, "approved_amount": Money|null, "submitted_on": "YYYY-MM-DD"}]}}
  ```
  No customer id, name, contact, KYC data, filenames or storage keys. Eligibility is recomputed against the live policy; 503 when policy-service is unavailable · 404
- `GET /internal/claims/{claim_id}/documents/{document_id}/content` → 200 raw bytes (`Content-Type` = stored MIME, `Content-Disposition: attachment`) · 404

### Quote
- `GET /internal/quotes/{quote_id}` → 200
  ```json
  {"id": "uuid", "customer_id": "uuid", "product_code": "str", "product_line": "HEALTH",
   "sum_insured": Money, "term_years": 1, "premium": Money,
   "breakdown": [{"factor": "base_rate", "label": "str", "value": "str", "effect": "x1.25"}],
   "decision": "ELIGIBLE|REFER|DECLINE", "decision_reasons": ["SUM_INSURED_ABOVE_AUTO_LIMIT"],
   "status": "OPEN|ACCEPTED|CONVERTED|EXPIRED|WITHDRAWN", "valid_until": "ISO-8601",
   "risk_inputs": {}, "rule_version": 1}
  ```
- `POST /internal/quotes/{quote_id}/convert` `{policy_id}` → 200 (idempotent when the policy_id is the same) · 409 when it is not `ACCEPTED`

## 4. Events (exchange `insureflow.events`, topic; envelope in ARCHITECTURE.md §4.2)

| Routing key | Producer | `data` payload | Consumer queue(s) |
|---|---|---|---|
| `payment.succeeded` | billing | `{payment_id, policy_id, customer_id, amount: Money, invoice_id, paid_at}` | `policy-service.events` |
| `payment.failed` | billing | `{payment_id, policy_id, customer_id, reason}` | `policy-service.events` |
| `payment.refunded` | billing | `{payment_id, refund_id, policy_id, customer_id, amount: Money}` | `policy-service.events` |
| `policy.activated` | policy | `{policy_id, policy_number, customer_id, product_line, sum_insured: Money, start_date, end_date}` | none (future) |
| `policy.cancel_requested` | policy | `{policy_id, customer_id, refund_amount: Money, reason}` | `billing-service.events` |
| `policy.cancelled` / `policy.expired` | policy | `{policy_id, customer_id}` | none (future) |
| `claim.approved` | claims | `{claim_id, claim_number, policy_id, customer_id, approved_amount: Money}` | `billing-service.events` |
| `claim.status_changed` | claims | `{claim_id, customer_id, from_status, to_status}` | none (future) |
| `claim.submitted` | claims | `{claim_id, claim_number, policy_id}` | `ai-agent.events` (ADR-22) |
| `claim.updated` | claims | `{claim_id, claim_number, changed: ["claimed_amount", "description"]}` | `ai-agent.events` |
| `claim.document_uploaded` | claims | `{claim_id, document_id, document_type}` | `ai-agent.events` |
| `kyc.document_uploaded` | customer | `{customer_id, document_id, doc_type}` (no identity data) | `ai-agent.events` (ADR-23) |
| `payout.succeeded` | billing | `{payout_id, claim_id, amount: Money, paid_at}` | `claims-service.events` |

Each producer/consumer service runs a **worker** process (`flask --app wsgi worker`). It runs the outbox relay and the consumer, using `insureflow_common.events.run_worker`.

## 5. Admin endpoints (ADMIN only; composed by the admin dashboard)

Every domain service exposes:
- `GET /api/admin/<area>/stats`: service-specific KPIs (shape documented in the service README)
- `GET /api/admin/<area>/audit?action=&resource_id=&page=&per_page=`: page of audit_log rows

`<area>`: `identity`, `customers`, `policies`, `quotes`, `claims`, `billing`.

Business configuration (FR-ADM-03): `GET/PUT /api/admin/policies/config` (`free_look_days`, `renewal_window_days`, `grace_days`, `cancellation_admin_fee`), `GET/PUT /api/admin/billing/config` (`tax_rate_bps`), and quote pricing rules via `/api/pricing-rules`.

## 6. Gateway routing

| Path prefix | Upstream |
|---|---|
| `/api/auth/`, `/api/users`, `/api/admin/identity/` | identity-service:5001 |
| `/api/customers`, `/api/admin/customers/` | customer-service:5002 |
| `/api/products`, `/api/policies`, `/api/admin/policies/` | policy-service:5003 |
| `/api/quotes`, `/api/pricing-rules`, `/api/admin/quotes/` | quote-service:5004 |
| `/api/claims`, `/api/admin/claims/` | claims-service:5005 |
| `/api/payments`, `/api/invoices`, `/api/admin/billing/` | billing-service:5006 |
| `/api/agent/` | ai-agent:5007 (SSE: `proxy_buffering off`, read timeout 120s) |
| `/internal/`, `/metrics`, `/health` | **404 at the gateway** (`/healthz` is the gateway's own health) |
| `/` | frontend static build (SPA fallback to index.html) |

## 7. Simulated payment tokens (FR-BIL-02)

`tok_success` approves (brand VISA, last4 4242). `tok_declined` gives 402 `PAYMENT_DECLINED`. `tok_insufficient_funds` gives 402. `tok_timeout` leaves the payment `PENDING` and returns 202. The frontend simulator converts a test card into a token client-side: `4242…` becomes success, `4000 0000 0000 0002` becomes declined, `4000 0000 0000 9995` becomes insufficient funds. Only the token, brand and last4 are sent to the backend.
