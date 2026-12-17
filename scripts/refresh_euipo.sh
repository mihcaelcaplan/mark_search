#!/usr/bin/env bash
# Re-download the EUIPO open data and rebuild the EUIPO part of the index.
# Usage: scripts/refresh_euipo.sh [--sample N]
set -euo pipefail
cd "$(dirname "$0")/.."
tmsearch download euipo
tmsearch load euipo "$@"
tmsearch eval --out eval/RESULTS.md
