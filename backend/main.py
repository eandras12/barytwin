"""FastAPI REST + WebSocket backend for TwinForge 3D Vertical Slice 1."""

from __future__ import annotations

import asyncio
import logging
import os
from typing import Any, Dict, List, Optional, Set

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from backend.hardware.mock_hardware import list_profiles
from backend.models import (
    DigitalTwinResult,
    HealthResponse,
    ProfileInfo,
    ScanRequest,
    TelemetryFrame,
)
from backend.pipeline.orchestrator import run_mock_scan


def _get_cors_origins() -> List[str]:
    raw = os.getenv("TWINFORGE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


app = FastAPI(
    title="TwinForge 3D Backend",
    version="1.6.0-vs1",
    description="Real2Sim Physical Digital Twin Scanner API (Vertical Slice 1 - Mock Mode).",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class TelemetryConnectionManager:
    """Manages active WebSocket telemetry subscribers."""

    def __init__(self) -> None:
        self._connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._connections.discard(websocket)

    async def broadcast_json(self, payload: Dict[str, Any]) -> None:
        dead: List[WebSocket] = []
        for ws in list(self._connections):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._connections.discard(ws)


logger = logging.getLogger("twinforge.backend")
ws_manager = TelemetryConnectionManager()
_scan_lock = asyncio.Lock()
_latest_twin: Optional[DigitalTwinResult] = None


@app.get("/api/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    return HealthResponse()


@app.get("/api/profiles", response_model=List[ProfileInfo])
async def get_profiles() -> List[ProfileInfo]:
    return list_profiles()


@app.post("/api/scan/run", response_model=DigitalTwinResult)
async def post_scan_run(request: ScanRequest) -> DigitalTwinResult:
    global _latest_twin
    async with _scan_lock:
        result = await run_mock_scan(
            profile_id=request.profile_id,
            surface=request.surface,
            seed=request.seed,
            telemetry_callback=None,
            step_delay_s=0.0,
        )
        _latest_twin = result
        return result


@app.get("/api/twin/latest", response_model=DigitalTwinResult)
async def get_twin_latest() -> DigitalTwinResult:
    global _latest_twin
    if _latest_twin is None:
        async with _scan_lock:
            if _latest_twin is None:
                _latest_twin = await run_mock_scan(
                    profile_id="trick_cube",
                    surface="acrylic",
                    seed=42,
                    telemetry_callback=None,
                    step_delay_s=0.0,
                )
    return _latest_twin


@app.websocket("/ws/telemetry")
async def websocket_telemetry(websocket: WebSocket) -> None:
    global _latest_twin
    await ws_manager.connect(websocket)
    try:
        while True:
            message = await websocket.receive_json()
            action = message.get("action")
            if action == "start_scan":
                try:
                    req = ScanRequest(
                        profile_id=message.get("profile_id", "trick_cube"),
                        surface=message.get("surface", "acrylic"),
                        seed=int(message.get("seed", 42)),
                    )
                except (ValidationError, ValueError, TypeError) as exc:
                    await websocket.send_json({"type": "error", "message": str(exc)})
                    continue

                if _scan_lock.locked():
                    await websocket.send_json(
                        {"type": "error", "message": "A scan is already in progress."}
                    )
                    continue

                async def _broadcast_frame(frame: TelemetryFrame) -> None:
                    await ws_manager.broadcast_json(frame.model_dump())

                async with _scan_lock:
                    result = await run_mock_scan(
                        profile_id=req.profile_id,
                        surface=req.surface,
                        seed=req.seed,
                        telemetry_callback=_broadcast_frame,
                        step_delay_s=0.015,
                    )
                    _latest_twin = result
                    await ws_manager.broadcast_json(
                        {
                            "type": "scan_complete",
                            "result": result.model_dump(),
                        }
                    )
            else:
                await websocket.send_json(
                    {"type": "error", "message": f"Unsupported action: {action}"}
                )
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket)
    except Exception as exc:
        logger.warning("WebSocket telemetry error: %s", exc)
        ws_manager.disconnect(websocket)
