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
from fastapi.responses import HTMLResponse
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


DASHBOARD_HTML = """<!DOCTYPE html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Projekt Link — Omarchy Desktop Hub</title>
<style>
:root{--bg:#0b101b;--card:#131b2e;--b:#23314f;--fg:#f1f5f9;--m:#94a3b8;--c:#38bdf8;--g:#34d399;--r:#f87171;--y:#fbbf24}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font-family:system-ui,sans-serif;padding:20px;max-width:1080px;margin-inline:auto}
h1{margin:0 0 4px;font-size:24px;display:flex;align-items:center;gap:10px}
.sub{color:var(--m);font-size:13px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}
.card{background:var(--card);border:1px solid var(--b);border-radius:16px;padding:16px}
.lbl{font-size:11px;font-weight:700;letter-spacing:.9px;color:var(--c);text-transform:uppercase;margin-bottom:10px}
.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
button{background:#1c2944;color:var(--fg);border:1px solid var(--b);border-radius:10px;padding:9px 14px;font-weight:600;cursor:pointer}
button.c{border-color:var(--c);color:var(--c)}button.g{border-color:var(--g);color:var(--g)}button.r{border-color:var(--r);color:var(--r)}
pre{background:#080c15;border:1px solid var(--b);border-radius:10px;padding:10px;font-size:12px;color:#cbd5e1;white-space:pre-wrap;max-height:220px;overflow:auto}
a{color:var(--c);text-decoration:none}
.pill{display:inline-block;padding:3px 10px;border-radius:999px;font-size:12px;font-weight:700;background:rgba(52,211,153,.16);color:var(--g)}
.pill.kill{background:rgba(248,113,113,.2);color:var(--r)}
</style></head><body>
<h1>◈ Projekt Link <span id="pill" class="pill">ONLINE</span></h1>
<div class="sub">Omarchy Desktop Hub · Link-Layer Daemon (127.0.0.1:8765) · Waydroid &amp; Handy-Sync</div>
<div class="grid">
  <div class="card">
    <div class="lbl">Link-Layer Daemon</div>
    <div id="hbox">Lade Status…</div>
    <div class="row">
      <button class="r" id="kbtn" onclick="toggleKill()">Kill-Switch</button>
      <button class="c" onclick="pingScreen()">GET /screen</button>
      <button class="g" onclick="connectWs()">WebSocket</button>
    </div>
  </div>
  <div class="card">
    <div class="lbl">Architektur &amp; Open-Source Stack</div>
    <div style="font-size:13px;line-height:1.6;color:var(--m)">
      1. Overlay &amp; Voice (Android / GTK4 / Omarchy)<br>
      2. Link-Layer Daemon (FastAPI + WebSocket IPC)<br>
      3. Lokale KI / VLM (Ollama / llama.cpp)<br>
      4. Perception &amp; Action (scrcpy, OmniParser, uinput, ydotool, ADB, Frida)<br>
      5. Waydroid Container &amp; Omarchy Host
    </div>
    <div class="row">
      <a href="https://github.com/MikeBrot/projekt-link" target="_blank"><button class="c">GitHub Projekt Link</button></a>
      <a href="https://github.com/MikeBrot" target="_blank"><button>@MikeBrot</button></a>
    </div>
  </div>
</div>
<div class="card" style="margin-top:14px">
  <div class="lbl">Live Event-Log</div>
  <pre id="log">Bereit.</pre>
</div>
<script>
let killOn=false,ws=null;
function log(m){const e=document.getElementById('log');e.textContent='['+new Date().toTimeString().slice(0,8)+'] '+m+'\\n'+e.textContent.slice(0,3000);}
async function refresh(){
  const r=await fetch('/health');const d=await r.json();killOn=!!d.kill_switch;
  document.getElementById('hbox').innerHTML='PID <b>'+d.pid+'</b> · Uptime '+d.uptime_s+'s · Backend <b>'+d.backend+'</b> · WS Clients '+d.ws_clients;
  const p=document.getElementById('pill');p.textContent=killOn?'KILL-SWITCH':'ONLINE';p.className='pill'+(killOn?' kill':'');
  document.getElementById('kbtn').textContent=killOn?'Kill-Switch loesen':'Kill-Switch aktivieren';
}
async function toggleKill(){const r=await fetch('/kill-switch',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:!killOn})});log(await r.text());refresh();}
async function pingScreen(){const r=await fetch('/screen');log(await r.text());}
function connectWs(){if(ws)ws.close();ws=new WebSocket('ws://127.0.0.1:8765/ws');ws.onopen=()=>{log('WS verbunden');ws.send(JSON.stringify({type:'ping',client:'omarchy-desktop'}));};ws.onmessage=e=>log('WS: '+e.data);}
refresh();setInterval(refresh,5000);
</script></body></html>"""


@app.get("/", response_class=HTMLResponse)
async def dashboard() -> str:
    return DASHBOARD_HTML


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
