#!/usr/bin/env bash
# Stop the local trial stack. Only touches this demo's processes:
#   - whatever listens on TCP :8000 (the trial backend)
#   - caddy.exe and cloudflared.exe started by start_trial.sh
set -u

echo "[backend] stopping process on :8000"
for pid in $(netstat -ano | grep -E 'LISTENING' | grep -E '[:.]8000[[:space:]]' | awk '{print $NF}' | sort -u); do
  taskkill //F //PID "$pid" >/dev/null 2>&1 && echo "  killed PID $pid"
done

for image in caddy.exe cloudflared.exe; do
  if tasklist //FI "IMAGENAME eq $image" 2>/dev/null | grep -qi "$image"; then
    echo "[$image] stopping"
    taskkill //F //IM "$image" >/dev/null 2>&1
  fi
done

echo "Stopped. (MySQL service is left running.)"
