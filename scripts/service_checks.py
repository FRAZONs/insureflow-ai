"""Per-component checks run by validate.py inside a service (or ai-agent) directory.

    python ../../scripts/service_checks.py migrations      # upgrade -> downgrade -1 -> upgrade on a fresh DB
    python ../../scripts/service_checks.py openapi         # generated spec == committed openapi.json
    python ../../scripts/service_checks.py openapi --write # refresh the committed snapshot

Run with the component directory as the working directory. Needs the test Postgres (TESTING.md) for
``migrations``; ``openapi`` needs no database. Prints one summary line; exit code 0 means pass.
"""

from __future__ import annotations

import argparse
import difflib
import json
import sys
from pathlib import Path

CWD = Path.cwd()
sys.path.insert(0, str(CWD))

from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402

from insureflow_common.testing import (  # noqa: E402
    TEST_PRIVATE_KEY,
    base_test_config,
    database_url_for_tests,
)

# Minimal settings each component needs to boot in TESTING mode (mirrors tests/conftest.py).
OVERRIDES = {
    "identity-service": {"JWT_PRIVATE_KEY": TEST_PRIVATE_KEY, "SERVICE_CLIENTS": "x=y", "COOKIE_SECURE": False},
    "claims-service": {"SERVICE_CLIENT_SECRET": "x", "STORAGE_BACKEND": "local", "STORAGE_LOCAL_ROOT": "."},
    "customer-service": {"STORAGE_BACKEND": "local", "STORAGE_LOCAL_ROOT": "."},
    "ai-agent": {"GATEWAY_URL": "http://gateway.test", "LLM_PROVIDER": "demo"},
}


def _create_app(db_name: str):
    name = CWD.name
    cfg = base_test_config(db_name, **OVERRIDES.get(name, {}))
    if name == "ai-agent":
        from agent import create_app
    else:
        from app import create_app
    return create_app(cfg)


def _recreate(url: str, *, drop_only: bool = False) -> None:
    target = make_url(url)
    admin = create_engine(target.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'DROP DATABASE IF EXISTS "{target.database}" WITH (FORCE)'))
        if not drop_only:
            conn.execute(text(f'CREATE DATABASE "{target.database}"'))
    admin.dispose()


def migrations() -> int:
    from flask_migrate import current, downgrade, upgrade

    db_name = "migcheck_" + CWD.name.replace("-", "_")
    url = database_url_for_tests(db_name)
    _recreate(url)
    try:
        app = _create_app(db_name)
        directory = app.extensions["migrate"].directory
        with app.app_context():
            from alembic.script import ScriptDirectory

            heads = ScriptDirectory(directory).get_heads()
            upgrade(directory=directory)
            downgrade(directory=directory, revision="-1")
            upgrade(directory=directory)
            engine = app.extensions["sqlalchemy"].engine
            with engine.connect() as conn:
                at = sorted(r[0] for r in conn.execute(text("SELECT version_num FROM alembic_version")))
            engine.dispose()
        _ = current  # imported for parity with flask db; not needed here
        if at != sorted(heads):
            print(f"round-trip ended at {at}, expected heads {sorted(heads)}")
            return 1
        print(f"upgrade -> downgrade -1 -> upgrade OK, at head {at[0]}")
        return 0
    finally:
        _recreate(url, drop_only=True)


def openapi(write: bool) -> int:
    app = _create_app("openapi_unused")
    resp = app.test_client().get("/openapi.json")
    if resp.status_code != 200:
        print(f"GET /openapi.json returned {resp.status_code}")
        return 1
    generated = json.dumps(resp.get_json(), indent=2, sort_keys=True) + "\n"
    snapshot = CWD / "openapi.json"
    if write:
        snapshot.write_text(generated, encoding="utf-8", newline="\n")
        print(f"wrote {snapshot.name} ({len(resp.get_json().get('paths', {}))} paths)")
        return 0
    if not snapshot.is_file():
        print("no committed openapi.json snapshot (run: service_checks.py openapi --write)")
        return 1
    committed = json.dumps(json.loads(snapshot.read_text(encoding="utf-8")), indent=2, sort_keys=True) + "\n"
    if committed != generated:
        diff = list(difflib.unified_diff(committed.splitlines(), generated.splitlines(), "committed", "generated", n=1))
        print(f"contract drift: generated spec differs from openapi.json ({len(diff)} diff lines)")
        print("\n".join(diff[:60]))
        return 1
    print(f"openapi.json matches the generated spec ({len(resp.get_json().get('paths', {}))} paths)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("check", choices=["migrations", "openapi"])
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    return migrations() if args.check == "migrations" else openapi(args.write)


if __name__ == "__main__":
    sys.exit(main())
