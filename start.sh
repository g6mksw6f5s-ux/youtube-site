#!/bin/zsh
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
RUNTIME="$ROOT/runtime"
SECRETS="$ROOT/.secrets"
INVIDIOUS_DIR="$ROOT/invidious"
COMPANION_BIN="$ROOT/companion/invidious_companion"
PG_BIN="/opt/homebrew/opt/postgresql@16/bin"
MIHOMO_BIN="/opt/homebrew/bin/mihomo"

mkdir -p "$RUNTIME" "$SECRETS"
chmod 700 "$SECRETS"

if [[ ! -f "$ROOT/.env" ]]; then
  echo "Missing $ROOT/.env"
  exit 1
fi

set -a
source "$ROOT/.env"
set +a

INVIDIOUS_PORT="${INVIDIOUS_PORT:-3001}"
GATEWAY_PORT="${GATEWAY_PORT:-3000}"
COMPANION_PORT="${COMPANION_PORT:-8282}"
VPN_SOCKS_PORT="${VPN_SOCKS_PORT:-17891}"
VPN_HTTP_PORT="${VPN_HTTP_PORT:-17890}"

if [[ -z "${HMAC_KEY:-}" ]]; then
  HMAC_KEY="$(openssl rand -hex 16)"
  echo "HMAC_KEY=$HMAC_KEY" >> "$ROOT/.env"
fi
if [[ -z "${COMPANION_KEY:-}" ]]; then
  COMPANION_KEY="$(openssl rand -hex 8)"
  echo "COMPANION_KEY=$COMPANION_KEY" >> "$ROOT/.env"
fi

export PATH="$PG_BIN:/opt/homebrew/bin:$PATH"

if ! pg_isready -h 127.0.0.1 -p 5432 >/dev/null 2>&1; then
  "$PG_BIN/pg_ctl" -D /opt/homebrew/var/postgresql@16 -l "$RUNTIME/postgres.log" start
fi

psql -h 127.0.0.1 -d postgres -tc "SELECT 1 FROM pg_roles WHERE rolname='kemal'" | grep -q 1 \
  || psql -h 127.0.0.1 -d postgres -c "CREATE ROLE kemal WITH LOGIN PASSWORD 'kemal' CREATEDB;"
psql -h 127.0.0.1 -d postgres -tc "SELECT 1 FROM pg_database WHERE datname='invidious'" | grep -q 1 \
  || createdb -h 127.0.0.1 -O kemal invidious

python3 "$ROOT/scripts/prepare_vpn.py" \
  --root "$ROOT" \
  --socks-port "$VPN_SOCKS_PORT" \
  --http-port "$VPN_HTTP_PORT" \
  --allow-empty

python3 "$ROOT/scripts/write_invidious_config.py" \
  --out "$INVIDIOUS_DIR/config/config.yml" \
  --hmac-key "$HMAC_KEY" \
  --companion-key "$COMPANION_KEY" \
  --invidious-port "$INVIDIOUS_PORT" \
  --companion-port "$COMPANION_PORT" \
  --socks-port "$VPN_SOCKS_PORT"

stop_pidfile() {
  local file="$1"
  if [[ -f "$file" ]]; then
    local pid
    pid="$(cat "$file")"
    if kill -0 "$pid" >/dev/null 2>&1; then
      kill "$pid" >/dev/null 2>&1 || true
      sleep 1
    fi
    rm -f "$file"
  fi
}

stop_pidfile "$RUNTIME/gateway.pid"
stop_pidfile "$RUNTIME/mihomo.pid"
stop_pidfile "$RUNTIME/companion.pid"
stop_pidfile "$RUNTIME/invidious.pid"

nohup "$MIHOMO_BIN" -f "$SECRETS/mihomo.json" >"$RUNTIME/mihomo.log" 2>&1 &
echo $! > "$RUNTIME/mihomo.pid"
disown

for i in {1..60}; do
  if curl -fsS -m 3 --socks5-hostname "127.0.0.1:${VPN_SOCKS_PORT}" https://www.gstatic.com/generate_204 >/dev/null 2>&1; then
    break
  fi
  if [[ "$i" -eq 60 ]]; then
    echo "VPN proxy did not become ready. See $RUNTIME/mihomo.log"
    exit 1
  fi
  sleep 1
done

nohup env HOST="127.0.0.1" PORT="$COMPANION_PORT" \
  SERVER_SECRET_KEY="$COMPANION_KEY" \
  PROXY="socks5://127.0.0.1:${VPN_SOCKS_PORT}" \
  "$COMPANION_BIN" >"$RUNTIME/companion.log" 2>&1 &
echo $! > "$RUNTIME/companion.pid"
disown

(
  cd "$INVIDIOUS_DIR"
  nohup ./invidious >"$RUNTIME/invidious.log" 2>&1 &
  echo $! > "$RUNTIME/invidious.pid"
  disown
)

for i in {1..40}; do
  if curl -fsS -m 3 "http://127.0.0.1:${INVIDIOUS_PORT}/api/v1/stats" >/dev/null 2>&1; then
    break
  fi
  if [[ "$i" -eq 40 ]]; then
    echo "Invidious did not become ready. See $RUNTIME/invidious.log"
    exit 1
  fi
  sleep 1
done

nohup python3 "$ROOT/gateway/server.py" \
  --host 0.0.0.0 \
  --port "$GATEWAY_PORT" \
  --invidious-port "$INVIDIOUS_PORT" \
  --socks-port "$VPN_SOCKS_PORT" \
  --http-port "$VPN_HTTP_PORT" \
  --root "$ROOT" \
  --mihomo-bin "$MIHOMO_BIN" \
  >"$RUNTIME/gateway.log" 2>&1 &
echo $! > "$RUNTIME/gateway.pid"
disown

for i in {1..20}; do
  if curl -fsS -m 3 "http://127.0.0.1:${GATEWAY_PORT}/api/v1/stats" >/dev/null 2>&1; then
    break
  fi
  if [[ "$i" -eq 20 ]]; then
    echo "Gateway did not become ready. See $RUNTIME/gateway.log"
    exit 1
  fi
  sleep 1
done

LAN_IP="$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)"
echo
echo "Invidious is running."
echo "This Mac:    http://127.0.0.1:${GATEWAY_PORT}"
if [[ -n "$LAN_IP" ]]; then
  echo "Phone/LAN:   http://${LAN_IP}:${GATEWAY_PORT}"
fi
echo "VPN page:    http://127.0.0.1:${GATEWAY_PORT}/vpn"
echo "VPN socks:   127.0.0.1:${VPN_SOCKS_PORT}"
