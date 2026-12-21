# Projekt Link — Eigener AI-Launcher auf Omalauncher-Basis

**Projekt Link** ist ein vollständiger, eigenständiger Android-Launcher auf Basis von [Omalauncher](https://github.com/SimonSchubert/omalauncher) (FOSS-Build), erweitert um den modularen **Link-Layer Daemon**, die **Input-Bridge**, die **Overlay-Spezifikation** und die vorinstallierte **Projekt Link App** im App-Drawer.

## Enthaltene Features

- **Vollwertiger Android-Launcher** (`de.projektlink.omalauncher`, parallel neben Omalauncher installierbar)
- **Arch Linux ARM (proot)** + **Wayland GUI-Fenster** + **Ghostty GPU-Terminal** + **Sherpa Offline-Voice**
- **OWL Widget- & App-Engine** (inkl. vorinstallierter `projekt-link.owl` App mit GitHub-Hub, 15 Stack-Projekten, Architektur-Ansicht & Coding-Agent Master-Prompt)
- **Link-Layer Daemon (`link-daemon/`)**: FastAPI + WebSocket IPC (`127.0.0.1:8765`, `/tmp/link.sock`) mit Rate-Limiting, Koordinaten-Validierung und Kill-Switch
- **Input-Bridge (`link-input/`)**: Abstraktion für `/dev/uinput`, `ydotool` und `adb shell input`
- **Floating-Overlay (`link-overlay/`)**: Spezifikation für Android `TYPE_APPLICATION_OVERLAY` / GTK4 Layer-Shell
- **Automatischer APK-Build via GitHub Actions**: Jeder Push auf `main` baut und signiert automatisch `ProjektLink-Launcher.apk` (FOSS Release) und veröffentlicht sie unter Releases.

## Lizenz & Urheberschaft

- Basiert auf Omalauncher (siehe `LICENSE` & `THIRD_PARTY.md`).
- Projekt Link Erweiterungen: Maik (`@MikeBrot`) & AI-Co-Engineer (MIT).
