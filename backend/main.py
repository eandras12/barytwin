"""FastAPI REST + WebSocket backend for BaryTwin (V1.6)."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import logging
import math
import os
import re
import time
from typing import Any, AsyncIterator, Dict, List, Literal, Optional, Set

from fastapi import FastAPI, HTTPException, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from backend.hardware.mock_hardware import list_profiles
from backend.hardware.serial_bridge import (
    DEFAULT_TIMEOUT_S,
    PySerialTransport,
    SerialHardwareBridge,
    SerialRpcError,
    is_allowed_serial_port,
    list_serial_ports,
)
from backend.models import (
    DigitalTwinResult,
    HardwareCalibrationResponse,
    HardwareMode,
    HardwareModeRequest,
    HardwareModeResponse,
    HardwareStatusResponse,
    HealthResponse,
    ProfileId,
    ProfileInfo,
    ScanRequest,
    SurfaceType,
    TelemetryFrame,
)
from backend.pipeline.exporter import export_glb, export_hull_stl, export_mjcf, export_urdf
from backend.pipeline.orchestrator import (
    CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M,
    CAD_HARDWARE_MAG_SENSOR_AZIMUTH_DEG,
    CAD_HARDWARE_Z_HOME_OFFSET_MM,
    MagneticBaselineMap,
    TelemetryCallback,
    TiltTareMap,
    calibrate_empty_table_magnetic_baseline,
    calibrate_empty_table_tilt_tare,
    run_mock_scan,
    run_serial_scan,
)
from backend.hardware.mock_hardware import LOAD_CELL_Z_OFFSET_M


logger = logging.getLogger("barytwin.backend")


def _parse_float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        val = float(raw.strip())
    except ValueError:
        logger.warning("Ignoring invalid float env %s=%r; using default %.5f", name, raw, default)
        return default
    return val if math.isfinite(val) else default


def _get_cors_origins() -> List[str]:
    raw = os.getenv("BARYTWIN_CORS_ORIGINS") or os.getenv("TWINFORGE_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173")
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["http://localhost:5173", "http://127.0.0.1:5173"]


@asynccontextmanager
async def _lifespan(_app: FastAPI) -> AsyncIterator[None]:
    env_mode = (
        os.getenv("BARYTWIN_HARDWARE_MODE")
        or os.getenv("TWINFORGE_HARDWARE_MODE")
        or "mock"
    ).strip().lower()
    env_port = (
        os.getenv("BARYTWIN_SERIAL_PORT")
        or os.getenv("TWINFORGE_SERIAL_PORT")
        or ""
    ).strip() or None
    if env_mode == "serial" and env_port:
        await hardware_manager.set_mode(HardwareModeRequest(mode="serial", port=env_port))
    try:
        yield
    finally:
        await asyncio.to_thread(hardware_manager._close_bridge_sync)


app = FastAPI(
    title="BaryTwin Backend",
    version="1.6.0",
    description="Real2Sim Physical Digital Twin Scanner API (Mock + ESP32-S3 Serial + OpenCV Flow + AI Inspector).",
    lifespan=_lifespan,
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


class HardwareModeManager:
    """Thread-safe / async-safe manager for switching between Mock and ESP32-S3 Serial modes."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self.mode: HardwareMode = "mock"
        self.active_port: Optional[str] = None
        self.bridge: Optional[SerialHardwareBridge] = None
        self.tilt_tare_map: Optional[TiltTareMap] = None
        self.magnetic_baseline_map: Optional[MagneticBaselineMap] = None

    @property
    def connected(self) -> bool:
        return bool(self.mode == "serial" and self.bridge is not None and self.bridge.is_open)

    @property
    def calibrated(self) -> bool:
        return bool(
            self.connected
            and self.tilt_tare_map is not None
            and self.magnetic_baseline_map is not None
        )

    def _clear_calibration(self) -> None:
        self.tilt_tare_map = None
        self.magnetic_baseline_map = None

    def _close_bridge_sync(self) -> None:
        self._clear_calibration()
        if self.bridge is not None:
            try:
                self.bridge.close()
            except Exception:
                pass
            self.bridge = None

    def _open_serial_sync(self, port: str) -> SerialHardwareBridge:
        transport = PySerialTransport(port=port, timeout_s=DEFAULT_TIMEOUT_S)
        bridge = SerialHardwareBridge(transport=transport, timeout_s=DEFAULT_TIMEOUT_S)
        try:
            # Verify live ESP32-S3 NDJSON protocol handshake (retry once if USB-CDC boot banner arrived)
            try:
                bridge.read_sensors()
            except SerialRpcError as first_exc:
                if first_exc.status_code != "INVALID_JSON":
                    raise
                time.sleep(0.05)
                transport.reset_input_buffer()
                bridge.read_sensors()
        except Exception:
            bridge.close()
            raise
        return bridge

    async def get_status(self) -> HardwareStatusResponse:
        ports = await asyncio.to_thread(list_serial_ports)
        return HardwareStatusResponse(
            mode=self.mode,
            active_port=self.active_port,
            connected=self.connected,
            calibrated=self.calibrated,
            available_ports=ports,
        )

    async def set_mode(self, req: HardwareModeRequest) -> HardwareModeResponse:
        async with self._lock:
            if req.mode == "mock":
                await asyncio.to_thread(self._close_bridge_sync)
                self.mode = "mock"
                self.active_port = None
                return HardwareModeResponse(
                    mode="mock",
                    active_port=None,
                    connected=False,
                    fallback_used=False,
                    message="Switched to deterministic Mock Hardware mode.",
                )

            port = (req.port or "").strip()
            if not port:
                await asyncio.to_thread(self._close_bridge_sync)
                self.mode = "mock"
                self.active_port = None
                return HardwareModeResponse(
                    mode="mock",
                    active_port=None,
                    connected=False,
                    fallback_used=True,
                    message="No serial port specified; safely remaining in Mock Hardware mode.",
                )

            enumerated = await asyncio.to_thread(list_serial_ports)
            available_devices = [p.device for p in enumerated]
            if not is_allowed_serial_port(port, available_devices):
                await asyncio.to_thread(self._close_bridge_sync)
                self.mode = "mock"
                self.active_port = None
                return HardwareModeResponse(
                    mode="mock",
                    active_port=None,
                    connected=False,
                    fallback_used=True,
                    message=(
                        f"Rejected port '{port}' (not an enumerated USB-CDC ESP32-S3 device); "
                        "safely remaining in Mock Hardware mode."
                    ),
                )

            await asyncio.to_thread(self._close_bridge_sync)
            try:
                bridge = await asyncio.to_thread(self._open_serial_sync, port)
                self.bridge = bridge
                self.mode = "serial"
                self.active_port = port
                return HardwareModeResponse(
                    mode="serial",
                    active_port=port,
                    connected=True,
                    fallback_used=False,
                    message=f"Connected to ESP32-S3 serial hardware on {port}.",
                )
            except Exception as exc:
                self.bridge = None
                self.mode = "mock"
                self.active_port = None
                logger.warning("Failed to open serial port '%s': %s", port, exc)
                return HardwareModeResponse(
                    mode="mock",
                    active_port=None,
                    connected=False,
                    fallback_used=True,
                    message=f"Could not open serial port '{port}'; safely fell back to Mock Hardware mode.",
                )


ws_manager = TelemetryConnectionManager()
hardware_manager = HardwareModeManager()
_scan_lock = asyncio.Lock()
_latest_twin: Optional[DigitalTwinResult] = None


@app.get("/api/health", response_model=HealthResponse)
async def get_health() -> HealthResponse:
    return HealthResponse(mode=hardware_manager.mode)


@app.get("/api/hardware/ports", response_model=HardwareStatusResponse)
async def get_hardware_ports() -> HardwareStatusResponse:
    return await hardware_manager.get_status()


@app.post("/api/hardware/mode", response_model=HardwareModeResponse)
async def post_hardware_mode(request: HardwareModeRequest) -> HardwareModeResponse:
    if _scan_lock.locked():
        raise HTTPException(
            status_code=409,
            detail="Cannot switch hardware mode while a scan or Phase 0 calibration is in progress.",
        )
    return await hardware_manager.set_mode(request)


@app.post("/api/hardware/calibrate", response_model=HardwareCalibrationResponse)
async def post_hardware_calibrate() -> HardwareCalibrationResponse:
    """Run Phase 0 empty-table calibration (angle-dependent tilt tare + 72-pt 3D magnetic baseline).

    Must be run with the turntable EMPTY before placing an object and clicking Run Scan.
    """
    async with _scan_lock:
        if not (hardware_manager.mode == "serial" and hardware_manager.connected and hardware_manager.bridge is not None):
            raise HTTPException(
                status_code=409,
                detail="Connect an ESP32-S3 serial device before running Phase 0 empty-table calibration.",
            )
        is_phys = hardware_manager.bridge.is_physical_serial
        default_z_home_mm = CAD_HARDWARE_Z_HOME_OFFSET_MM if is_phys else 0.0
        z_home_off_mm = _parse_float_env("BARYTWIN_Z_HOME_OFFSET_MM", default_z_home_mm)
        try:
            tilt_map = await calibrate_empty_table_tilt_tare(
                hardware_manager.bridge,
                z_home_offset_mm=z_home_off_mm,
            )
            mag_map = await calibrate_empty_table_magnetic_baseline(
                hardware_manager.bridge,
                z_home_offset_mm=z_home_off_mm,
            )
        except (SerialRpcError, TimeoutError, ValueError, RuntimeError) as exc:
            raise HTTPException(
                status_code=503,
                detail=f"Phase 0 empty-table calibration failed: {exc}",
            ) from exc
        hardware_manager.tilt_tare_map = tilt_map
        hardware_manager.magnetic_baseline_map = mag_map
        return HardwareCalibrationResponse(
            calibrated=True,
            tilt_points=len(tilt_map),
            magnetic_points=len(mag_map),
            message=(
                f"Empty-table Phase 0 complete ({len(tilt_map)} tilt-tare angles, "
                f"{len(mag_map)} 3D magnetic baseline samples). Place object and run scan."
            ),
        )


@app.get("/api/profiles", response_model=List[ProfileInfo])
async def get_profiles() -> List[ProfileInfo]:
    return list_profiles()


async def _execute_scan(
    *,
    profile_id: ProfileId,
    surface: SurfaceType,
    seed: int,
    telemetry_callback: Optional[TelemetryCallback] = None,
    step_delay_s: float = 0.0,
) -> DigitalTwinResult:
    """Route scan execution to ESP32-S3 Serial orchestrator when connected, else Mock."""
    if hardware_manager.mode == "serial" and hardware_manager.connected and hardware_manager.bridge is not None:
        is_phys = hardware_manager.bridge.is_physical_serial
        default_z_off = CAD_HARDWARE_LOAD_CELL_Z_OFFSET_M if is_phys else LOAD_CELL_Z_OFFSET_M
        default_mag_az = CAD_HARDWARE_MAG_SENSOR_AZIMUTH_DEG if is_phys else 0.0
        default_z_home_mm = CAD_HARDWARE_Z_HOME_OFFSET_MM if is_phys else 0.0
        z_offset_m = _parse_float_env("BARYTWIN_LOAD_CELL_Z_OFFSET_M", default_z_off)
        mag_az_deg = _parse_float_env("BARYTWIN_MAG_SENSOR_AZIMUTH_DEG", default_mag_az)
        z_home_off_mm = _parse_float_env("BARYTWIN_Z_HOME_OFFSET_MM", default_z_home_mm)
        env_skip_tare = os.getenv("BARYTWIN_SKIP_TARE", "").strip().lower() in ("1", "true", "yes")
        use_skip_tare = bool(hardware_manager.calibrated or env_skip_tare)
        return await run_serial_scan(
            bridge=hardware_manager.bridge,
            profile_id=profile_id,
            surface=surface,
            seed=seed,
            telemetry_callback=telemetry_callback,
            step_delay_s=step_delay_s,
            skip_tare=use_skip_tare,
            tilt_tare_map=hardware_manager.tilt_tare_map,
            magnetic_baseline_map=hardware_manager.magnetic_baseline_map,
            load_cell_z_offset_m=z_offset_m,
            mag_sensor_azimuth_deg=mag_az_deg,
            z_home_offset_mm=z_home_off_mm,
        )
    return await run_mock_scan(
        profile_id=profile_id,
        surface=surface,
        seed=seed,
        telemetry_callback=telemetry_callback,
        step_delay_s=step_delay_s,
    )


@app.post("/api/scan/run", response_model=DigitalTwinResult)
async def post_scan_run(request: ScanRequest) -> DigitalTwinResult:
    global _latest_twin
    async with _scan_lock:
        try:
            result = await _execute_scan(
                profile_id=request.profile_id,
                surface=request.surface,
                seed=request.seed,
                telemetry_callback=None,
                step_delay_s=0.0,
            )
        except (SerialRpcError, TimeoutError, ValueError, RuntimeError) as exc:
            raise HTTPException(status_code=503, detail=f"ESP32-S3 serial scan failed: {exc}") from exc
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


@app.get("/api/twin/export/{fmt}")
async def get_twin_export(fmt: Literal["urdf", "mjcf", "glb"]) -> Response:
    twin = await get_twin_latest()
    safe_pid = re.sub(r"[^a-zA-Z0-9_-]", "_", twin.profile_id)
    filename = f"{safe_pid}.{fmt}"
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'}

    if fmt == "urdf":
        xml_str = await asyncio.to_thread(export_urdf, twin)
        return Response(content=xml_str, media_type="application/xml", headers=headers)
    if fmt == "mjcf":
        xml_str = await asyncio.to_thread(export_mjcf, twin)
        return Response(content=xml_str, media_type="application/xml", headers=headers)
    glb_bytes = await asyncio.to_thread(export_glb, twin)
    return Response(content=glb_bytes, media_type="model/gltf-binary", headers=headers)


@app.get("/api/twin/export/hull/{hull_index}.stl")
async def get_twin_export_hull_stl(hull_index: int) -> Response:
    twin = await get_twin_latest()
    safe_pid = re.sub(r"[^a-zA-Z0-9_-]", "_", twin.profile_id)
    try:
        stl_bytes = await asyncio.to_thread(export_hull_stl, twin, hull_index)
    except IndexError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    headers = {"Content-Disposition": f'attachment; filename="{safe_pid}_hull_{hull_index}.stl"'}
    return Response(content=stl_bytes, media_type="model/stl", headers=headers)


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
                    try:
                        result = await _execute_scan(
                            profile_id=req.profile_id,
                            surface=req.surface,
                            seed=req.seed,
                            telemetry_callback=_broadcast_frame,
                            step_delay_s=0.015,
                        )
                    except (SerialRpcError, TimeoutError, ValueError, RuntimeError) as exc:
                        await websocket.send_json(
                            {"type": "error", "message": f"ESP32-S3 serial scan failed: {exc}"}
                        )
                        continue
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
