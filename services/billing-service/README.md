# billing-service

Owns **payments, invoices, refunds, payouts and idempotency keys** (REQUIREMENTS §3.6, ARCHITECTURE §3.6, §5.5). It never changes policy or claim status directly: it emits events through the transactional outbox instead.

> **Payments are SIMULATED.** `app/domain/gateway.py` is an in-process fake gateway driven by test tokens (docs/CONTRACTS.md §7). No money moves, and no card number or CVV ever reaches this service (only token, brand, last4).

- Port: `5006` · Database: `billing_db` (role `billing_svc`) · Test DB: `billing_test`
- Money is always `{"amount": <int paise>, "currency": "INR"}`.

## Endpoints

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/api/payments` `{policy_id, payment_token, brand?, last4?}` | CLIENT (own policy) | **Requires `Idempotency-Key: <uuid>`** (400 `IDEMPOTENCY_KEY_REQUIRED` / `INVALID_IDEMPOTENCY_KEY`). Calls policy-service `GET /internal/policies/{id}`: not found or not owned → 404 `POLICY_NOT_FOUND`; not `PENDING_PAYMENT` → 409 `POLICY_NOT_PAYABLE`; already paid → 409 `POLICY_ALREADY_PAID`; policy-service down → 503. Amount = premium + GST. `tok_success` → 201 payment (`SUCCEEDED`, `invoice_id`, `Location`); `tok_declined` / `tok_insufficient_funds` → 402 `PAYMENT_DECLINED` (details carry `payment_id` and `reason`); `tok_timeout` → 202 payment `PENDING`. Same key + same body → stored response replayed (201 becomes 200, header `Idempotent-Replayed: true`; a stored 402 is replayed as 402). Same key + different body → 409 `IDEMPOTENCY_KEY_REUSED`. |
| GET | `/api/payments?status=&type=&from=&to=&page=&per_page=` | ADMIN | `type` = `PREMIUM`/`PAYOUT`; `from`/`to` are `YYYY-MM-DD` on `created_at` (inclusive). |
| GET | `/api/payments/{id}` | CLIENT (own), ADMIN | others' → 404 `PAYMENT_NOT_FOUND` |
| GET | `/api/payments/customer/{customer_id}?page=&per_page=` | CLIENT (own), ADMIN | others' → 404. AGENT → 403 in v1. |
| POST | `/api/payments/{id}/refund` `{amount: Money, reason}` | ADMIN | **Requires `Idempotency-Key`.** Only `SUCCEEDED`/`PARTIALLY_REFUNDED` premium payments (else 409 `PAYMENT_NOT_REFUNDABLE`); amount ≤ remaining (else 422 `REFUND_EXCEEDS_BALANCE`). 201 `{id, payment_id, amount, reason, created_by, created_at, payment}`. |
| GET | `/api/invoices/{id}` | CLIENT (own), ADMIN | JSON; `Accept: text/html` returns a printable HTML view. Lines: `PREMIUM`, `GST @ 18.00%`, `TOTAL`. Number `INV-<YEAR>-<6-digit seq>`. |
| GET | `/api/admin/billing/stats` | ADMIN | `{total_collected, total_refunded, total_payouts, net_revenue, revenue_last_30_days (Money), payments_by_status, payments_by_type, refunds_count}` |
| GET | `/api/admin/billing/audit?action=&resource_id=&page=&per_page=` | ADMIN | |
| GET / PUT | `/api/admin/billing/config` `{tax_rate_bps}` | ADMIN | default 1800 (GST 18%), range 0–10000 |
| GET | `/health/live`, `/health/ready`, `/metrics`, `/openapi.json`, `/docs` | public | `/metrics` and `/health` are blocked at the gateway |

Payment statuses: `PENDING → SUCCEEDED | FAILED`, `SUCCEEDED → PARTIALLY_REFUNDED | REFUNDED`. Payouts are rows with `type = PAYOUT`.

**Tax:** `tax = (premium × tax_rate_bps + 5000) // 10000`, integer paise, rounded half-up (`app/domain/billing.py`).

**Idempotency hash:** SHA-256 of the endpoint scope (`POST /api/payments` or `POST /api/payments/{id}/refund`) plus the canonical JSON body, stored per `(user, key)` in `idempotency_keys`. Errors that happen before a charge (400/404/409/503) are not stored, so the same key can be retried.

## Events

| Direction | Routing key | Payload |
|---|---|---|
| produces (outbox) | `payment.succeeded` | `{payment_id, policy_id, customer_id, amount, invoice_id, paid_at}`; `amount` is the total charged (premium + GST) |
| produces | `payment.failed` | `{payment_id, policy_id, customer_id, reason}` (`CARD_DECLINED`, `INSUFFICIENT_FUNDS`, `INVALID_TOKEN`) |
| produces | `payment.refunded` | `{payment_id, refund_id, policy_id, customer_id, amount}` |
| produces | `payout.succeeded` | `{payout_id, claim_id, amount, paid_at}` |
| consumes (`billing-service.events`) | `claim.approved` | creates one simulated `PAYOUT` (`SUCCEEDED`), deduplicated by `event_id` (`processed_events`) and by `claim_id` |

`policy.cancel_requested` is not consumed yet (not in v1 scope).

Worker (outbox relay + consumer): `flask --app wsgi worker` (needs `RABBITMQ_URL`).

## Configuration

| Env var | Required | Default |
|---|---|---|
| `DATABASE_URL` | yes | none |
| `JWKS_URL` (or `JWT_PUBLIC_KEY`) | yes | none |
| `JWT_ISSUER` / `JWT_AUDIENCE` | | `insureflow-identity` / `insureflow-api` |
| `POLICY_SERVICE_URL` | | `http://policy-service:5003` |
| `IDENTITY_SERVICE_URL` | | `http://identity-service:5001` (service-token issuance) |
| `SERVICE_CLIENT_SECRET` | yes (in prod) | client id is always `billing-service` |
| `HTTP_CONNECT_TIMEOUT` / `HTTP_READ_TIMEOUT` | | `2` / `5` |
| `RABBITMQ_URL` | worker only | none |
| `EVENT_EXCHANGE` | | `insureflow.events` |
| `APP_ENV`, `LOG_LEVEL`, `ENABLE_API_DOCS` | | see skill.md §9 |

## Run and test

```bash
pip install -r requirements-dev.txt
flask --app wsgi db upgrade --directory migrations
gunicorn --bind 0.0.0.0:5006 wsgi:app
flask --app wsgi worker
pytest                    # needs the test Postgres on :55432 (see TESTING.md)
```

## Dependencies

- `gunicorn`: production WSGI server. Everything else (Flask, SQLAlchemy, pika, …) comes from `insureflow-common`.
