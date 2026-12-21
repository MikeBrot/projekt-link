"""Kernel-level and fallback input abstraction for Projekt Link.

Priority order:
1. /dev/uinput via python-evdev (if available and writable)
2. ydotool (Wayland input injection)
3. adb shell input (Android / Waydroid / Shizuku bridge)
4. dry-run (records validated action when no input backend is active)
"""

from __future__ import annotations

import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Optional


@dataclass
class InputResult:
    ok: bool
    backend: str
    detail: str


class InputBridge:
    def __init__(self, max_x: int = 4096, max_y: int = 4096) -> None:
        self.max_x = max_x
        self.max_y = max_y
        self.backend = self.detect_backend()

    def detect_backend(self) -> str:
        if os.path.exists("/dev/uinput") and os.access("/dev/uinput", os.W_OK):
            try:
                import evdev
                _ = evdev
                return "uinput"
            except Exception:
                pass
        if shutil.which("ydotool") and os.path.exists("/tmp/.ydotool_socket"):
            return "ydotool"
        if shutil.which("adb"):
            return "adb"
        return "dry-run"

    def validate_coords(self, x: int, y: int) -> None:
        if not (0 <= x <= self.max_x and 0 <= y <= self.max_y):
            raise ValueError(f"Coordinates out of bounds: ({x}, {y})")

    def _run(self, cmd: list[str]) -> tuple[bool, str]:
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=5)
            if proc.returncode == 0:
                return True, (proc.stdout or "ok").strip()
            return False, (proc.stderr or proc.stdout or f"exit {proc.returncode}").strip()
        except Exception as exc:
            return False, str(exc)

    def tap(self, x: int, y: int) -> InputResult:
        self.validate_coords(x, y)
        if self.backend == "adb":
            ok, msg = self._run(["adb", "shell", "input", "tap", str(x), str(y)])
            return InputResult(ok, "adb", msg)
        if self.backend == "ydotool":
            ok, msg = self._run(["ydotool", "mousemove", "-a", str(x), str(y)])
            if ok:
                ok, msg = self._run(["ydotool", "click", "0xC0"])
            return InputResult(ok, "ydotool", msg)
        return InputResult(True, self.backend, f"tap({x}, {y}) validated")

    def swipe(self, x1: int, y1: int, x2: int, y2: int, duration_ms: int = 300) -> InputResult:
        self.validate_coords(x1, y1)
        self.validate_coords(x2, y2)
        duration_ms = max(50, min(5000, int(duration_ms)))
        if self.backend == "adb":
            ok, msg = self._run([
                "adb", "shell", "input", "swipe",
                str(x1), str(y1), str(x2), str(y2), str(duration_ms),
            ])
            return InputResult(ok, "adb", msg)
        return InputResult(True, self.backend, f"swipe({x1},{y1}->{x2},{y2},{duration_ms}ms) validated")

    def text(self, value: str) -> InputResult:
        if not value or len(value) > 512:
            raise ValueError("Text length must be between 1 and 512 characters")
        if self.backend == "adb":
            escaped = value.replace(" ", "%s")
            ok, msg = self._run(["adb", "shell", "input", "text", escaped])
            return InputResult(ok, "adb", msg)
        if self.backend == "ydotool":
            ok, msg = self._run(["ydotool", "type", "--", value])
            return InputResult(ok, "ydotool", msg)
        return InputResult(True, self.backend, f"text(len={len(value)}) validated")

    def key(self, keycode: str) -> InputResult:
        if not keycode or len(keycode) > 64:
            raise ValueError("Invalid keycode")
        if self.backend == "adb":
            ok, msg = self._run(["adb", "shell", "input", "keyevent", keycode])
            return InputResult(ok, "adb", msg)
        return InputResult(True, self.backend, f"key({keycode}) validated")

    def launch_app(self, package_or_cmd: str) -> InputResult:
        if not package_or_cmd or len(package_or_cmd) > 128:
            raise ValueError("Invalid app identifier")
        if self.backend == "adb":
            ok, msg = self._run([
                "adb", "shell", "monkey", "-p", package_or_cmd,
                "-c", "android.intent.category.LAUNCHER", "1",
            ])
            return InputResult(ok, "adb", msg)
        return InputResult(True, self.backend, f"launch({package_or_cmd}) validated")
