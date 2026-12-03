# claims-service

Owns **claims, claim documents and claim history** (REQUIREMENTS §3.5, ARCHITECTURE §3.5). It checks eligibility synchronously against policy-service, enforces the claim state machine, and hands approved claims to billing through the `claim.approved` event. It never moves money.

- Port: `5005` · Database: `claims_db` (role `claims_svc`) · Test DB: `claims_test`
- Layout and patterns follow `services/identity-service` (skill.md §7.1).

## State machine (ARCHITECTURE §6, FR-CLM-03)

```
SUBMITTED --admin--> UNDER_REVIEW --admin--> APPROVED --payout.succeeded--> SETTLED
                                  \--admin--> REJECTED
```

- Implemented as an explicit transition table in `app/domain/claim_state.py`. Any other pair (including self-loops, and an admin trying to set `SETTLED`) returns **409 `INVALID_TRANSITION`**.
- `APPROVED` needs `approved_amount` (400 if missing), `approved_amount <= claimed_amount` (422 `APPROVED_AMOUNT_EXCEEDS_CLAIMED`) and `<=` the policy's remaining sum insured (422 `EXCEEDS_REMAINING_SUM_INSURED`). `REJECTED` needs a `comment` (400).
- Every change appends a `claim_history` row (append-only, enforced by a DB trigger), an `audit_log` row and a `claim.status_changed` outbox event, in one transaction. `APPROVED` also writes `claim.approved`.
- `claims.version` is an optimistic-lock column. A stale write returns 409 `CONCURRENT_MODIFICATION`.

## Endpoints

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/api/claims` | CLIENT | `{policy_id, claim_type, incident_date, description (10-2000 chars), claimed_amount: Money}`. Calls policy-service `GET /internal/policies/{id}`. 201 + `Location`, with `claim_number` `CLM-YYYY-NNNNNN`. 404 `POLICY_NOT_FOUND` (unknown or not the caller's), 422 `CLAIM_NOT_ELIGIBLE` with `details` (not ACTIVE, incident outside coverage or in the future, amount > sum insured minus approved amounts on the policy), 503 `DEPENDENCY_UNAVAILABLE` when policy-service is unreachable (fail closed). |
| GET | `/api/claims?status=&from=&to=&policy_id=&page=&per_page=` | ADMIN | `from`/`to` filter on the submission date (`YYYY-MM-DD`). |
| GET | `/api/claims/customer/{customer_id}?status=&page=&per_page=` | CLIENT (own), ADMIN | Another customer's id gives 404. |
| GET | `/api/claims/{id}` | CLIENT (own), ADMIN | Includes `history` and `documents`. Another customer's claim gives 404. |
| PATCH | `/api/claims/{id}` | CLIENT (own) | `{description?, claimed_amount?}` while `SUBMITTED` (else 409 `CLAIM_NOT_EDITABLE`). A new amount is re-checked against policy-service. |
| PUT | `/api/claims/{id}/status` | ADMIN | `{status, comment?, approved_amount?: Money}`. See the state machine. |
| POST | `/api/claims/{id}/documents` | CLIENT (own) | multipart: `file` (PDF/PNG/JPEG by magic bytes, max 5 MB) + optional `document_type` (`MEDICAL_BILL`, `DISCHARGE_SUMMARY`, `PRESCRIPTION`, `POLICE_REPORT`, `PHOTO`, `INVOICE`, `OTHER`). 413/415/400; 422 `DOCUMENT_LIMIT_REACHED` after 10; 409 `CLAIM_CLOSED` on REJECTED/SETTLED claims. Stored under a random key. |
| GET | `/api/claims/{id}/documents` | CLIENT (own), ADMIN | Metadata only (no storage key). |
| GET | `/api/claims/{id}/insights` | ADMIN | FR-CLM-10: `{timeline, signals, text_flags, note}`: policy period, policy day of the incident, report delay, claims and approved amount on the policy, and risk signals (`EARLY_CLAIM`, `LATE_REPORT`, `NEAR_LIMIT`, `FREQUENT_CLAIMS`, `REPEATED_AMOUNT`, `DUPLICATE_DOCUMENT` by SHA-256, `INSTRUCTION_LIKE_TEXT`, `PERSONAL_DATA_IN_TEXT`). Not sent to the AI review. |
| GET | `/api/claims/{id}/documents/{doc_id}` | CLIENT (own), ADMIN | The file as an attachment (`Cache-Control: private, no-store`, `nosniff`). Another customer's claim or an unknown document gives 404. |
| GET | `/internal/claims/{id}/review-bundle` | SERVICE `ai-agent` only | Claim, policy coverage, recomputed eligibility problems, document metadata, minimized claim history; no customer identity (FR-AI-13, ADR-22). 403 for any other service, 503 when policy-service is down. |
| GET | `/internal/claims/{id}/documents/{doc_id}/content` | SERVICE `ai-agent` only | Raw document bytes as an attachment, for the AI claim reviewer. |
| GET | `/api/admin/claims/stats` | ADMIN | `{claims_total, by_status{SUBMITTED,UNDER_REVIEW,APPROVED,REJECTED,SETTLED}, pending_review, total_claimed: Money, total_approved: Money, approval_rate}`. `approval_rate` = (APPROVED+SETTLED) / (APPROVED+SETTLED+REJECTED), or `null` when nothing is decided. |
| GET | `/api/admin/claims/audit?action=&resource_id=&page=&per_page=` | ADMIN | Page of `audit_log` rows. |
| GET | `/health/live`, `/health/ready`, `/metrics`, `/openapi.json`, `/docs` | public | `/metrics` and `/health` are blocked at the gateway |

`AGENT` tokens get 403 on every endpoint in v1 (agent assignment checks via customer-service are not wired yet).

## Events

| Direction | Routing key | Payload |
|---|---|---|
| produces | `claim.approved` | `{claim_id, claim_number, policy_id, customer_id, approved_amount: Money}` |
| produces | `claim.status_changed` | `{claim_id, customer_id, from_status, to_status}` |
| produces | `claim.submitted` | `{claim_id, claim_number, policy_id}` (AI claim review, ADR-22) |
| produces | `claim.updated` | `{claim_id, claim_number, changed}` when the client edits a SUBMITTED claim |
| produces | `claim.document_uploaded` | `{claim_id, document_id, document_type}` |
| consumes (`claims-service.events`) | `payout.succeeded` | `APPROVED -> SETTLED`, exactly once per `event_id` via `processed_events`. Unknown or non-APPROVED claims are logged and ignored. |

Worker (outbox relay + consumer): `flask --app wsgi worker` (needs `RABBITMQ_URL`).

## Configuration

| Env var | Required | Default |
|---|---|---|
| `DATABASE_URL` | yes | none |
| `JWKS_URL` (or `JWT_PUBLIC_KEY`) | yes | none |
| `JWT_ISSUER` / `JWT_AUDIENCE` | | `insureflow-identity` / `insureflow-api` |
| `SERVICE_CLIENT_SECRET` | yes | none (client id is always `claims-service`) |
| `IDENTITY_SERVICE_URL` | | `http://identity-service:5001` (service-token issuance) |
| `POLICY_SERVICE_URL` | yes | `http://policy-service:5003` |
| `HTTP_CONNECT_TIMEOUT` / `HTTP_READ_TIMEOUT` | | `2` / `5` |
| `RABBITMQ_URL` / `EVENT_EXCHANGE` | worker only | none / `insureflow.events` |
| `STORAGE_BACKEND` | | `local` (or `azure_blob`) |
| `STORAGE_LOCAL_ROOT` | | `/data/uploads` (the image creates it writable for the `app` user; mount a volume here) |
| `STORAGE_CONTAINER` / `AZURE_STORAGE_CONNECTION_STRING` or `AZURE_STORAGE_ACCOUNT_URL` | `azure_blob` only | `claim-documents` / none. One of the two credentials is required (fail fast, ADR-20). |
| `MAX_DOCUMENTS_PER_CLAIM` | | `10` |
| `APP_ENV`, `LOG_LEVEL`, `ENABLE_API_DOCS` | | see skill.md §9 |

## Run and test

```bash
pip install -r requirements-dev.txt
flask --app wsgi db upgrade --directory migrations
gunicorn --bind 0.0.0.0:5005 wsgi:app
flask --app wsgi worker
pytest                    # needs the test Postgres on :55432 (see TESTING.md); policy-service is mocked with `responses`
```

## Dependencies

- `gunicorn`: production WSGI server.
- Everything else comes from `insureflow-common` (Flask, flask-smorest, SQLAlchemy, psycopg, PyJWT, requests, pybreaker, pika).
