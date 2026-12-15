#!/bin/sh
# Create the two login roles. Passwords come from the compose env, not from git.
# app_user has no BYPASSRLS, so row-level security filters every query it runs.
# ingest_user has BYPASSRLS because it loads all tenants' rows in one publish.
set -e
psql -v ON_ERROR_STOP=1 -U owner -d coaching <<SQL
CREATE ROLE app_user    LOGIN PASSWORD '${APP_DB_PASSWORD}' NOBYPASSRLS;
CREATE ROLE ingest_user LOGIN PASSWORD '${INGEST_DB_PASSWORD}' BYPASSRLS;
SQL
