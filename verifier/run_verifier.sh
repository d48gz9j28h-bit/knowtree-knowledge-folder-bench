#!/usr/bin/env bash
# Verifier entry point. Usage: ./run_verifier.sh [workspace-dir]
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$HERE/../workspace}"
python3 "$HERE/run_verifier.py" "$TARGET"
exit $?