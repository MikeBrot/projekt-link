# link-overlay (Floating-Bubble-UI)

Spezifikation für das Overlay-Modul von Projekt Link:

- **Android-Variante:** Kotlin Foreground-Service mit `SYSTEM_ALERT_WINDOW` (`WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY`), Push-to-Talk Voice-Button, Status-Ring (Think / Act / Observe) und sofortigem Kill-Switch.
- **Linux/Wayland-Variante:** GTK4 Layer-Shell (`gtk4-layer-shell`) oder Omalauncher OWL-App/Panel (`~/.config/omalauncher/widgets/projekt-link.owl`).
- **IPC-Verbindung:** `ws://127.0.0.1:8765/ws` oder Unix-Domain-Socket `/tmp/link.sock`.
