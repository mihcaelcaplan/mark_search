#!/bin/bash
# Claude cloud environment setup for the mark_search trade mark tool (public repo; no GitHub
# login needed). Uses ./mark_search if the session checked the repo out, otherwise clones it
# to /opt/mark_search. Installs espeak-ng + Postgres, builds the Python env, downloads EUIPO
# open data and loads it (~10 min). Postgres is stopped at the end; each session starts it
# again with scripts/start_db.sh (see the repo's CLAUDE.md).
set -euo pipefail
REPO=https://github.com/mihcaelcaplan/mark_search
START="$PWD"
if [ -d mark_search ]; then APP="$PWD/mark_search"; else APP=/opt/mark_search; fi
echo "== mark_search first-time setup: about 9-10 minutes (packages, data download, load) =="
if [ ! -d "$APP/.git" ]; then echo "cloning $REPO to $APP"; git clone -q --depth 1 "$REPO" "$APP"; fi
cd "$APP"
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
# Point Claude at the tool's instructions wherever the session starts.
POINTER="# Trade mark name checker (mark_search)
This environment has the mark_search tool installed at $APP.
Before answering anything, read $APP/CLAUDE.md and follow it. Run its commands from that
folder, e.g. \`cd $APP && bash scripts/start_db.sh\`."
mkdir -p "$HOME/.claude"
grep -qs "mark_search tool installed" "$HOME/.claude/CLAUDE.md" || printf '%s\n' "$POINTER" >> "$HOME/.claude/CLAUDE.md"
if [ "$APP" != "$START/mark_search" ] && [ ! -e "$START/CLAUDE.md" ]; then printf '%s\n' "$POINTER" > "$START/CLAUDE.md"; fi
echo "== mark_search ready at $APP ($(date +%H:%M:%S)); sessions run 'bash scripts/start_db.sh' first =="
