#!/usr/bin/env python3
"""Backup, restore drill and restore for the docker compose deployment (M11, docs/runbooks/backup-restore.md).

    python scripts/backup.py backup                  # -> backups/<UTC timestamp>/
    python scripts/backup.py drill backups/<ts>      # restore into a throwaway Postgres and verify row counts
    python scripts/backup.py restore backups/<ts> --yes   # restore into the running stack (destructive)

What a backup contains: one ``pg_dump -Fc`` file per service database, the KYC and claim upload volumes
(local storage only; Azure Blob has its own soft delete and versioning), and ``manifest.json`` with the
row count of every table and a SHA-256 of every file. Backups hold personal data: keep them encrypted,
off the host, and never in git (``backups/`` is git-ignored).

Uses ``docker compose`` with whatever compose files COMPOSE_FILE selects (default: docker-compose.yml).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATABASES = ["identity_db", "customer_db", "policy_db", "quote_db", "claims_db", "billing_db", "agent_db"]
UPLOADS = {"customer-service": "customer-uploads.tar.gz", "claims-service": "claims-uploads.tar.gz"}
APP_SERVICES = [
    "api-gateway", "ai-agent", "identity-service", "customer-service", "policy-service", "policy-worker",
    "quote-service", "claims-service", "claims-worker", "billing-service", "billing-worker",
]  # fmt: skip
DRILL_CONTAINER = "insureflow-restore-drill"
DRILL_IMAGE = "postgres:16-alpine"


def sh(cmd: list[str], *, stdin=None, stdout=None, check: bool = True) -> subprocess.CompletedProcess:
    return subprocess.run(  # noqa: S603 - fixed argv lists built in this file, no shell
        cmd, cwd=ROOT, stdin=stdin, stdout=stdout or subprocess.PIPE, stderr=subprocess.PIPE, check=check
    )


def compose(*args: str) -> list[str]:
    return ["docker", "compose", *args]


def superuser() -> str:
    out = sh(compose("exec", "-T", "postgres", "sh", "-c", "echo $POSTGRES_USER")).stdout.decode().strip()
    return out or "postgres"


def psql_in(runner: list[str], user: str, db: str, sql: str) -> str:
    return sh([*runner, "psql", "-U", user, "-d", db, "-At", "-c", sql]).stdout.decode().strip()


def table_counts(runner: list[str], user: str, db: str) -> dict[str, int]:
    tables = psql_in(runner, user, db, "SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY 1")
    counts = {}
    for table in filter(None, tables.splitlines()):
        counts[table] = int(psql_in(runner, user, db, f'SELECT count(*) FROM public."{table}"'))  # noqa: S608 - name from pg_tables
    return counts


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def backup(out_root: Path) -> int:
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    target = out_root / stamp
    target.mkdir(parents=True)
    user = superuser()
    pg = compose("exec", "-T", "postgres")
    manifest: dict = {"created_at": stamp, "databases": {}, "uploads": {}}
    for db in DATABASES:
        dump = target / f"{db}.dump"
        with dump.open("wb") as f:
            sh([*pg, "pg_dump", "-U", user, "-Fc", "-d", db], stdout=f)
        counts = table_counts(pg, user, db)
        manifest["databases"][db] = {
            "file": dump.name,
            "sha256": sha256(dump),
            "bytes": dump.stat().st_size,
            "tables": counts,
        }
        print(f"  {db:<12} {dump.stat().st_size:>10} bytes  {len(counts)} tables  {sum(counts.values())} rows")
    for service, name in UPLOADS.items():
        archive = target / name
        with archive.open("wb") as f:
            result = sh(
                compose("exec", "-T", service, "tar", "czf", "-", "-C", "/data/uploads", "."), stdout=f, check=False
            )
        if result.returncode != 0:
            archive.unlink(missing_ok=True)
            print(f"  {service}: uploads not archived ({result.stderr.decode().strip()[:120]})")
            continue
        manifest["uploads"][service] = {"file": name, "sha256": sha256(archive), "bytes": archive.stat().st_size}
        print(f"  {service:<16} uploads {archive.stat().st_size} bytes")
    (target / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"backup written to {target.relative_to(ROOT)}")
    return 0


def load_manifest(backup_dir: Path) -> dict:
    manifest = json.loads((backup_dir / "manifest.json").read_text(encoding="utf-8"))
    for db, meta in manifest["databases"].items():
        if sha256(backup_dir / meta["file"]) != meta["sha256"]:
            raise SystemExit(f"checksum mismatch for {db}: backup is corrupt")
    return manifest


def drill(backup_dir: Path) -> int:
    """Restore every dump into a throwaway Postgres and compare per-table row counts with the manifest."""
    manifest = load_manifest(backup_dir)
    started = time.perf_counter()
    sh(["docker", "rm", "-f", DRILL_CONTAINER], check=False)
    sh(["docker", "run", "-d", "--rm", "--name", DRILL_CONTAINER, "-e", "POSTGRES_PASSWORD=drill", DRILL_IMAGE])
    runner = ["docker", "exec", "-i", DRILL_CONTAINER]
    try:
        for _ in range(60):
            if sh([*runner, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
                break
            time.sleep(1)
        time.sleep(2)  # the image restarts once after init
        for _ in range(30):
            if sh([*runner, "pg_isready", "-U", "postgres"], check=False).returncode == 0:
                break
            time.sleep(1)
        failures = 0
        for db, meta in manifest["databases"].items():
            sh([*runner, "createdb", "-U", "postgres", db])
            with (backup_dir / meta["file"]).open("rb") as f:
                sh(
                    [
                        *runner,
                        "pg_restore",
                        "-U",
                        "postgres",
                        "-d",
                        db,
                        "--no-owner",
                        "--no-privileges",
                        "--exit-on-error",
                    ],
                    stdin=f,
                )
            restored = table_counts(runner, "postgres", db)
            ok = restored == meta["tables"]
            failures += not ok
            print(
                f"  {'OK  ' if ok else 'FAIL'} {db:<12} {len(restored)} tables, {sum(restored.values())} rows"
                + ("" if ok else f"  expected {meta['tables']} got {restored}")
            )
        for service, meta in manifest["uploads"].items():
            ok = sha256(backup_dir / meta["file"]) == meta["sha256"]
            failures += not ok
            print(f"  {'OK  ' if ok else 'FAIL'} {service} uploads archive checksum")
    finally:
        sh(["docker", "rm", "-f", DRILL_CONTAINER], check=False)
    elapsed = time.perf_counter() - started
    print(f"restore drill {'PASSED' if not failures else 'FAILED'} for {backup_dir.name} in {elapsed:.1f}s")
    return 1 if failures else 0


def restore(backup_dir: Path, confirmed: bool) -> int:
    manifest = load_manifest(backup_dir)
    if not confirmed:
        print("restore replaces every service database and upload with the backup. Re-run with --yes.")
        return 2
    user = superuser()
    print("stopping application services...")
    sh(compose("stop", *APP_SERVICES))
    pg = compose("exec", "-T", "postgres")
    try:
        for db, meta in manifest["databases"].items():
            with (backup_dir / meta["file"]).open("rb") as f:
                sh([*pg, "pg_restore", "-U", user, "-d", db, "--clean", "--if-exists", "--exit-on-error"], stdin=f)
            restored = table_counts(pg, user, db)
            status = "OK  " if restored == meta["tables"] else "DIFF"
            print(f"  {status} {db:<12} {sum(restored.values())} rows")
        for service, meta in manifest["uploads"].items():
            sh(compose("start", service))
            with (backup_dir / meta["file"]).open("rb") as f:
                sh(
                    compose("exec", "-T", service, "sh", "-c", "rm -rf /data/uploads/* && tar xzf - -C /data/uploads"),
                    stdin=f,
                )
            print(f"  OK   {service} uploads")
    finally:
        print("starting application services...")
        sh(compose("up", "-d", "--no-build", *APP_SERVICES))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--out", type=Path, default=ROOT / "backups")
    d = sub.add_parser("drill")
    d.add_argument("backup_dir", type=Path)
    r = sub.add_parser("restore")
    r.add_argument("backup_dir", type=Path)
    r.add_argument("--yes", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.cmd == "backup":
            return backup(args.out)
        if args.cmd == "drill":
            return drill(args.backup_dir.resolve())
        return restore(args.backup_dir.resolve(), args.yes)
    except subprocess.CalledProcessError as exc:
        print(f"command failed: {' '.join(exc.cmd[:6])}...\n{(exc.stderr or b'').decode()[-800:]}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
