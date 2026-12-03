# customer-service

Owns **customer profiles, addresses, KYC documents/status and agent assignment** (REQUIREMENTS §3.2). A profile's `id` is the identity user id (JWT `sub`) of the CLIENT who owns it.

- Port: `5002` · Database: `customer_db` (role `customer_svc`) · Test DB: `customer_test`
- Layout copied from identity-service (skill.md §7.1).

## Endpoints

Access: own `CLIENT`, assigned `AGENT` (`assigned_agent_id == sub`), any `ADMIN`. A customer the caller may not see returns **404 `CUSTOMER_NOT_FOUND`** for CLIENTs and AGENTs alike (anti-enumeration).

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/api/customers` | CLIENT | Create own profile (id = sub). Body: `full_name, email, phone, date_of_birth, gender (MALE\|FEMALE\|OTHER), smoker, annual_income_band (BELOW_5L\|5L_10L\|10L_25L\|ABOVE_25L), occupation?, address {line1, line2?, city, state, pincode}`. 201 + `Location`; 409 `CUSTOMER_EXISTS`; 400 when under 18/over 100. `kyc_status` starts `NOT_STARTED`. |
| GET | `/api/customers/me` | CLIENT | Own profile; 404 `CUSTOMER_NOT_FOUND` until created (use it to drive onboarding). |
| GET | `/api/customers?kyc_status=&q=&created_from=&created_to=&page=&per_page=` | ADMIN, AGENT | ADMIN: all; AGENT: assigned only. `q` matches name, email or phone. |
| GET / PUT / PATCH | `/api/customers/{id}` | CLIENT (own), AGENT (assigned), ADMIN | PUT needs every field; PATCH any subset (address fields merge). |
| POST | `/api/customers/{id}/documents` | CLIENT (own), AGENT (assigned) | multipart: `doc_type` (AADHAAR\|PAN\|PASSPORT\|DRIVING_LICENSE\|ADDRESS_PROOF; `DRIVING_LICENCE` accepted as alias), `file`, optional `id_number` (stored masked only, e.g. `XXXX-XXXX-1234`). PDF/PNG/JPEG by magic bytes (415), max 5 MB (413). Sets KYC `PENDING`. 409 `KYC_ALREADY_VERIFIED`. |
| GET | `/api/customers/{id}/documents` | CLIENT, AGENT, ADMIN | `{items: [...]}` |
| GET | `/api/customers/{id}/documents/{doc_id}` | CLIENT, AGENT, ADMIN | File download, `Content-Disposition: attachment`, `nosniff`. |
| PUT | `/api/customers/{id}/kyc` | ADMIN | `{status: VERIFIED\|REJECTED, reason?}`; reason required for REJECTED (400). Only from `PENDING`, else 409 `INVALID_KYC_TRANSITION`. Audit-logged. |
| PUT | `/api/customers/{id}/agent` | ADMIN | `{agent_id: uuid\|null}`. The agent is checked via identity `GET /internal/users/{id}` (must be an active AGENT, else 422 `INVALID_AGENT`; identity down gives 503). |
| GET | `/internal/customers/{id}/summary` | SERVICE | CONTRACTS.md §3 shape, with computed `age`. |
| GET | `/internal/customers/{id}/kyc-bundle` | SERVICE `ai-agent` only | AI KYC check material (ADR-23): name, date of birth, KYC status, address, documents with masked numbers. No gender, contact, income or smoker data. Other services get 403. |
| GET | `/internal/customers/{id}/documents/{doc_id}/content` | SERVICE `ai-agent` only | Raw KYC document bytes as an attachment, for the AI KYC check. |
| GET | `/api/admin/customers/stats` | ADMIN | `{customers_total, by_kyc_status: {NOT_STARTED, PENDING, VERIFIED, REJECTED}, new_last_30_days, unassigned}` |
| GET | `/api/admin/customers/audit?action=&resource_id=&page=&per_page=` | ADMIN | Audit actions: `CUSTOMER_CREATED`, `CUSTOMER_UPDATED`, `KYC_DOCUMENT_UPLOADED`, `KYC_VERIFIED`, `KYC_REJECTED`, `AGENT_ASSIGNED`, `AGENT_UNASSIGNED`. |
| GET | `/health/live`, `/health/ready`, `/metrics`, `/openapi.json`, `/docs` | public | `/metrics` and `/health` are blocked at the gateway |

ID numbers (FR-CUS-04/05) are checked with `insureflow_common.patterns` before masking: Aadhaar 12 digits not starting 0/1 with a valid Verhoeff check digit, PAN `AAAPA9999A` with a valid holder-type 4th letter, passport `A9999999`, driving licence `SS99YYYY9999999`. Phone numbers must be an Indian mobile or `+` international.

Events (ADR-23): uploads write `kyc.document_uploaded` `{customer_id, document_id, doc_type}` to the outbox; the worker `flask worker` (compose `customer-worker`, needs `RABBITMQ_URL`) publishes it.

KYC lifecycle (FR-CUS-06): `NOT_STARTED → PENDING → VERIFIED | REJECTED`, `REJECTED → PENDING` on re-upload. Table in `app/domain/rules.py`.

## Configuration

| Env var | Required | Default |
|---|---|---|
| `DATABASE_URL` | yes | none |
| `JWKS_URL` (or `JWT_PUBLIC_KEY`) | yes | `http://identity-service:5001/api/auth/.well-known/jwks.json` in compose |
| `JWT_ISSUER` / `JWT_AUDIENCE` | | `insureflow-identity` / `insureflow-api` |
| `IDENTITY_SERVICE_URL` | | `http://identity-service:5001` (agent checks + SERVICE token) |
| `SERVICE_CLIENT_SECRET` | yes (for agent assignment) | must match `customer-service=<secret>` in identity's `SERVICE_CLIENTS` |
| `HTTP_CONNECT_TIMEOUT` / `HTTP_READ_TIMEOUT` | | `2` / `5` |
| `STORAGE_BACKEND` | | `local` or `azure_blob` (ADR-20). `azure_blob` needs `AZURE_STORAGE_CONNECTION_STRING` (secret) or `AZURE_STORAGE_ACCOUNT_URL` (managed identity) and fails fast at startup without one. The image installs the lib's `azure` extra. |
| `STORAGE_CONTAINER` | | `kyc-documents` (created on first upload if missing; private) |
| `STORAGE_LOCAL_ROOT` | | `/data/uploads` (created and owned by the non-root `app` user in the image; mount a volume there) |
| `APP_ENV`, `LOG_LEVEL`, `ENABLE_API_DOCS` | | `development`, `INFO`, on outside production |

## Run and test

```bash
pip install -r requirements-dev.txt
flask --app wsgi db upgrade --directory migrations
flask --app wsgi storage-check     # probe the document storage
pytest                             # needs the test Postgres on :55432 (see TESTING.md)
```

Docker (build context = repo root):

```bash
docker build -f services/customer-service/Dockerfile -t insureflow/customer-service:dev .
# compose command: sh -c "flask db upgrade --directory migrations && exec gunicorn --bind 0.0.0.0:5002 ... wsgi:app"
# volume: customer_uploads:/data/uploads
```

## Dependencies

- `gunicorn`: production WSGI server. Everything else comes from `insureflow-common`.
