# Runbook: high error rate or latency

**Alerts:**
- `HighErrorRate`: more than 5% of a service's requests returned 5xx for 5 minutes (only when it has real traffic, above 0.1 req/s).
- `HighLatencyP95`: a service's 95th-percentile latency is above 1 s for 10 minutes. The assistant's streaming endpoint and health checks are excluded.

Commands run in `/opt/insureflow`.

## 1. Narrow it down

In Grafana *InsureFlow overview*, look at the service's 5xx ratio and p95 panels, and at the other services at the same time.

- **One service, started right after a deploy:** roll back (DEPLOYMENT.md §5) first, then investigate.
- **Several services at once:** a shared dependency is failing — check Postgres ([database.md](database.md)) and RabbitMQ ([messaging.md](messaging.md)) first.
- **One service, no deploy:** continue below.

## 2. Read the errors

Logs are JSON with a `request_id`; 5xx responses carry the same id in the error envelope and the `X-Request-ID` header.

```bash
docker compose logs --since 15m <service> | grep '"level": "ERROR"' | tail -20
docker compose logs --since 15m <service> | grep <request_id>
```

| Status | Meaning | What to do |
|---|---|---|
| 503 `DEPENDENCY_UNAVAILABLE` | a peer service, Azure Blob or the database is failing, or the circuit breaker is open | fix the dependency; the breaker closes on its own after it recovers |
| 503 from customer/claims document endpoints | Azure Blob Storage unreachable or the key was rotated | check the Azure status page and `AZURE_STORAGE_*` in `.env` |
| 500 `INTERNAL_ERROR` | an unhandled exception: a bug | the traceback is in the log next to the request_id; roll back if it came with a release |
| 502/504 at the gateway | the service is down or timing out | [service-down.md](service-down.md) |

**ai-agent:** `provider error` warnings mean Azure AI Foundry is unavailable, rate-limited (429) or the key is invalid. The chat then shows a `PROVIDER_ERROR` ("The assistant is unavailable right now"); the rest of the platform is unaffected. Setting `LLM_PROVIDER=demo` and `docker compose up -d ai-agent` is a safe temporary fallback.

## 3. Latency only

- p95 up on every service: the host is saturated. `docker stats --no-stream` shows CPU and memory per container against the limits in `docker-compose.prod.yml`.
- p95 up on one service that calls a peer: the peer is slow; its own panel shows it. Timeouts (`HTTP_READ_TIMEOUT`, default 5 s) bound the damage.
- Slow queries: see "long-running query" in [database.md](database.md).

## 4. Confirm

The alert resolves once the 5-minute (errors) or 10-minute (latency) window is clean. Note the request ids, cause and fix for the post-incident review.
