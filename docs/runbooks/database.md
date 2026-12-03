# Runbook: database

**Alerts:**
- `PostgresDown`: the exporter cannot reach PostgreSQL for 1 minute. **Every** service is affected.
- `PostgresConnectionsHigh`: connections are above 80% of `max_connections` for 5 minutes. New connections will soon fail.

One PostgreSQL 16 container holds seven databases (`identity_db` … `agent_db`), one role per service (ADR-03). Commands run in `/opt/insureflow`.

## PostgresDown

```bash
docker compose ps postgres
docker compose logs --tail 200 postgres
df -h /var/lib/docker                       # a full disk is the most common cause
```

| You see | Fix |
|---|---|
| `No space left on device` | Free space: `docker image prune -a` (old release images), move old `backups/` off the host. Then `docker compose up -d postgres`. |
| `database system was interrupted` then recovery lines | Postgres is replaying its WAL after a crash. Wait; it becomes healthy on its own. |
| container exited, `PANIC` / `invalid page` / `checksum` | Data corruption. Do not delete the volume. Take a file-level copy of the `postgres-data` volume, then restore the latest backup ([backup-restore.md](backup-restore.md)). |
| container healthy, alert still firing | The exporter is the problem: `docker compose logs postgres-exporter`. |

When Postgres is back, services become ready again without a restart (their readiness check reconnects). Run `docker compose ps` to confirm every service is `healthy`.

## PostgresConnectionsHigh

```bash
docker compose exec postgres psql -U "$POSTGRES_SUPERUSER" -c \
  "SELECT datname, usename, state, count(*) FROM pg_stat_activity GROUP BY 1,2,3 ORDER BY 4 DESC;"
```

- **Many `idle in transaction` for one role:** that service holds transactions open. Find its slow endpoint in Grafana (p95 panel), then `docker compose restart <service>` to release the connections and open a bug.
- **Evenly spread and traffic is up:** each service runs 2 gunicorn workers × 4 threads with a pool per worker. Lower `--threads` or scale out before raising `max_connections`.
- **A long-running query:** `SELECT pid, now()-query_start, left(query,120) FROM pg_stat_activity WHERE state='active' ORDER BY 2 DESC;` then `SELECT pg_cancel_backend(<pid>);`. Never `pg_terminate_backend` a migration.

## Never

- Never run `docker compose down -v` on a server: `-v` deletes the database volume.
- Never connect a service to another service's database to "fix" data (ADR-03). Correct data through the owning service's API, or with a reviewed SQL script run as that service's role, after a backup.
