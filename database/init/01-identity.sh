#!/bin/sh
# Creates the identity database and its own role (one DB + role per service, ARCHITECTURE.md §7).
# Runs once, on the first start of an empty Postgres volume.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
  -v pw="$IDENTITY_DB_PASSWORD" <<'SQL'
CREATE ROLE identity_svc LOGIN PASSWORD :'pw';
CREATE DATABASE identity_db OWNER identity_svc;
REVOKE ALL ON DATABASE identity_db FROM PUBLIC;
SQL
