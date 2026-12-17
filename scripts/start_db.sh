#!/usr/bin/env bash
# Start the local Postgres cluster (sized to this machine) and make sure the tmsearch
# role + database exist. Idempotent; run as root. Used by the cloud setup script and at
# the start of every session (see CLAUDE.md).
set -euo pipefail
V=$(ls /usr/lib/postgresql | sort -V | tail -1)
if ! pg_lsclusters -h | grep -q "^$V *main "; then pg_createcluster "$V" main >/dev/null; fi
MEM_MB=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
cat > "/etc/postgresql/$V/main/conf.d/tmsearch.conf" <<CONF
shared_buffers = $((MEM_MB / 5))MB
effective_cache_size = $((MEM_MB * 2 / 3))MB
work_mem = 64MB
maintenance_work_mem = 1GB
max_wal_size = 8GB
CONF
if ! pg_ctlcluster "$V" main status >/dev/null 2>&1; then pg_ctlcluster "$V" main start; fi
q() { su postgres -c "psql -tAc \"$1\""; }
q "SELECT 1 FROM pg_roles WHERE rolname='tmsearch'" | grep -q 1 \
  || q "CREATE ROLE tmsearch LOGIN PASSWORD 'tmsearch' SUPERUSER"
q "SELECT 1 FROM pg_database WHERE datname='tmsearch'" | grep -q 1 \
  || su postgres -c "createdb -O tmsearch tmsearch"
echo "postgres $V running; database tmsearch ready"
