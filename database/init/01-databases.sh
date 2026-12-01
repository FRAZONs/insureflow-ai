#!/bin/sh
# One database + one role per component (ARCHITECTURE.md §7). Runs once, on the first
# start of an empty Postgres volume. Passwords come from the <NAME>_DB_PASSWORD env vars.
set -eu
create() {
  name="$1"; pw="$2"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres -v pw="$pw" <<SQL
CREATE ROLE ${name}_svc LOGIN PASSWORD :'pw';
CREATE DATABASE ${name}_db OWNER ${name}_svc;
REVOKE ALL ON DATABASE ${name}_db FROM PUBLIC;
SQL
}
create identity "$IDENTITY_DB_PASSWORD"
create customer "$CUSTOMER_DB_PASSWORD"
create policy   "$POLICY_DB_PASSWORD"
create quote    "$QUOTE_DB_PASSWORD"
create claims   "$CLAIMS_DB_PASSWORD"
create billing  "$BILLING_DB_PASSWORD"
create agent    "$AGENT_DB_PASSWORD"
