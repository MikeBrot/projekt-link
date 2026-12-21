#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_HOME="${HOME}/.local/share/projekt-link"
BIN_DIR="${HOME}/.local/bin"
APPS_DIR="${HOME}/.local/share/applications"
ICON_DIR="${HOME}/.local/share/icons/hicolor/scalable/apps"
SYSTEMD_DIR="${HOME}/.config/systemd/user"
WIDGETS_DIR="${HOME}/.config/omarchy-widgets"

say() {
  if command -v gum >/dev/null 2>&1; then
    gum style --foreground 81 --bold "$1"
  else
    printf "\033[1;36m==> %s\033[0m\n" "$1"
  fi
}

say "Projekt Link — Omarchy Desktop Installer (Surface / Arch Linux)"

if command -v pacman >/dev/null 2>&1; then
  say "Pruefe benoetigte Arch-Pakete..."
  PKGS=(python python-fastapi uvicorn python-pydantic python-httpx python-websockets jq github-cli ydotool android-tools)
  MISSING=()
  for p in "${PKGS[@]}"; do
    if ! pacman -Qi "$p" >/dev/null 2>&1; then
      MISSING+=("$p")
    fi
  done
  if [ "${#MISSING[@]}" -gt 0 ]; then
    say "Installiere fehlende Pakete: ${MISSING[*]}"
    if [ "$(id -u)" -eq 0 ]; then
      pacman -S --needed --noconfirm "${MISSING[@]}" || true
    else
      sudo pacman -S --needed --noconfirm "${MISSING[@]}" || true
    fi
  fi
fi

say "Kopiere Projekt Link Dateien nach ${APP_HOME}..."
mkdir -p "${APP_HOME}" "${BIN_DIR}" "${APPS_DIR}" "${ICON_DIR}" "${SYSTEMD_DIR}" "${WIDGETS_DIR}"
cp -a "${SCRIPT_DIR}/payload/link-daemon" "${APP_HOME}/"
cp -a "${SCRIPT_DIR}/payload/link-input" "${APP_HOME}/"
cp -a "${SCRIPT_DIR}/payload/link-overlay" "${APP_HOME}/"
cp -f "${SCRIPT_DIR}/payload/MASTER-PROMPT.md" "${APP_HOME}/"
cp -f "${SCRIPT_DIR}/payload/README.md" "${APP_HOME}/"
cp -f "${SCRIPT_DIR}/payload/requirements.txt" "${APP_HOME}/"
cp -f "${SCRIPT_DIR}/payload/projekt-link.owl" "${WIDGETS_DIR}/projekt-link.owl"
cp -f "${SCRIPT_DIR}/projekt-link.svg" "${ICON_DIR}/projekt-link.svg"

cat << 'LAUNCHER_EOF' > "${BIN_DIR}/projekt-link-desktop"
#!/usr/bin/env bash
set -euo pipefail
URL="http://127.0.0.1:8765"
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user start projekt-link-daemon.service >/dev/null 2>&1 || true
fi
if command -v omarchy-launch-webapp >/dev/null 2>&1; then
  exec omarchy-launch-webapp "${URL}"
elif command -v xdg-open >/dev/null 2>&1; then
  exec xdg-open "${URL}"
else
  echo "Projekt Link Daemon laeuft auf ${URL}"
fi
LAUNCHER_EOF
chmod +x "${BIN_DIR}/projekt-link-desktop"

cat << DESKTOP_EOF > "${APPS_DIR}/projekt-link.desktop"
[Desktop Entry]
Type=Application
Version=1.0
Name=Projekt Link
GenericName=AI-Launcher & Container-Bridge
Comment=Projekt Link Desktop Hub, Link-Layer Daemon, GitHub Stack & Omarchy Sync
Exec=${BIN_DIR}/projekt-link-desktop
Icon=projekt-link
Terminal=false
Categories=Development;System;Utility;
StartupNotify=true
DESKTOP_EOF
chmod +x "${APPS_DIR}/projekt-link.desktop"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "${APPS_DIR}" >/dev/null 2>&1 || true
fi

if command -v omarchy >/dev/null 2>&1; then
  say "Installiere Omalauncher-Plugin fuer Omarchy (Widgets & Handy-Sync)..."
  omarchy plugin add https://github.com/SimonSchubert/omalauncher-omarchy-plugin.git --enable || true
fi

if command -v systemctl >/dev/null 2>&1 && systemctl --user status >/dev/null 2>&1; then
  say "Aktiviere Projekt Link Daemon als systemd User-Service..."
  cp -f "${SCRIPT_DIR}/projekt-link-daemon.service" "${SYSTEMD_DIR}/projekt-link-daemon.service"
  systemctl --user daemon-reload
  systemctl --user enable --now projekt-link-daemon.service || true
fi

say "Installation abgeschlossen!"
echo "Projekt Link findest du jetzt im Omarchy App-Launcher (Super+Space) und in deiner Omarchy Widget-Leiste."
echo "Daemon-API & Dashboard: http://127.0.0.1:8765"
