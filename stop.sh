#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
RUNTIME="$ROOT/runtime"

stop_pidfile() {
  local file="$1"
  if [[ -f "$file" ]]; then
    local pid
    pid="$(cat "$file")"
    if kill -0 "$pid" >/dev/null 2>&1; then
      kill "$pid" >/dev/null 2>&1 || true
    fi
    rm -f "$file"
  fi
}

stop_pidfile "$RUNTIME/gateway.pid"
stop_pidfile "$RUNTIME/invidious.pid"
stop_pidfile "$RUNTIME/companion.pid"
stop_pidfile "$RUNTIME/mihomo.pid"

echo "Gateway, Invidious, companion and VPN client stopped."
