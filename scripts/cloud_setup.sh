#!/bin/bash
# Claude cloud environment setup for mihcaelcaplan/mark_search (phonetic trade mark search).
# Runs from the folder holding the repo checkouts. Installs espeak-ng + Postgres, builds the
# Python env, downloads EUIPO open data and loads it (~10 min). Postgres is stopped at the
# end; each session starts it again with scripts/start_db.sh (see CLAUDE.md).
set -euo pipefail
if [ ! -d mark_search ]; then echo "mark_search not checked out; skipping"; exit 0; fi
cd mark_search
echo "== mark_search first-time setup: about 9-10 minutes (packages, data download, load) =="
echo "[1/4] installing espeak-ng + Postgres ($(date +%H:%M:%S))"
apt-get update -q
DEBIAN_FRONTEND=noninteractive apt-get install -y -q espeak-ng postgresql postgresql-contrib
bash scripts/start_db.sh
echo "[2/4] building Python environment ($(date +%H:%M:%S))"
python3 -m venv .venv
.venv/bin/pip install -q -U pip
.venv/bin/pip install -q -e ".[dev]"
echo "[3/4] downloading EUIPO open data, ~600 MB ($(date +%H:%M:%S))"
.venv/bin/tmsearch download euipo
echo "[4/4] loading 1.55 M marks + indexes, ~7 min ($(date +%H:%M:%S))"
.venv/bin/tmsearch load euipo
pg_ctlcluster "$(ls /usr/lib/postgresql | sort -V | tail -1)" main stop
echo "== mark_search ready ($(date +%H:%M:%S)); sessions run 'bash scripts/start_db.sh' first =="
