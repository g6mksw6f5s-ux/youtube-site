#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
"$ROOT/start.sh"

cleanup() {
  "$ROOT/stop.sh" || true
}
trap cleanup EXIT INT TERM

while true; do
  for name in mihomo companion invidious gateway; do
    pidfile="$ROOT/runtime/${name}.pid"
    if [[ ! -f "$pidfile" ]] || ! kill -0 "$(cat "$pidfile")" >/dev/null 2>&1; then
      echo "$name stopped unexpectedly"
      exit 1
    fi
  done
  sleep 5
done
