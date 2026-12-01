# quote-service

Owns **quotes, pricing rules and underwriting decisions** (REQUIREMENTS §3.4). It prices a quote with a deterministic, versioned rule set, makes an `ELIGIBLE` / `REFER` / `DECLINE` decision with reason codes, and keeps the quote lifecycle `OPEN → ACCEPTED → CONVERTED` (or `WITHDRAWN` / `EXPIRED`). It never creates policies; policy-service reads accepted quotes through `/internal`.

- Port: `5004` · Database: `quote_db` (role `quote_svc`) · Test DB: `quote_test`
- Every quote response carries the disclaimer *"Demonstration pricing. Not an actuarial quotation."* (FR-QUO-08).

## Endpoints

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/api/quotes` | CLIENT | `{product_code, sum_insured: Money, term_years, risk_inputs}` → 201 + `Location`. 400 validation / `RISK_INPUT_REQUIRED`, 422 `PRODUCT_NOT_AVAILABLE`, 503 `DEPENDENCY_UNAVAILABLE`. |
| GET | `/api/quotes/{id}` | CLIENT (own), ADMIN | Others' quotes → 404 `QUOTE_NOT_FOUND` |
| GET | `/api/quotes/customer/{customer_id}?status=&page=&per_page=` | CLIENT (own), ADMIN | Page of quotes |
| POST | `/api/quotes/{id}/accept` | CLIENT (own) | `OPEN` → `ACCEPTED`. 409 `INVALID_QUOTE_STATUS`, 422 `QUOTE_DECLINED` / `QUOTE_EXPIRED` |
| DELETE | `/api/quotes/{id}` | CLIENT (own) | Withdraw: `OPEN` → `WITHDRAWN`, returns 200 with the quote. 409 otherwise |
| POST | `/api/quotes/compare` | any user | `{product_codes[2..4], sum_insured, term_years, risk_inputs}` → `{options[], risk_inputs, rule_version, profile_unverified, disclaimer}`. Nothing is stored. |
| GET | `/api/pricing-rules` | ADMIN | The v1 rule set (factors as decimal strings) |
| GET | `/api/admin/quotes/stats` | ADMIN | `{quotes_total, by_status, by_decision, profile_unverified, quotes_last_30_days, conversion_rate}` (`conversion_rate` = CONVERTED / all quotes) |
| GET | `/api/admin/quotes/audit?action=&resource_id=&page=&per_page=` | ADMIN | Audit page |
| GET | `/internal/quotes/{id}` | SERVICE | docs/CONTRACTS.md §3 shape |
| POST | `/internal/quotes/{id}/convert` | SERVICE | `{policy_id}` → `CONVERTED`. Same policy_id replays 200; 409 `QUOTE_NOT_ACCEPTED` / `QUOTE_ALREADY_CONVERTED` |
| GET | `/health/live`, `/health/ready`, `/metrics`, `/openapi.json`, `/docs` | public | |

AGENT access to quotes is not implemented in v1: AGENT tokens get 403 (except `compare`).

### Example

```http
POST /api/quotes
{"product_code": "HEALTH_SILVER", "sum_insured": {"amount": 50000000, "currency": "INR"},
 "term_years": 1, "risk_inputs": {"smoker": false}}
```

```json
201 Created
{"id": "…", "customer_id": "<jwt sub>", "product_code": "HEALTH_SILVER", "product_line": "HEALTH",
 "sum_insured": {"amount": 50000000, "currency": "INR"}, "term_years": 1,
 "premium": {"amount": 750000, "currency": "INR"},
 "breakdown": [
   {"factor": "base_rate", "label": "Base rate for HEALTH per 1,000 INR sum insured per year, x 1 year(s)", "value": "15.00 INR", "effect": "=7500.00 INR"},
   {"factor": "age_band", "label": "Age band 26-35", "value": "30", "effect": "x1.00"},
   {"factor": "smoker", "label": "Non-smoker", "value": "false", "effect": "x1.00"},
   {"factor": "term_discount", "label": "Single-year term", "value": "1 year(s)", "effect": "x1.00"},
   {"factor": "total", "label": "Total premium, rounded half-up to the nearest rupee", "value": "7500.00 INR", "effect": "=7500.00 INR"}],
 "decision": "ELIGIBLE", "decision_reasons": [], "status": "OPEN", "valid_until": "2026-12-31T10:00:00Z",
 "risk_inputs": {"date_of_birth": "1996-01-01", "age": 30, "smoker": false, "gender": "FEMALE"},
 "rule_version": 1, "profile_unverified": false, "policy_id": null, "accepted_at": null,
 "created_at": "…", "updated_at": "…", "disclaimer": "Demonstration pricing. Not an actuarial quotation."}
```

## Pricing rule set v1 (`app/domain/pricing.py`)

`premium = sum_insured / ₹1,000 × base_rate[line] × term_years × age_factor × smoker_factor × term_discount × line extras`, computed with `Decimal` from integer paise and rounded half-up to the nearest rupee. Base rates (per ₹1,000 per year): LIFE ₹1.50, HEALTH ₹15, MOTOR ₹20, TRAVEL ₹3. Age bands apply to LIFE/HEALTH/TRAVEL; smoker loading to LIFE (×1.50) and HEALTH (×1.30); term discount 1y ×1.00 … 10y+ ×0.85; MOTOR `vehicle_age_years` bands; TRAVEL `trip_days` bands and `destination_region` (`DOMESTIC`, `ASIA`, `EUROPE`, `WORLDWIDE_EXCL_US`, `WORLDWIDE`). `tests/unit/golden/pricing_v1.json` locks the results.

Underwriting (`app/domain/underwriting.py`): `DECLINE` when age is outside the product's entry ages, sum insured outside min/max, or the term is not offered (`AGE_BELOW_MIN_ENTRY_AGE`, `AGE_ABOVE_MAX_ENTRY_AGE`, `SUM_INSURED_BELOW_MIN`, `SUM_INSURED_ABOVE_MAX`, `TERM_NOT_OFFERED`); `REFER` when sum insured > ₹50 lakh (`SUM_INSURED_ABOVE_AUTO_LIMIT`) or a smoker is older than 50 (`SMOKER_OVER_50`); otherwise `ELIGIBLE`.

## Dependencies on other services (ARCHITECTURE §4.1)

| Call | Fallback |
|---|---|
| policy-service `GET /internal/products/{code}` | 5-minute in-memory cache. When the refresh fails, the last cached copy is served; with no cached copy → 503. 404 or inactive → 422 `PRODUCT_NOT_AVAILABLE`. |
| customer-service `GET /internal/customers/{sub}/summary` | Prefills `date_of_birth`, `smoker`, `gender` (request values win). If down or no profile: degrade to the request inputs and set `profile_unverified: true`; if age is still unknown → 400 `RISK_INPUT_REQUIRED`. |

## Configuration

| Env var | Required | Default |
|---|---|---|
| `DATABASE_URL` | yes | none |
| `JWKS_URL` (or `JWT_PUBLIC_KEY`) | yes | none |
| `JWT_ISSUER` / `JWT_AUDIENCE` | | `insureflow-identity` / `insureflow-api` |
| `IDENTITY_SERVICE_URL` | | `http://identity-service:5001` (SERVICE token) |
| `SERVICE_CLIENT_SECRET` | yes (in prod) | client id is `quote-service` |
| `POLICY_SERVICE_URL` | | `http://policy-service:5003` |
| `CUSTOMER_SERVICE_URL` | | `http://customer-service:5002` |
| `HTTP_CONNECT_TIMEOUT` / `HTTP_READ_TIMEOUT` | | `2` / `5` |
| `QUOTE_VALIDITY_DAYS` | | `30` |
| `PRODUCT_CACHE_TTL_SECONDS` | | `300` |
| `APP_ENV`, `LOG_LEVEL`, `ENABLE_API_DOCS` | | see skill.md §9 |

## Run and test

```bash
pip install -r requirements-dev.txt
flask --app wsgi db upgrade --directory migrations
flask --app wsgi expire-quotes      # idempotent expiry job
pytest                              # needs the test Postgres on :55432 (see TESTING.md)
```

## Dependencies

- `gunicorn`: production WSGI server. Everything else comes from `insureflow-common`.
