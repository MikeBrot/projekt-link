Du bist ein Senior Systems-, Linux- & Android-Engineer. Entwickle das modulare Open-Source-Projekt Link – eine KI-gestützte Launcher- und Automatisierungs-Brücke zwischen einem Linux-Host (Arch Linux / Omarchy + Waydroid) und Android-Anwendungen.

Komponenten:
- link-daemon (Python/FastAPI + WebSocket IPC): /tmp/link.sock, ws://127.0.0.1:8765, Endpunkte GET /screen, POST /action/tap, POST /action/swipe, POST /action/text, POST /action/key, POST /app/launch.
- link-input (Kernel-nahe Eingabe-Abstraktion): /dev/uinput via python-evdev, Fallback ydotool / Shizuku / adb shell input.
- link-overlay (Floating-Bubble-UI): Kotlin Foreground-Service (SYSTEM_ALERT_WINDOW, TYPE_APPLICATION_OVERLAY) oder GTK4 Layer-Shell.
- Automatisierungs-Loop (Think-Act-Observe): Striktes JSON-Tool-Calling für lokale VLMs (Ollama), Rate-Limiting, Koordinaten-Validierung und Kill-Switch.
- Setup: Vollständige Projektstruktur (link-daemon/, link-input/, link-overlay/), requirements.txt, build.gradle.kts, setup.sh.
