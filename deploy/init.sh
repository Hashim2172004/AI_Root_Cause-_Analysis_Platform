#!/bin/sh
set -eu
export OWNER_SECRET="$(cat /run/secrets/owner)"
export API_SECRET="$(cat /run/secrets/api)"
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<'SQL'
\getenv owner_secret OWNER_SECRET
\getenv api_secret API_SECRET
CREATE ROLE rca_owner LOGIN PASSWORD :'owner_secret';
CREATE ROLE rca_api LOGIN PASSWORD :'api_secret' NOSUPERUSER NOBYPASSRLS;
CREATE DATABASE rca OWNER rca_owner;
REVOKE ALL ON DATABASE rca FROM PUBLIC;
GRANT CONNECT ON DATABASE rca TO rca_api;
ALTER ROLE rca_api SET statement_timeout = '30s';
ALTER ROLE rca_api SET idle_in_transaction_session_timeout = '120s';
SQL
unset OWNER_SECRET API_SECRET
