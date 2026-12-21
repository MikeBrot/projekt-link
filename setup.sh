#!/usr/bin/env bash
set -euo pipefail

echo "=== Projekt Link Setup (Arch / Omarchy) ==="
pacman -S --needed --noconfirm python python-fastapi uvicorn python-pydantic python-httpx python-websockets jq github-cli || true
mkdir -p /root/projekt-link/refs
echo "Ready. Start daemon with: /usr/local/bin/projekt-link-ctl daemon start"
