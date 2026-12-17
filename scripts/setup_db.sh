#!/usr/bin/env bash
# Create the tmsearch role + database on a local Postgres (Debian/Ubuntu layout).
# Needs: postgresql (>= 14) and postgresql-contrib (pg_trgm, fuzzystrmatch).
set -euo pipefail
ROLE=${TMSEARCH_ROLE:-tmsearch}
PASS=${TMSEARCH_PASSWORD:-tmsearch}
DB=${TMSEARCH_DB:-tmsearch}
sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
DO \$\$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$ROLE') THEN
    CREATE ROLE $ROLE LOGIN PASSWORD '$PASS';
  END IF;
END \$\$;
SQL
sudo -u postgres psql -tc "SELECT 1 FROM pg_database WHERE datname = '$DB'" | grep -q 1 \
  || sudo -u postgres createdb -O "$ROLE" "$DB"
# extensions need superuser once; afterwards the app role just uses them
sudo -u postgres psql -d "$DB" -c "CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS fuzzystrmatch;"
echo "export TMSEARCH_DSN=postgresql://$ROLE:$PASS@localhost:5432/$DB"
