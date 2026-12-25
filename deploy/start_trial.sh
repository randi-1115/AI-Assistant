#!/usr/bin/env bash
# Start the local trial stack: backend (trial DB) + Caddy + Cloudflare quick tunnel.
# Run from anywhere: bash deploy/start_trial.sh
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DEPLOY="$ROOT/deploy"
LOGS="$DEPLOY/logs"
BIN="$DEPLOY/bin"
PYTHON="$ROOT/backend/.venv/Scripts/python.exe"
mkdir -p "$LOGS"

if [ ! -x "$PYTHON" ]; then
  echo "[error] Python venv not found: $PYTHON"
  exit 1
fi
if [ ! -x "$BIN/caddy.exe" ] || [ ! -x "$BIN/cloudflared.exe" ]; then
  echo "[error] Missing deploy/bin/caddy.exe or cloudflared.exe"
  exit 1
fi
if [ ! -f "$DEPLOY/Caddyfile" ]; then
  echo "[error] Missing deploy/Caddyfile; run: python deploy/setup_access.py"
  exit 1
fi
if [ ! -f "$ROOT/frontend/dist/index.html" ]; then
  echo "[error] frontend/dist missing; run: cd frontend && npm run build"
  exit 1
fi

http_code() {
  curl -s -o /dev/null -w '%{http_code}' --max-time 3 "$1" 2>/dev/null || true
}

backend_ok() {
  curl -fsS --max-time 3 http://127.0.0.1:8000/health >/dev/null 2>&1
}

cloudflared_running() {
  tasklist //FI "IMAGENAME eq cloudflared.exe" 2>/dev/null | grep -qi 'cloudflared.exe'
}

# --- 1. backend -------------------------------------------------------------
if backend_ok; then
  echo "[backend] already running on 127.0.0.1:8000"
else
  echo "[backend] starting (trial DB: ${TRIAL_DB_NAME:-ai_assistant_trial})"
  nohup "$PYTHON" "$DEPLOY/run_backend.py" >> "$LOGS/backend.log" 2>&1 &
  for _ in $(seq 1 60); do
    backend_ok && break
    sleep 1
  done
  if ! backend_ok; then
    echo "[backend] failed to become healthy. Last log lines:"
    tail -n 50 "$LOGS/backend.log"
    exit 1
  fi
  echo "[backend] healthy"
fi

# --- 2. caddy ---------------------------------------------------------------
code="$(http_code http://127.0.0.1:8080/)"
if [ "$code" != "000" ]; then
  echo "[caddy] already running on :8080 (HTTP $code)"
else
  echo "[caddy] starting on :8080"
  nohup "$BIN/caddy.exe" run --config "$DEPLOY/Caddyfile" --adapter caddyfile \
    >> "$LOGS/caddy.log" 2>&1 &
  for _ in $(seq 1 15); do
    code="$(http_code http://127.0.0.1:8080/)"
    [ "$code" != "000" ] && break
    sleep 1
  done
  if [ "$code" = "000" ]; then
    echo "[caddy] failed to start. Last log lines:"
    tail -n 50 "$LOGS/caddy.log"
    exit 1
  fi
  echo "[caddy] up (HTTP $code; 401 = password gate working)"
fi

# --- 3. cloudflare quick tunnel --------------------------------------------
URL=""
if cloudflared_running; then
  echo "[tunnel] cloudflared already running"
else
  # Quick tunnels occasionally return 429; retry a few times with backoff.
  for attempt in 1 2 3; do
    echo "[tunnel] attempt $attempt/3: starting Cloudflare quick tunnel (http2, IPv4)"
    : > "$LOGS/cloudflared.log"
    nohup "$BIN/cloudflared.exe" tunnel --url http://127.0.0.1:8080 \
      --protocol http2 --edge-ip-version 4 --no-autoupdate \
      >> "$LOGS/cloudflared.log" 2>&1 &
    for _ in $(seq 1 15); do
      URL="$(grep -Eo 'https://[A-Za-z0-9.-]+\.trycloudflare\.com' "$LOGS/cloudflared.log" 2>/dev/null | head -1 || true)"
      [ -n "$URL" ] && break
      cloudflared_running || break
      sleep 1
    done
    [ -n "$URL" ] && break
    if grep -q '429' "$LOGS/cloudflared.log" 2>/dev/null; then
      echo "[tunnel] rate-limited by Cloudflare; retrying in 20s"
      sleep 20
    else
      tail -n 5 "$LOGS/cloudflared.log"
      sleep 5
    fi
  done
fi

for _ in $(seq 1 40); do
  [ -n "$URL" ] && break
  URL="$(grep -Eo 'https://[A-Za-z0-9.-]+\.trycloudflare\.com' "$LOGS/cloudflared.log" 2>/dev/null | head -1 || true)"
  sleep 1
done

if [ -z "$URL" ]; then
  echo "[tunnel] no URL yet. Last log lines:"
  tail -n 50 "$LOGS/cloudflared.log"
  exit 1
fi

echo
echo "Public URL: $URL"
echo "Login:      see $DEPLOY/ACCESS.txt"
echo
echo "Waiting for the tunnel to become reachable from the public edge..."
public_code="000"
for _ in $(seq 1 30); do
  public_code="$(http_code "$URL/")"
  [ "$public_code" = "401" ] || [ "$public_code" = "200" ] && break
  sleep 2
done
echo "Public check: HTTP $public_code (401/200 = tunnel is live)"
if [ "$public_code" = "000" ] || [ "$public_code" = "530" ]; then
  echo "[warn] Public edge not reachable yet; give it another 10-30s, then retry the URL."
fi
