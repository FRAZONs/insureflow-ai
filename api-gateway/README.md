# api-gateway

Nginx in front of everything (docs/CONTRACTS.md §6). It serves the built React app and routes `/api/*` to the service that owns the path. It contains no business logic.

- Host port `8080` → container `80`. Gateway health: `GET /healthz`.
- `/internal/*`, `/metrics` and `/health/*` return 404 here; they are reachable only inside the Docker network.
- Rate limits: 30 req/s per IP on `/api/`, 5 req/s on `/api/auth/` (bursts allowed). Exceeding them returns 429.
- Security headers: CSP, X-Frame-Options, X-Content-Type-Options, Referrer-Policy. Every response carries `X-Request-ID` (propagated or generated). HSTS is added when TLS is terminated in front of it (M9/M10).
- Uploads up to 6 MB pass through (services enforce 5 MB).

The image is built from the repo root (`api-gateway/Dockerfile`): stage 1 builds `frontend/`, stage 2 is `nginx:1.27-alpine` with `nginx.conf`.
