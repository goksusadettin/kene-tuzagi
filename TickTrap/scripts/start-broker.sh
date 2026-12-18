#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONF_PATH="$(cd "$SCRIPT_DIR/../mqtt" && pwd)/mosquitto.conf"

if ! command -v mosquitto >/dev/null 2>&1; then
  echo "[TickTrap] HATA: mosquitto bulunamadı. Kurmak için: sudo apt install mosquitto" >&2
  exit 1
fi

echo "[TickTrap] Mosquitto başlatılıyor..."
echo "  Yapılandırma : $CONF_PATH"
echo "  TCP: 1883 | WebSocket: 9001"

exec mosquitto -c "$CONF_PATH" -v
