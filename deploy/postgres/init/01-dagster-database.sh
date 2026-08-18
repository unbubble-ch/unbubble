#!/bin/bash
# Dagster keeps run and event storage in Postgres. Giving it its own database
# keeps its ~20 internal tables out of perspekt's Alembic autogenerate diffs.
#
# Runs only when the data volume is first initialised.
set -euo pipefail

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
	SELECT 'CREATE DATABASE ${DAGSTER_POSTGRES_DB:-perspekt_dagster}'
	WHERE NOT EXISTS (
	  SELECT FROM pg_database WHERE datname = '${DAGSTER_POSTGRES_DB:-perspekt_dagster}'
	)\gexec
SQL
