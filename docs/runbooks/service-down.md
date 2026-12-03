# Runbook: service down

**Alert:** `ServiceDown`: a service has not answered Prometheus on `/metrics` for 2 minutes. The `service` label names it (`identity-service` … `billing-service`, or `ai-agent`), which is also its compose service name.

**Impact:** requests routed to that service return 502/503 at the gateway. Peers that call it synchronously return 503 with `Retry-After` (their circuit breaker opens) and recover on their own once it is back. Events for it wait in RabbitMQ; nothing is lost.

All commands run on the server in the deployment directory (`/opt/insureflow`), where `.env` sets `COMPOSE_FILE`.

## 1. Look

```bash
docker compose ps <service>                # state, health, restart count
docker compose logs --tail 200 <service>   # the reason is almost always in the last lines
```

| You see | Likely cause | Go to |
|---|---|---|
| `Restarting` and `config` / `required` / `missing` in the log | a required env var is missing or invalid (config fails fast) | 2a |
| `alembic` / `migration` error | a migration failed at startup | 2b |
| `could not connect` / `password authentication failed` | database down or wrong DB password | [database.md](database.md) |
| `OOMKilled` (`docker inspect <container> --format '{{.State.OOMKilled}}'`) | memory limit in `docker-compose.prod.yml` reached | 2c |
| `unhealthy` but running | readiness fails: DB, migrations not at head, or RabbitMQ | `docker inspect --format '{{json .State.Health.Log}}' $(docker compose ps -q <service>)` shows the last health-check outputs |
| container healthy, alert still firing | Prometheus cannot reach it | check the `insureflow-services` target at http://127.0.0.1:9090/targets |

## 2. Fix

**a. Configuration.** Compare `.env` with `.env.example` from the deployed release. `python3 scripts/gen_keys.py` adds missing keys without touching existing ones. Then `docker compose up -d <service>`.

**b. Migration.** Do not edit the migration. If the release just went out, roll back (DEPLOYMENT.md §5). Otherwise capture the log, then `docker compose run --rm <service> flask db current --directory migrations` to see where it stopped.

**c. Memory.** Restart to restore service (`docker compose restart <service>`), then look at Grafana for the growth pattern before raising the limit.

**Restart only after you have read the log**: a restart clears the evidence from `docker compose logs` once the container is recreated.

## 3. Confirm

- `docker compose ps <service>` shows `healthy`.
- The alert resolves in Alertmanager within about 2 minutes.
- Grafana *InsureFlow overview*: the service is back in "Services up", and its 5xx ratio is flat.

## 4. Afterwards

If events piled up while it was down, watch the `EventBacklog` panel drain. If anything went to a dead-letter queue, follow [messaging.md](messaging.md).
