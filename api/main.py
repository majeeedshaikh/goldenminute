"""FastAPI service: MJPEG video, live metrics over WebSocket, session control.

    uvicorn api.main:app --host 0.0.0.0 --port 8000

Then open http://localhost:8000 on the laptop. Unity connects to
ws://<laptop-ip>:8000/ws and receives exactly docs/contract.json.

Bind to 0.0.0.0 so the phone can reach it -- but put both devices on a
PHONE HOTSPOT, never GIKI wifi.
"""
from __future__ import annotations

import asyncio
import json
import os
import threading
import time
from typing import List, Optional

import cv2
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse

from engine.features import Zones
from engine.pipeline import Processor
from engine.viz import draw_hands, draw_hud, draw_zones

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web")
SESSIONS = os.path.join(ROOT, "data", "sessions")
ZONES_PATH = os.path.join(ROOT, "data", "zones.json")

app = FastAPI(title="Golden Minute")

# Serve the recorded Urdu clips. Missing files simply 404 and the client
# falls back to browser speech, so this works before anything is recorded.
from fastapi.staticfiles import StaticFiles  # noqa: E402
_AUDIO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "audio")
os.makedirs(_AUDIO, exist_ok=True)
app.mount("/audio", StaticFiles(directory=_AUDIO), name="audio")


class CameraWorker(threading.Thread):
    """Owns the camera and the processor. One thread, one source of truth."""

    daemon = True

    def __init__(self, camera: int = 0, width: int = 1280, height: int = 720):
        super().__init__()
        zones = Zones.load(ZONES_PATH) if os.path.exists(ZONES_PATH) else Zones()
        self.proc = Processor(zones=zones, session_dir=SESSIONS)
        self.camera = camera
        self.width = width
        self.height = height
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self._jpeg: Optional[bytes] = None
        self.metrics: dict = {"state": "IDLE", "hands_visible": False}
        self.error: Optional[str] = None

    def run(self) -> None:
        cap = cv2.VideoCapture(self.camera)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        if not cap.isOpened():
            self.error = "camera unavailable - check macOS camera permissions"
            return
        try:
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok:
                    time.sleep(0.01)
                    continue
                frame = cv2.flip(frame, 1)
                try:
                    metrics, obs = self.proc.process(frame, time.monotonic())
                except Exception as exc:  # keep the stream alive
                    self.error = str(exc)
                    continue
                draw_hands(frame, obs)
                draw_zones(frame, self.proc.zones)
                draw_hud(frame, metrics)
                ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 75])
                with self._lock:
                    self.metrics = metrics
                    if ok:
                        self._jpeg = buf.tobytes()
        finally:
            cap.release()
            self.proc.close()

    def stop(self) -> None:
        self._stop.set()

    def jpeg(self) -> Optional[bytes]:
        with self._lock:
            return self._jpeg

    def snapshot(self) -> dict:
        with self._lock:
            return dict(self.metrics)


worker: Optional[CameraWorker] = None


@app.on_event("startup")
def _startup() -> None:
    global worker
    worker = CameraWorker(int(os.environ.get("GM_CAMERA", "0")))
    worker.start()


@app.on_event("shutdown")
def _shutdown() -> None:
    if worker:
        worker.stop()


@app.get("/")
def index():
    return FileResponse(os.path.join(WEB, "index.html"))


@app.get("/drill")
def drill():
    return FileResponse(os.path.join(WEB, "drill.html"))


@app.get("/dashboard")
def dashboard():
    return FileResponse(os.path.join(WEB, "dashboard.html"))


@app.get("/video")
def video():
    def gen():
        boundary = b"--frame\r\nContent-Type: image/jpeg\r\n\r\n"
        while True:
            j = worker.jpeg() if worker else None
            if j:
                yield boundary + j + b"\r\n"
            time.sleep(1 / 25)

    return StreamingResponse(
        gen(), media_type="multipart/x-mixed-replace; boundary=frame"
    )


@app.websocket("/ws")
async def ws(sock: WebSocket):
    await sock.accept()
    try:
        while True:
            if worker:
                await sock.send_text(json.dumps(worker.snapshot()))
            await asyncio.sleep(0.1)  # 10 Hz, matches the contract
    except WebSocketDisconnect:
        return
    except Exception:
        return


@app.post("/api/birth")
def birth(trainee: str = "unknown"):
    if not worker:
        return JSONResponse({"error": "not ready"}, status_code=503)
    if not worker.proc.zones.ready:
        return JSONResponse({"error": "calibrate zones first"}, status_code=400)
    return {"session_id": worker.proc.start_session(trainee)}


@app.post("/api/end")
def end():
    if not worker:
        return JSONResponse({"error": "not ready"}, status_code=503)
    path = worker.proc.stop_session()
    return {"saved": path}


@app.post("/api/reset")
def reset():
    if worker:
        worker.proc.sm.reset()
    return {"ok": True}


@app.post("/api/calibrate")
async def calibrate(payload: dict):
    """{"name": "HEAD"|"TORSO"|"FEET", "x": 0.5, "y": 0.4} or {"clear": true}"""
    if not worker:
        return JSONResponse({"error": "not ready"}, status_code=503)
    if payload.get("clear"):
        worker.proc.zones.clear()
        return {"ok": True, "next": worker.proc.zones.next_unset()}
    name = payload.get("name")
    if name not in Zones.ORDER:
        return JSONResponse({"error": "bad zone name"}, status_code=400)
    worker.proc.zones.set(name, float(payload["x"]), float(payload["y"]))
    if worker.proc.zones.ready:
        os.makedirs(os.path.dirname(ZONES_PATH), exist_ok=True)
        worker.proc.zones.save(ZONES_PATH)
    return {"ok": True, "next": worker.proc.zones.next_unset()}


@app.get("/api/sessions")
def sessions() -> List[dict]:
    if not os.path.isdir(SESSIONS):
        return []
    out = []
    for name in sorted(os.listdir(SESSIONS)):
        if not name.endswith(".json"):
            continue
        try:
            with open(os.path.join(SESSIONS, name)) as f:
                out.append(json.load(f))
        except Exception:
            continue
    return out


@app.get("/api/health")
def health():
    return {
        "camera_error": worker.error if worker else "no worker",
        "zones_ready": worker.proc.zones.ready if worker else False,
    }
