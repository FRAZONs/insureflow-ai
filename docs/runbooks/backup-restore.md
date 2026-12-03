# Runbook: backup and restore

Tool: `scripts/backup.py` (standard library only). Schedule and retention: DEPLOYMENT.md §6. Commands run in `/opt/insureflow`, where `.env` sets `COMPOSE_FILE`.

## What a backup contains

`backups/<UTC timestamp>/`:

| File | Content |
|---|---|
| `<db>.dump` × 7 | `pg_dump -Fc` of identity, customer, policy, quote, claims, billing and agent databases |
| `customer-uploads.tar.gz`, `claims-uploads.tar.gz` | the KYC and claim document volumes (local storage only; with `STORAGE_BACKEND=azure_blob` rely on blob soft delete and versioning) |
| `manifest.json` | per-table row counts and a SHA-256 of every file |

Backups contain personal data: encrypt them before they leave the host, never commit them (`backups/` is git-ignored), never copy them to staging.

## Take a backup

```bash
python3 scripts/backup.py backup
```

Always take one before a deploy, a manual data fix, or a restore.

## Prove a backup works (drill)

```bash
python3 scripts/backup.py drill backups/<timestamp>
```

Verifies every checksum, restores every dump into a throwaway `postgres:16-alpine` container (`insureflow-restore-drill`, removed afterwards) and compares each table's row count with the manifest. The running stack is not touched. Exit code 0 only when everything matches. Run it weekly and after any change to the backup script.

## Restore (destructive)

Use when data is lost or corrupted and a rollback with a migration downgrade is not enough (DEPLOYMENT.md §5). Everything written after the backup is lost.

1. Tell users the platform is going down for maintenance.
2. Take a backup of the current state anyway (`backup`), so the restore can be undone.
3. Drill the backup you are about to restore (`drill backups/<timestamp>`). Do not restore a backup whose drill fails.
4. Restore:
   ```bash
   python3 scripts/backup.py restore backups/<timestamp> --yes
   ```
   It stops the application containers, runs `pg_restore --clean --if-exists` into each database, replaces the upload volumes, prints `OK` or `DIFF` per database and starts the application again.
5. Check: `docker compose ps` all healthy, sign in, open a recent policy and claim.
6. Events that were in the outbox or in RabbitMQ at restore time may refer to data that no longer exists; check the DLQs ([messaging.md](messaging.md)) for the next hour.

## Drill record

M11 gate: "Restore drill output is recorded."

**2026-12-03**, local docker compose stack (Docker 29.8.0, Windows host), backup `20261202T130133Z` taken 2026-12-02 from the running dev stack:

```
$ python scripts/backup.py drill backups/20261202T130133Z
  OK   identity_db  4 tables, 125 rows
  OK   customer_db  5 tables, 61 rows
  OK   policy_db    7 tables, 94 rows
  OK   quote_db     3 tables, 71 rows
  OK   claims_db    7 tables, 126 rows
  OK   billing_db   10 tables, 113 rows
  OK   agent_db     7 tables, 125 rows
  OK   customer-service uploads archive checksum
  OK   claims-service uploads archive checksum
restore drill PASSED for 20261202T130133Z in 40.1s
```

**2026-12-03**, live restore on the same local stack: a fresh backup `20261203T040023Z` restored over the running stack (`restore --yes`), 84 s including stop and start:

```
  OK   identity_db  137 rows
  OK   customer_db  61 rows
  OK   policy_db    94 rows
  OK   quote_db     71 rows
  OK   claims_db    126 rows
  OK   billing_db   113 rows
  OK   agent_db     255 rows
  OK   customer-service uploads
  OK   claims-service uploads
```

Afterwards every service was healthy, workers reconnected with 0 restarts, the 10 knowledge documents were still listed, and `scripts/smoke.py` passed steps 1–12 (register, KYC, quote, policy ACTIVE, claim SETTLED via events, admin stats). Repeat this on staging before relying on it in production.
