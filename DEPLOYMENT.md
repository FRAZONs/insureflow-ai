# Deployment

How InsureFlow AI goes from a commit to a running server (M10, M11, ADR-21). Kubernetes (M9) is not built; every environment runs the same `docker compose` stack using images that CI built and scanned.

```
push to main ──► ci.yml: gitleaks · validate · images (build, Trivy, push sha-<12> + main) · dependencies (Snyk) · e2e + k6
                                                         │
                                  GHCR  ghcr.io/<owner>/insureflow/<component>:sha-<12>
                                                         │
release.yml (manual, "production" environment approval) ─┴─► re-tag as vX.Y.Z + latest, GitHub release
                                                         │
server:  IMAGE_TAG=vX.Y.Z  docker compose pull && docker compose up -d --no-build
```

Nothing is rebuilt between CI and production: a release only re-tags the images that passed CI, so what was tested is what ships.

## 1. Environments

| Environment | Where | Images | Who deploys | Data |
|---|---|---|---|---|
| development | your machine, `docker compose up -d --build` | built locally, tag `dev` | you | throwaway |
| staging | its own server | `:main` or `:sha-<12>` | anyone with server access, after CI is green | synthetic only, never production copies |
| production | its own server | `:vX.Y.Z` from a release | after a release approved in the `production` environment | real |

Separation rules:

- Each environment has its **own `.env`** with its own generated secrets (database passwords, JWT key pair, service client secrets, RabbitMQ and Grafana passwords). Never copy `.env` between environments: a shared JWT key would let a staging token work in production.
- Each environment has its own Azure resources (Foundry key, storage account or at least separate containers). Use different storage containers for staging and production.
- `APP_ENV=production` turns off Swagger UI. Use it on staging too, so staging behaves like production.
- Staging never receives production backups (they hold personal data).

## 2. One-time GitHub setup

1. **Production approval.** Settings → Environments → New environment `production` → Required reviewers: add at least one person. `release.yml` runs in that environment, so every release waits for this approval.
2. **Snyk (optional).** Settings → Secrets and variables → Actions → New repository secret `SNYK_TOKEN`. Without it the `dependencies` job prints *skipped: SNYK_TOKEN not configured* and passes; Dependabot and Trivy still run.
3. **Image access.** CI pushes images with the workflow's own token, so no secret is needed. GHCR packages start **private**. On the server either:
   - make each package public (Your profile → Packages → `insureflow/<component>` → Package settings → Change visibility), or
   - log in with a personal access token that has only `read:packages`: `echo <token> | docker login ghcr.io -u <github-user> --password-stdin`.
4. **Branch protection (recommended).** Settings → Branches → protect `main`, require the `validate`, `images` and `e2e` checks.

## 3. Server setup (from scratch)

Any Linux host with Docker Engine 24+, the compose plugin, git, and Python 3.11+ with the `cryptography` package (`apt install python3-cryptography`, used by `gen_keys.py`; `backup.py` needs only the standard library). Sizing for the full stack plus monitoring: 4 vCPU, 8 GB RAM, 40 GB disk (the limits in `docker-compose.prod.yml` add up to about 7.5 GB).

```bash
# 1. Code: compose files, monitoring config, database init SQL and scripts (no source is built here)
git clone https://github.com/FRAZONs/insureflow-ai.git /opt/insureflow
cd /opt/insureflow
git checkout v1.0.0                        # the release you are deploying

# 2. Secrets: generates every password and the JWT key pair into .env (git-ignored)
python3 scripts/gen_keys.py
chmod 600 .env
```

Then edit `.env`:

```dotenv
APP_ENV=production
IMAGE_REGISTRY=ghcr.io/frazons/insureflow
IMAGE_TAG=v1.0.0
GATEWAY_PORT=8080
# Every plain "docker compose" command (including scripts/backup.py) then uses all three files.
COMPOSE_FILE=docker-compose.yml:docker-compose.prod.yml:docker-compose.monitoring.yml

BOOTSTRAP_ADMIN_EMAIL=you@yourdomain.example
CORS_ALLOWED_ORIGINS=https://insureflow.yourdomain.example

# Optional live AI and Azure file storage (ADR-20). Leave as-is for demo mode and local volumes.
LLM_PROVIDER=azure_foundry
AZURE_FOUNDRY_ENDPOINT=https://<resource>.openai.azure.com
AZURE_FOUNDRY_API_KEY=<from the Foundry portal>
AZURE_FOUNDRY_CHAT_DEPLOYMENT=gpt-5-nano
STORAGE_BACKEND=azure_blob
AZURE_STORAGE_CONNECTION_STRING=<full connection string, including AccountKey>
```

`gen_keys.py` keeps existing values and only fills missing ones, so it is safe to re-run after an upgrade adds new keys to `.env.example`.

```bash
# 3. Start
docker compose pull
docker compose up -d --no-build --wait
docker compose ps                           # every container healthy
curl -fsS http://127.0.0.1:8080/healthz     # gateway answers
```

The admin account from `BOOTSTRAP_ADMIN_EMAIL` / `BOOTSTRAP_ADMIN_PASSWORD` is created on first start. Sign in, then change the password.

### TLS

The gateway listens on plain HTTP inside the host. Put a TLS-terminating reverse proxy in front of `127.0.0.1:${GATEWAY_PORT}` and expose only 443 (and 80 for the redirect). Example with Caddy, which gets and renews the certificate itself:

```
insureflow.yourdomain.example {
    reverse_proxy 127.0.0.1:8080
}
```

Set `GATEWAY_PORT` so it is not reachable from outside (firewall it, or bind the proxy on the same host). The refresh cookie is `Secure`, so sign-in only works over HTTPS outside `localhost`.

### Firewall

Open only 22 (SSH, ideally restricted to your IP), 80 and 443. Postgres and RabbitMQ have no host ports in production, and Grafana, Prometheus and Alertmanager listen on 127.0.0.1 only.

## 4. Releasing and deploying

1. Merge to `main`. Wait for `ci` to go green: it pushes `ghcr.io/<owner>/insureflow/<component>:sha-<12>` and `:main`.
2. **Staging:** on the staging server set `IMAGE_TAG=sha-<first 12 of the commit>` (or `main`) and run the deploy commands below. Check it.
3. **Release:** Actions → `release` → Run workflow → version `v1.2.0` (and optionally the commit SHA; the default is the head of `main`). The job refuses a commit that is not on `main` or whose CI run did not succeed. It waits for a `production` reviewer, then re-tags the images and publishes a GitHub release.
4. **Production:** on the production server:

```bash
cd /opt/insureflow
python3 scripts/backup.py backup            # always back up before a deploy
git fetch --tags && git checkout v1.2.0     # compose and monitoring config of that release
sed -i 's/^IMAGE_TAG=.*/IMAGE_TAG=v1.2.0/' .env
python3 scripts/gen_keys.py                 # adds any new keys; changes nothing else
docker compose pull
docker compose up -d --no-build --wait
docker compose ps
```

Database migrations run automatically when each service starts (`flask db upgrade` in the container command). They are checked in CI to upgrade, downgrade one step and upgrade again on a fresh database.

### Verify a deploy

- `docker compose ps`: every container `healthy`.
- `curl -fsS https://<your-host>/healthz` returns `{"status":"ok"}`.
- Sign in, open a policy and the assistant.
- Grafana *InsureFlow overview*: all services up, 5xx ratio flat, p95 normal.
- `docker compose logs --since 10m | grep -i error` shows nothing new.

## 5. Rollback

Images are immutable, so rolling back is deploying the previous tag:

```bash
cd /opt/insureflow
git checkout v1.1.0
sed -i 's/^IMAGE_TAG=.*/IMAGE_TAG=v1.1.0/' .env
docker compose up -d --no-build --wait
```

If the bad release ran a migration that the old code cannot read, the old services fail their readiness check. Then either:

- **downgrade the migration** of the affected service before starting the old images with the **new** images still selected, because only they contain that migration: for example `docker compose run --rm policy-service flask db downgrade --directory migrations -1`, then switch `IMAGE_TAG` back; every migration has a tested downgrade), or
- **restore the pre-deploy backup** (section 6) if data was changed in a way a downgrade cannot undo. You lose writes made since that backup, so prefer the downgrade.

## 6. Backup and restore

`scripts/backup.py` (procedure and drill record: [docs/runbooks/backup-restore.md](docs/runbooks/backup-restore.md)):

| Command | What it does |
|---|---|
| `python3 scripts/backup.py backup` | `pg_dump -Fc` of all 7 databases, tar of the KYC and claim upload volumes, `manifest.json` with per-table row counts and SHA-256 checksums, into `backups/<UTC timestamp>/` |
| `python3 scripts/backup.py drill backups/<ts>` | Restores every dump into a throwaway Postgres container and compares row counts with the manifest. Changes nothing in the running stack. |
| `python3 scripts/backup.py restore backups/<ts> --yes` | Stops the app containers, restores every database and upload volume over the live ones, starts them again. **Destructive.** |

Schedule a nightly backup and a weekly drill (cron as the deploy user):

```cron
15 2 * * *  cd /opt/insureflow && python3 scripts/backup.py backup >> /var/log/insureflow-backup.log 2>&1
45 3 * * 0  cd /opt/insureflow && python3 scripts/backup.py drill "$(ls -d backups/*/ | tail -1)" >> /var/log/insureflow-backup.log 2>&1
```

Backups hold personal data. Copy them off the host encrypted (for example `age` or `gpg`, then an Azure Storage container with soft delete), keep 14 daily and 8 weekly, and delete older ones. With `STORAGE_BACKEND=azure_blob` the documents live in Azure: turn on blob soft delete and versioning on the storage account instead of relying on these archives.

## 7. Monitoring and alerts

`docker-compose.monitoring.yml` adds Prometheus (15-day retention), Alertmanager, Grafana and a PostgreSQL exporter. They listen on 127.0.0.1 only. From your machine:

```bash
ssh -L 3000:127.0.0.1:3000 -L 9090:127.0.0.1:9090 -L 9093:127.0.0.1:9093 deploy@<server>
```

then open http://localhost:3000 (user `admin`, password `GRAFANA_ADMIN_PASSWORD` from the server's `.env`). The *InsureFlow overview* dashboard is provisioned automatically.

| Alert | Fires when | Runbook |
|---|---|---|
| ServiceDown | a service has not answered `/metrics` for 2 min | [service-down](docs/runbooks/service-down.md) |
| PostgresDown | the exporter cannot reach Postgres for 1 min | [database](docs/runbooks/database.md) |
| PostgresConnectionsHigh | connections above 80% of `max_connections` for 5 min | [database](docs/runbooks/database.md) |
| RabbitMQDown | RabbitMQ not answering for 2 min | [messaging](docs/runbooks/messaging.md) |
| DeadLetteredEvents | any `*.dlq` queue has a message | [messaging](docs/runbooks/messaging.md) |
| EventBacklog | an `*.events` queue above 100 ready messages for 10 min | [messaging](docs/runbooks/messaging.md) |
| HighErrorRate | a service returns more than 5% 5xx for 5 min | [high-error-rate](docs/runbooks/high-error-rate.md) |
| HighLatencyP95 | a service's p95 above 1 s for 10 min (assistant streaming excluded) | [high-error-rate](docs/runbooks/high-error-rate.md) |

### Alert notifications

Out of the box alerts are only visible in Alertmanager and Grafana, because a notification channel needs a secret. To get e-mails, add a receiver to `monitoring/alertmanager/alertmanager.yml` on the server and point the route at it:

```yaml
route:
  receiver: email
receivers:
  - name: email
    email_configs:
      - to: oncall@yourdomain.example
        from: alerts@yourdomain.example
        smarthost: smtp.yourdomain.example:587
        auth_username: alerts@yourdomain.example
        auth_password_file: /etc/alertmanager/smtp_password
```

Mount the password file read-only into the `alertmanager` service (a compose override on the server) rather than writing it into the YAML, then `docker compose restart alertmanager`. Slack and Microsoft Teams receivers work the same way with `webhook_url_file`.

## 8. Secrets and rotation

- Secrets live only in the server's `.env` (mode 600) and in GitHub (`SNYK_TOKEN`). CI never sees production secrets: it builds images and the server pulls them.
- **Rotate the JWT key:** delete the `JWT_PRIVATE_KEY` line from `.env`, run `gen_keys.py`, `docker compose up -d`. Everyone must sign in again.
- **Rotate a database password:** change it in Postgres (`ALTER ROLE <svc> PASSWORD '...'`), update `.env`, `docker compose up -d <service>`.
- **Rotate the Foundry or storage key:** regenerate it in the Azure portal (use the secondary key first so there is no gap), update `.env`, `docker compose up -d ai-agent ai-agent-worker customer-service claims-service`.
- **Rotate the claim review service secret:** delete the `AI_AGENT_SERVICE_CLIENT_SECRET` line, run `gen_keys.py`, `docker compose up -d identity-service ai-agent-worker`.
- gitleaks scans the full git history on every push, so a committed secret fails CI. If one is ever committed, rotate it: removing it from history is not enough.

## 9. Not covered

- Kubernetes / AKS (M9) and Azure Key Vault with Workload Identity: deferred by decision on 2026-12-02 (ADR-21). The compose deployment is a single host, so it has no high availability; the database, RabbitMQ and every service restart on failure but do not fail over.
- Automatic deploys from CI to a server: deploys are pulled by an operator on purpose, so no SSH key or server credential is stored in GitHub.
