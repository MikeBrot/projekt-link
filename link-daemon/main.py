"""Projekt Link — Link-Layer Daemon (FastAPI + WebSocket IPC).

Runs on http://127.0.0.1:8765 (and ws://127.0.0.1:8765/ws) with safety controls:
- Strict Pydantic coordinate & payload validation
- Token-bucket rate limiting
- Global kill-switch endpoint
- Pluggable InputBridge (uinput / ydotool / adb / dry-run)
"""

from __future__ import annotations

import importlib.util
import os
import sys
import time
from collections import deque
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parent.parent
BRIDGE_PATH = ROOT_DIR / "link-input" / "input_bridge.py"
spec = importlib.util.spec_from_file_location("link_input_bridge", BRIDGE_PATH)
assert spec and spec.loader
bridge_mod = importlib.util.module_from_spec(spec)
sys.modules["link_input_bridge"] = bridge_mod
spec.loader.exec_module(bridge_mod)

InputBridge = bridge_mod.InputBridge

app = FastAPI(title="Projekt Link Daemon", version="0.1.0")
bridge = InputBridge()

STARTED_AT = time.time()
KILL_SWITCH = False
ACTION_TIMESTAMPS: deque[float] = deque(maxlen=60)
MAX_ACTIONS_PER_MINUTE = 30
RECENT_EVENTS: deque[dict[str, Any]] = deque(maxlen=50)
WS_CLIENTS: set[WebSocket] = set()


def _guard_action() -> None:
    if KILL_SWITCH:
        raise HTTPException(status_code=423, detail="Kill-Switch active: all actions blocked")
    now = time.time()
    while ACTION_TIMESTAMPS and now - ACTION_TIMESTAMPS[0] > 60.0:
        ACTION_TIMESTAMPS.popleft()
    if len(ACTION_TIMESTAMPS) >= MAX_ACTIONS_PER_MINUTE:
        raise HTTPException(status_code=429, detail="Rate limit exceeded")
    ACTION_TIMESTAMPS.append(now)


async def _broadcast(event: dict[str, Any]) -> None:
    RECENT_EVENTS.append(event)
    dead = []
    for ws in list(WS_CLIENTS):
        try:
            await ws.send_json(event)
        except Exception:
            dead.append(ws)
    for ws in dead:
        WS_CLIENTS.discard(ws)


class TapRequest(BaseModel):
    x: int = Field(ge=0, le=4096)
    y: int = Field(ge=0, le=4096)


class SwipeRequest(BaseModel):
    x1: int = Field(ge=0, le=4096)
    y1: int = Field(ge=0, le=4096)
    x2: int = Field(ge=0, le=4096)
    y2: int = Field(ge=0, le=4096)
    duration_ms: int = Field(default=300, ge=50, le=5000)


class TextRequest(BaseModel):
    text: str = Field(min_length=1, max_length=512)


class KeyRequest(BaseModel):
    key: str = Field(min_length=1, max_length=64)


class AppLaunchRequest(BaseModel):
    target: str = Field(min_length=1, max_length=128)


class KillSwitchRequest(BaseModel):
    enabled: bool


@app.get("/health")
async def health() -> dict[str, Any]:
    return {
        "ok": True,
        "service": "projekt-link-daemon",
        "version": "0.1.0",
        "uptime_s": int(time.time() - STARTED_AT),
        "backend": bridge.backend,
        "kill_switch": KILL_SWITCH,
        "ws_clients": len(WS_CLIENTS),
        "socket_path": "/tmp/link.sock",
        "pid": os.getpid(),
    }


@app.get("/screen")
async def get_screen() -> dict[str, Any]:
    return {
        "ok": True,
        "timestamp": int(time.time()),
        "backend": bridge.backend,
        "capture_sources": ["scrcpy-server", "MediaProjection", "AccessibilityService", "OmniParser"],
        "recent_events": list(RECENT_EVENTS)[-10:],
    }


@app.post("/action/tap")
async def action_tap(req: TapRequest) -> dict[str, Any]:
    _guard_action()
    res = bridge.tap(req.x, req.y)
    payload = {"type": "tap", "x": req.x, "y": req.y, "ok": res.ok, "backend": res.backend, "detail": res.detail, "ts": int(time.time())}
    await _broadcast(payload)
    return payload


@app.post("/action/swipe")
async def action_swipe(req: SwipeRequest) -> dict[str, Any]:
    _guard_action()
    res = bridge.swipe(req.x1, req.y1, req.x2, req.y2, req.duration_ms)
    payload = {"type": "swipe", "ok": res.ok, "backend": res.backend, "detail": res.detail, "ts": int(time.time())}
    await _broadcast(payload)
    return payload


@app.post("/action/text")
async def action_text(req: TextRequest) -> dict[str, Any]:
    _guard_action()
    res = bridge.text(req.text)
    payload = {"type": "text", "length": len(req.text), "ok": res.ok, "backend": res.backend, "detail": res.detail, "ts": int(time.time())}
    await _broadcast(payload)
    return payload


@app.post("/action/key")
async def action_key(req: KeyRequest) -> dict[str, Any]:
    _guard_action()
    res = bridge.key(req.key)
    payload = {"type": "key", "key": req.key, "ok": res.ok, "backend": res.backend, "detail": res.detail, "ts": int(time.time())}
    await _broadcast(payload)
    return payload


@app.post("/app/launch")
async def action_launch(req: AppLaunchRequest) -> dict[str, Any]:
    _guard_action()
    res = bridge.launch_app(req.target)
    payload = {"type": "launch", "target": req.target, "ok": res.ok, "backend": res.backend, "detail": res.detail, "ts": int(time.time())}
    await _broadcast(payload)
    return payload


@app.post("/kill-switch")
async def set_kill_switch(req: KillSwitchRequest) -> dict[str, Any]:
    global KILL_SWITCH
    KILL_SWITCH = req.enabled
    payload = {"type": "kill_switch", "enabled": KILL_SWITCH, "ts": int(time.time())}
    await _broadcast(payload)
    return payload


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket) -> None:
    await ws.accept()
    WS_CLIENTS.add(ws)
    await ws.send_json({"type": "hello", "service": "projekt-link-daemon", "kill_switch": KILL_SWITCH})
    try:
        while True:
            msg = await ws.receive_json()
            await ws.send_json({"type": "ack", "received": msg, "ts": int(time.time())})
    except WebSocketDisconnect:
        WS_CLIENTS.discard(ws)
