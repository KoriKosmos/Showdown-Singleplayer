#!/usr/bin/env bash
# stop_server.sh — Stop a locally running Pokémon Showdown server.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
PID_FILE="${PROJECT_DIR}/.showdown.pid"

if [ ! -f "$PID_FILE" ]; then
    echo "ℹ️  No PID file found — server may not be running."
    exit 0
fi

PID=$(cat "$PID_FILE")

if kill -0 "$PID" 2>/dev/null; then
    echo "🛑 Stopping Showdown server (PID $PID)..."
    kill "$PID"
    rm -f "$PID_FILE"
    echo "✅ Server stopped."
else
    echo "ℹ️  Process $PID is not running. Cleaning up PID file."
    rm -f "$PID_FILE"
fi
