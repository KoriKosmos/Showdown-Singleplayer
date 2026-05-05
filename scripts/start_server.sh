#!/usr/bin/env bash
# start_server.sh — Clone (if needed), install, and start a local Pokémon Showdown server.
# Usage: ./scripts/start_server.sh [--port PORT]
#
# The server runs with --no-security to disable rate limiting and authentication,
# which is required for bot-vs-bot training.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(dirname "$SCRIPT_DIR")"
SERVER_DIR="${PROJECT_DIR}/pokemon-showdown"
PORT="${1:-8000}"
PID_FILE="${PROJECT_DIR}/.showdown.pid"

# ── Clone if missing ──────────────────────────────────────────────
if [ ! -d "$SERVER_DIR" ]; then
    echo "📥 Cloning Pokémon Showdown..."
    git clone --depth 1 https://github.com/smogon/pokemon-showdown.git "$SERVER_DIR"
fi

# ── Install npm dependencies ─────────────────────────────────────
cd "$SERVER_DIR"
if [ ! -d "node_modules" ]; then
    echo "📦 Installing npm dependencies..."
    npm install
fi

# ── Copy config if missing ───────────────────────────────────────
if [ ! -f "config/config.js" ]; then
    echo "⚙️  Creating config from template..."
    cp config/config-example.js config/config.js
fi

# ── Check if already running ─────────────────────────────────────
if [ -f "$PID_FILE" ]; then
    OLD_PID=$(cat "$PID_FILE")
    if kill -0 "$OLD_PID" 2>/dev/null; then
        echo "✅ Showdown server is already running (PID $OLD_PID)"
        exit 0
    else
        echo "🧹 Stale PID file found, cleaning up..."
        rm -f "$PID_FILE"
    fi
fi

# ── Start server ─────────────────────────────────────────────────
echo "🚀 Starting Pokémon Showdown on port $PORT..."
node pokemon-showdown start --no-security --port "$PORT" &
SERVER_PID=$!
echo "$SERVER_PID" > "$PID_FILE"

# ── Wait for server to be ready ──────────────────────────────────
echo -n "⏳ Waiting for server to be ready"
for i in $(seq 1 30); do
    if curl -s "http://localhost:$PORT" > /dev/null 2>&1; then
        echo ""
        echo "✅ Showdown server is ready! (PID $SERVER_PID, port $PORT)"
        echo "   WebSocket: ws://localhost:$PORT/showdown/websocket"
        exit 0
    fi
    echo -n "."
    sleep 1
done

echo ""
echo "❌ Server did not start within 30 seconds. Check logs above."
exit 1
