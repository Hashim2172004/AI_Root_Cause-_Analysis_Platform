#!/bin/sh
set -eu
cp /run/secrets/postgres_key /tmp/pg-server.key
chown postgres:postgres /tmp/pg-server.key
chmod 0600 /tmp/pg-server.key
exec /usr/local/bin/docker-entrypoint.sh postgres \
  -c ssl=on -c ssl_min_protocol_version=TLSv1.2 \
  -c ssl_cert_file=/run/secrets/postgres_cert \
  -c ssl_key_file=/tmp/pg-server.key \
  -c hba_file=/etc/rca/pg_hba.conf
