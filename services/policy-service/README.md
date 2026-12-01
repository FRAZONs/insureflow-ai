# policy-service

Owns **products and policies** (REQUIREMENTS §3.3). It seeds the product catalogue (4 lines) in migration `0002`, turns an accepted quote into a policy, and activates the policy when billing reports `payment.succeeded`.

- Port: `5003` · Database: `policy_db` (role `policy_svc`)

## Endpoints

| Method | Path | Access | Notes |
|---|---|---|---|
| GET | `/api/products?line=&active=`, `/api/products/{id}` | public | |
| POST / PUT / PATCH | `/api/products[/{id}]` | ADMIN | |
| GET | `/internal/products/{code}` | SERVICE | |
| POST | `/api/policies` `{quote_id}` | CLIENT | Needs an ACCEPTED quote and VERIFIED KYC. 503 if quote/customer service is down (fail closed). |
| GET | `/api/policies?status=&line=`, `/api/policies/{id}` | CLIENT (own), ADMIN | Other customers' policies return 404. |
| PUT | `/api/policies/{id}` `{decision, reason}` | ADMIN | Decides a `PENDING_REVIEW` policy. |
| POST | `/api/policies/{id}/cancel` `{reason}` | CLIENT (own), ADMIN | |
| GET | `/internal/policies/{id}` | SERVICE | |
| GET | `/api/admin/policies/stats`, `/api/admin/policies/audit` | ADMIN | |

## Events

Worker: `flask --app wsgi worker`. Consumes `payment.succeeded` (policy becomes ACTIVE, gets a policy number and dates) and `payment.failed` on queue `policy-service.events`. Produces `policy.activated` and `policy.cancelled` through the outbox.

## Configuration

`DATABASE_URL`, `JWKS_URL`, `JWT_ISSUER`, `JWT_AUDIENCE`, `SERVICE_CLIENT_SECRET`, `QUOTE_SERVICE_URL`, `CUSTOMER_SERVICE_URL`, `RABBITMQ_URL` (worker).

## Run and test

```bash
pip install -r requirements-dev.txt
pytest        # needs the test Postgres on :55432 (see TESTING.md)
```

## Dependencies

Only the shared library and the stack in skill.md §4.
