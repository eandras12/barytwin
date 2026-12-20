"""ESP32-S3 USB-CDC NDJSON Serial Bridge for TwinForge 3D (Spiral 3).

Implements the exact 8-command RPC contract defined in
`firmware/include/protocol_contract.h`:
    HOME, TARE, MOVE_TILT, MOVE_ROTATE, MOVE_Z, READ_SENSORS, SET_LED, STOP

Provides:
- `SerialTransport` ABC
- `PySerialTransport` (real pyserial USB-CDC at 921600 baud)
- `LoopbackEsp32Transport` (deterministic in-memory ESP32-S3 state machine)
- `SerialHardwareBridge` (thread-safe NDJSON RPC client with strict seq_id matching)
- `list_serial_ports()` (enumerates host serial devices via pyserial)
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass, field
import json
import math
import re
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Sequence

import serial
from serial.tools import list_ports

# Strict USB-CDC / UART device allowlist (prevents arbitrary file/PTY opens)
_ALLOWED_SERIAL_PORT_RE = re.compile(
    r"^(?:/dev/(?:cu|tty)\.(?:usbmodem|usbserial|SLAB_USBtoUART|wchusbserial)[A-Za-z0-9._-]+|"
    r"/dev/tty(?:USB|ACM)\d+|"
    r"COM\d+)$"
)


def is_allowed_serial_port(port: str, available_devices: Sequence[str]) -> bool:
    """Return True only if `port` matches USB-CDC allowlist AND is currently enumerated."""
    cleaned = port.strip()
    if not cleaned or ".." in cleaned:
        return False
    if not _ALLOWED_SERIAL_PORT_RE.match(cleaned):
        return False
    return cleaned in set(available_devices)

from backend.models import SerialPortInfo

PROTOCOL_VERSION = "1.6.0-vs1"
NOMINAL_BAUD_RATE = 921600
MAX_FRAME_BYTES = 1024
DEFAULT_TIMEOUT_S = 1.5

MIN_TILT_DEG = 0.0
MAX_TILT_DEG = 40.0
MIN_ROTATE_DEG = -360.0
MAX_ROTATE_DEG = 360.0
MIN_Z_MM = 0.0
MAX_Z_MM = 180.0
MIN_LED_BRIGHTNESS = 0
MAX_LED_BRIGHTNESS = 255
GRAVITY_M_S2 = 9.80665


class SerialRpcError(RuntimeError):
    """Raised on framing, protocol, transport, or seq_id validation failures."""

    def __init__(self, message: str, *, status_code: str = "TRANSPORT_ERROR", seq_id: int = 0) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.seq_id = seq_id


@dataclass(frozen=True)
class SerialSensorSnapshot:
    tilt_deg: float = 0.0
    rotation_deg: float = 0.0
    z_mm: float = 0.0
    load_cells_g: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    mag_uT: List[float] = field(default_factory=lambda: [0.0, 0.0, 0.0])
    accel_mps2: List[float] = field(default_factory=lambda: [0.0, 0.0, GRAVITY_M_S2])
    endstop_tilt_home: bool = False
    endstop_z_home: bool = False
    timestamp_ms: int = 0

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SerialSensorSnapshot":
        return cls(
            tilt_deg=float(data.get("tilt_deg", 0.0)),
            rotation_deg=float(data.get("rotation_deg", 0.0)),
            z_mm=float(data.get("z_mm", 0.0)),
            load_cells_g=[float(v) for v in data.get("load_cells_g", [0.0, 0.0, 0.0])],
            mag_uT=[float(v) for v in data.get("mag_uT", [0.0, 0.0, 0.0])],
            accel_mps2=[float(v) for v in data.get("accel_mps2", [0.0, 0.0, GRAVITY_M_S2])],
            endstop_tilt_home=bool(data.get("endstop_tilt_home", False)),
            endstop_z_home=bool(data.get("endstop_z_home", False)),
            timestamp_ms=int(data.get("timestamp_ms", 0)),
        )


@dataclass(frozen=True)
class SerialRpcResponse:
    seq_id: int
    status: str
    state: str
    sensors: SerialSensorSnapshot
    message: str = "ok"

    @property
    def ok(self) -> bool:
        return self.status == "OK"


class SerialTransport(ABC):
    """Abstract line-oriented NDJSON serial transport."""

    @abstractmethod
    def write_line(self, line: str) -> None:
        """Write a single newline-delimited frame to the transport."""

    @abstractmethod
    def read_line(self, timeout_s: float = DEFAULT_TIMEOUT_S) -> str:
        """Read a single newline-delimited frame from the transport."""

    @abstractmethod
    def close(self) -> None:
        """Close the underlying transport."""

    @property
    @abstractmethod
    def is_open(self) -> bool:
        """Return True if the transport is open and ready."""


class PySerialTransport(SerialTransport):
    """Real USB-CDC serial transport backed by `pyserial.Serial`."""

    def __init__(
        self,
        port: str,
        baudrate: int = NOMINAL_BAUD_RATE,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.port = port
        self.baudrate = baudrate
        self._ser = serial.Serial(
            port=port,
            baudrate=baudrate,
            timeout=timeout_s,
            write_timeout=timeout_s,
        )

    def write_line(self, line: str) -> None:
        if not self.is_open:
            raise SerialRpcError("Serial transport is closed.")
        payload = (line.rstrip("\r\n") + "\n").encode("utf-8")
        if len(payload) > MAX_FRAME_BYTES:
            raise SerialRpcError(
                f"Frame exceeds {MAX_FRAME_BYTES} byte limit ({len(payload)} bytes)."
            )
        try:
            self._ser.write(payload)
            self._ser.flush()
        except (serial.SerialException, OSError) as exc:
            raise SerialRpcError(f"Serial write failed on {self.port}: {exc}") from exc

    def read_line(self, timeout_s: float = DEFAULT_TIMEOUT_S) -> str:
        if not self.is_open:
            raise SerialRpcError("Serial transport is closed.")
        self._ser.timeout = timeout_s
        try:
            raw = self._ser.readline(MAX_FRAME_BYTES)
        except (serial.SerialException, OSError) as exc:
            raise SerialRpcError(f"Serial read failed on {self.port}: {exc}") from exc
        if not raw:
            raise TimeoutError(f"Timed out after {timeout_s:.2f}s waiting for ESP32-S3 response.")
        if not raw.endswith(b"\n"):
            try:
                self._ser.reset_input_buffer()
            except Exception:
                pass
            raise SerialRpcError("Received truncated or oversized NDJSON frame without newline.")
        try:
            return raw.decode("utf-8", errors="strict").strip()
        except UnicodeDecodeError as exc:
            raise SerialRpcError(f"Invalid UTF-8 frame on {self.port}: {exc}") from exc

    def close(self) -> None:
        if self._ser is not None and self._ser.is_open:
            self._ser.close()

    @property
    def is_open(self) -> bool:
        return bool(self._ser is not None and self._ser.is_open)


class LoopbackEsp32Transport(SerialTransport):
    """In-memory deterministic ESP32-S3 state machine matching `protocol_contract.h`.

    Enforces:
    - `is_homed` before `MOVE_TILT`, `MOVE_ROTATE`, `MOVE_Z` (`NOT_HOMED`).
    - Mechanical safety bounds (`OUT_OF_RANGE`):
      tilt `0..40 deg`, rotate `-360..360 deg`, Z `0..180 mm`, LED `0..255`.
    - `STOP` clears `is_homed`, enters `FAULT` state, and responds `EMERGENCY_STOP`.
    """

    def __init__(self) -> None:
        self._open = True
        self._queue: Deque[str] = deque()
        self.state: str = "IDLE"
        self.is_homed: bool = False
        self.tilt_deg: float = 0.0
        self.rotation_deg: float = 0.0
        self.z_mm: float = 0.0
        self.led_brightness: int = 0
        self.led_cross_pol: bool = True
        self.load_cells_g: List[float] = [81.67, 81.67, 81.67]
        self.mag_uT: List[float] = [21.4, -4.8, -43.2]
        self._timestamp_ms: int = 1000

    @property
    def is_open(self) -> bool:
        return self._open

    def close(self) -> None:
        self._open = False
        self._queue.clear()

    def _build_sensors(self) -> Dict[str, Any]:
        self._timestamp_ms += 10
        theta = math.radians(self.tilt_deg)
        accel_x = round(GRAVITY_M_S2 * math.sin(theta), 4)
        accel_z = round(GRAVITY_M_S2 * math.cos(theta), 4)
        return {
            "tilt_deg": round(self.tilt_deg, 3),
            "rotation_deg": round(self.rotation_deg, 3),
            "z_mm": round(self.z_mm, 3),
            "load_cells_g": [round(v, 3) for v in self.load_cells_g],
            "mag_uT": [round(v, 3) for v in self.mag_uT],
            "accel_mps2": [accel_x, 0.0, accel_z],
            "endstop_tilt_home": abs(self.tilt_deg) < 1e-6 and self.is_homed,
            "endstop_z_home": abs(self.z_mm) < 1e-6 and self.is_homed,
            "timestamp_ms": self._timestamp_ms,
        }

    def write_line(self, line: str) -> None:
        if not self._open:
            raise SerialRpcError("Loopback transport is closed.")
        encoded = (line.rstrip("\r\n") + "\n").encode("utf-8")
        if len(encoded) > MAX_FRAME_BYTES:
            raise SerialRpcError("Frame exceeds MAX_FRAME_BYTES.")

        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            resp = {
                "seq": 0,
                "status": "INVALID_COMMAND",
                "state": self.state,
                "sensors": self._build_sensors(),
                "message": "invalid_json",
            }
            self._queue.append(json.dumps(resp, separators=(",", ":")))
            return

        seq_id = int(req.get("seq", req.get("seq_id", 0)))
        cmd = str(req.get("cmd", "")).upper()
        status = "OK"
        message = "ok"

        if cmd == "HOME":
            self.state = "HOMING"
            self.tilt_deg = 0.0
            self.rotation_deg = 0.0
            self.z_mm = 0.0
            self.is_homed = True
            self.state = "IDLE"
            message = "homed"

        elif cmd == "TARE":
            self.state = "TARING"
            self.load_cells_g = [0.0, 0.0, 0.0]
            self.state = "IDLE"
            message = "tared"

        elif cmd == "MOVE_TILT":
            target = float(req.get("target_deg", 0.0))
            if not self.is_homed:
                status = "NOT_HOMED"
                message = "axis_not_homed"
            elif target < MIN_TILT_DEG or target > MAX_TILT_DEG:
                status = "OUT_OF_RANGE"
                message = f"tilt_deg must be in [{MIN_TILT_DEG}, {MAX_TILT_DEG}]"
            else:
                self.state = "SCANNING"
                self.tilt_deg = target
                self.state = "IDLE"
                message = "moved_tilt"

        elif cmd == "MOVE_ROTATE":
            target = float(req.get("target_deg", 0.0))
            if not self.is_homed:
                status = "NOT_HOMED"
                message = "axis_not_homed"
            elif target < MIN_ROTATE_DEG or target > MAX_ROTATE_DEG:
                status = "OUT_OF_RANGE"
                message = f"rotation_deg must be in [{MIN_ROTATE_DEG}, {MAX_ROTATE_DEG}]"
            else:
                self.state = "SCANNING"
                self.rotation_deg = target
                self.state = "IDLE"
                message = "moved_rotate"

        elif cmd == "MOVE_Z":
            target = float(req.get("target_mm", 0.0))
            if not self.is_homed:
                status = "NOT_HOMED"
                message = "axis_not_homed"
            elif target < MIN_Z_MM or target > MAX_Z_MM:
                status = "OUT_OF_RANGE"
                message = f"z_mm must be in [{MIN_Z_MM}, {MAX_Z_MM}]"
            else:
                self.state = "SCANNING"
                self.z_mm = target
                self.state = "IDLE"
                message = "moved_z"

        elif cmd == "READ_SENSORS":
            message = "sensors_ok"

        elif cmd == "SET_LED":
            brightness = int(req.get("led_brightness", 0))
            if brightness < MIN_LED_BRIGHTNESS or brightness > MAX_LED_BRIGHTNESS:
                status = "OUT_OF_RANGE"
                message = f"led_brightness must be in [{MIN_LED_BRIGHTNESS}, {MAX_LED_BRIGHTNESS}]"
            else:
                self.led_brightness = brightness
                self.led_cross_pol = bool(req.get("led_cross_pol", True))
                message = "led_updated"

        elif cmd == "STOP":
            self.is_homed = False
            self.state = "FAULT"
            status = "EMERGENCY_STOP"
            message = "emergency_stop"

        else:
            status = "INVALID_COMMAND"
            message = f"unknown_command:{cmd}"

        resp = {
            "seq": seq_id,
            "status": status,
            "state": self.state,
            "sensors": self._build_sensors(),
            "message": message,
        }
        self._queue.append(json.dumps(resp, separators=(",", ":")))

    def read_line(self, timeout_s: float = DEFAULT_TIMEOUT_S) -> str:
        if not self._open:
            raise SerialRpcError("Loopback transport is closed.")
        deadline = time.monotonic() + max(0.0, timeout_s)
        while not self._queue:
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Loopback transport timed out after {timeout_s:.2f}s.")
            time.sleep(0.001)
        return self._queue.popleft()


class SerialHardwareBridge:
    """Thread-safe NDJSON RPC bridge to ESP32-S3 hardware or loopback transport."""

    def __init__(
        self,
        transport: SerialTransport,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self._transport = transport
        self._timeout_s = timeout_s
        self._lock = threading.Lock()
        self._seq_id = 0

    @property
    def is_open(self) -> bool:
        return self._transport.is_open

    def close(self) -> None:
        with self._lock:
            self._transport.close()

    def _send_rpc(self, cmd: str, **payload_fields: Any) -> SerialRpcResponse:
        with self._lock:
            if not self._transport.is_open:
                raise SerialRpcError("Cannot send RPC: serial transport is closed.")
            self._seq_id += 1
            seq_id = self._seq_id

            frame_dict: Dict[str, Any] = {"seq": seq_id, "cmd": cmd}
            frame_dict.update(payload_fields)
            line = json.dumps(frame_dict, separators=(",", ":"))
            if len(line.encode("utf-8")) + 1 > MAX_FRAME_BYTES:
                raise SerialRpcError(
                    f"Outbound NDJSON frame exceeds {MAX_FRAME_BYTES} bytes.",
                    seq_id=seq_id,
                )

            self._transport.write_line(line)
            raw_reply = self._transport.read_line(timeout_s=self._timeout_s)

        try:
            data = json.loads(raw_reply)
        except json.JSONDecodeError as exc:
            raise SerialRpcError(
                f"Malformed JSON reply from ESP32-S3: {exc}",
                status_code="INVALID_JSON",
                seq_id=seq_id,
            ) from exc

        if not isinstance(data, dict):
            raise SerialRpcError(
                "Expected JSON object reply from ESP32-S3.",
                status_code="INVALID_JSON",
                seq_id=seq_id,
            )

        resp_seq = data.get("seq", data.get("seq_id"))
        if resp_seq is None or int(resp_seq) != seq_id:
            raise SerialRpcError(
                f"RPC seq_id mismatch: expected {seq_id}, got {resp_seq}.",
                status_code="SEQ_MISMATCH",
                seq_id=seq_id,
            )

        sensors_raw = data.get("sensors") or {}
        return SerialRpcResponse(
            seq_id=int(resp_seq),
            status=str(data.get("status", "SENSOR_FAULT")),
            state=str(data.get("state", "FAULT")),
            sensors=SerialSensorSnapshot.from_dict(sensors_raw),
            message=str(data.get("message", "")),
        )

    def home(self) -> SerialRpcResponse:
        return self._send_rpc("HOME")

    def tare(self) -> SerialRpcResponse:
        return self._send_rpc("TARE")

    def move_tilt(self, deg: float, speed_deg_per_s: float = 10.0) -> SerialRpcResponse:
        return self._send_rpc(
            "MOVE_TILT",
            target_deg=round(float(deg), 4),
            speed_deg_per_s=round(float(speed_deg_per_s), 3),
        )

    def move_rotate(self, deg: float, speed_deg_per_s: float = 30.0) -> SerialRpcResponse:
        return self._send_rpc(
            "MOVE_ROTATE",
            target_deg=round(float(deg), 4),
            speed_deg_per_s=round(float(speed_deg_per_s), 3),
        )

    def move_z(self, mm: float) -> SerialRpcResponse:
        return self._send_rpc("MOVE_Z", target_mm=round(float(mm), 4))

    def read_sensors(self) -> SerialRpcResponse:
        return self._send_rpc("READ_SENSORS")

    def set_led(self, brightness: int, cross_pol: bool = True) -> SerialRpcResponse:
        return self._send_rpc(
            "SET_LED",
            led_brightness=int(brightness),
            led_cross_pol=bool(cross_pol),
        )

    def stop(self) -> SerialRpcResponse:
        return self._send_rpc("STOP")


def list_serial_ports() -> List[SerialPortInfo]:
    """Enumerate available host USB/serial ports using pyserial."""
    ports: List[SerialPortInfo] = []
    for port in sorted(list_ports.comports(), key=lambda p: p.device or ""):
        device = str(port.device or "").strip()
        if not device:
            continue
        desc = str(port.description or "Serial Port").strip()
        ports.append(SerialPortInfo(device=device, description=desc))
    return ports
