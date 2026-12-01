# identity-service

Owns **users, credentials, tokens and roles** (REQUIREMENTS §3.1). It issues RS256 access tokens and rotating refresh tokens, and publishes its public key as a JWKS so every other service verifies tokens locally (ADR-04).

- Port: `5001` · Database: `identity_db` (role `identity_svc`)
- Reference implementation: the other services copy this layout and these patterns (skill.md §7.1).

## Endpoints

| Method | Path | Access | Notes |
|---|---|---|---|
| POST | `/api/auth/register` | public | Creates a `CLIENT`. Returns 201, or 400/409. |
| POST | `/api/auth/login` | public | Returns 200 `{access_token, token_type, expires_in, user}` and sets the `if_refresh` httpOnly cookie. Errors: 401 `INVALID_CREDENTIALS`/`ACCOUNT_DISABLED`, 423 `ACCOUNT_LOCKED`. |
| POST | `/api/auth/refresh` | refresh cookie | Rotates the token. 401 `TOKEN_REUSE_DETECTED` revokes the family. |
| POST | `/api/auth/logout` | any user | 204 |
| GET | `/api/auth/me` | any user | |
| PUT | `/api/auth/me/password` | any user | 204. Revokes all sessions. |
| GET | `/api/auth/.well-known/jwks.json` | public | |
| GET | `/api/users?role=&is_active=&q=&page=&per_page=` | ADMIN | |
| POST | `/api/users` | ADMIN | Create a CLIENT, AGENT or ADMIN |
| GET / PATCH | `/api/users/{id}` | ADMIN | PATCH: `is_active`, `full_name`, `phone`, `new_password`. 409 `CANNOT_DEACTIVATE_SELF`. |
| GET | `/api/admin/identity/stats` | ADMIN | `{users_total, active, inactive, locked, by_role, registrations_last_30_days}` |
| GET | `/api/admin/identity/audit` | ADMIN | |
| POST | `/internal/auth/token` | client credentials | SERVICE token (5 min) |
| GET | `/internal/users/{id}` | SERVICE | |
| GET | `/health/live`, `/health/ready`, `/metrics`, `/openapi.json`, `/docs` | public | `/metrics` and `/health` are blocked at the gateway |

## Configuration

| Env var | Required | Default |
|---|---|---|
| `DATABASE_URL` | yes | none |
| `JWT_PRIVATE_KEY` | yes | PEM; `\n` escapes allowed. Generate with `python scripts/gen_keys.py`. |
| `JWT_ISSUER` / `JWT_AUDIENCE` | | `insureflow-identity` / `insureflow-api` |
| `JWT_ACCESS_TTL_SECONDS` / `JWT_REFRESH_TTL_SECONDS` | | `900` / `604800` |
| `SERVICE_CLIENTS` | yes (in prod) | `policy-service=secret,…` |
| `COOKIE_SECURE` | | `true` (set `false` only for plain-HTTP local dev) |
| `LOGIN_MAX_ATTEMPTS` / `LOCKOUT_MINUTES` | | `5` / `15` |
| `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` | | used by `flask create-admin` |

## Run and test

```bash
pip install -r requirements-dev.txt
flask --app wsgi db upgrade --directory migrations
flask --app wsgi create-admin
pytest                    # needs the test Postgres on :55432 (see TESTING.md)
```

## Dependencies

- `argon2-cffi`: Argon2id password hashing (FR-ID-02). It is the OWASP-recommended algorithm.
- `gunicorn`: production WSGI server.
