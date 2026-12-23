"""ESP32-S3 USB-CDC NDJSON Serial Bridge for BaryTwin (V1.6).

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
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
import json
import math
import re
import threading
import time
from typing import Any, Deque, Dict, Iterator, List, Optional, Sequence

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
DEFAULT_TIMEOUT_S = 2.0

# Physical motion commands take several seconds on real NEMA17 steppers;
# prevent spurious TimeoutError while keeping sensor reads snappy.
COMMAND_TIMEOUTS_S: Dict[str, float] = {
    "HOME": 35.0,
    "MOVE_ROTATE": 30.0,
    "MOVE_TILT": 15.0,
    "MOVE_Z": 15.0,
    "TARE": 5.0,
    "READ_SENSORS": 2.0,
    "SET_LED": 2.0,
    "STOP": 2.0,
}

MIN_TILT_DEG = 0.0
MAX_TILT_DEG = 40.0
MIN_ROTATE_DEG = -360.0
MAX_ROTATE_DEG = 360.0
MIN_Z_MM = 0.0
MAX_Z_MM = 120.0
MIN_TILT_PARK_Z_MM = 100.0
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
        def invalid() -> SerialRpcError:
            return SerialRpcError("Invalid or incomplete sensor snapshot.", status_code="SENSOR_FAULT")

        def number(value: Any) -> float:
            if type(value) not in (int, float) or not -1e38 < value < 1e38:
                raise invalid()
            return float(value)

        def vector(name: str) -> List[float]:
            values = data.get(name)
            if not isinstance(values, list) or len(values) != 3:
                raise invalid()
            return [number(v) for v in values]

        if not isinstance(data, dict):
            raise invalid()
        timestamp = data.get("timestamp_ms")
        if type(timestamp) is not int or not 0 <= timestamp < 2**64:
            raise invalid()
        if any(type(data.get(k)) is not bool for k in ("endstop_tilt_home", "endstop_z_home")):
            raise invalid()
        return cls(
            tilt_deg=number(data.get("tilt_deg")),
            rotation_deg=number(data.get("rotation_deg")),
            z_mm=number(data.get("z_mm")),
            load_cells_g=vector("load_cells_g"),
            mag_uT=vector("mag_uT"),
            accel_mps2=vector("accel_mps2"),
            endstop_tilt_home=data["endstop_tilt_home"],
            endstop_z_home=data["endstop_z_home"],
            timestamp_ms=timestamp,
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
        return self.status == "OK" and self.state == "IDLE"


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
        # Discard any stale ESP32-S3 USB-CDC boot banner or prior partial frame bytes
        try:
            self._ser.reset_input_buffer()
        except Exception:
            pass

    def reset_input_buffer(self) -> None:
        if self._ser is not None and self._ser.is_open:
            try:
                self._ser.reset_input_buffer()
            except Exception:
                pass

    def write_line(self, line: str) -> None:
        if not self.is_open:
            raise SerialRpcError("Serial transport is closed.")
        payload = (line.rstrip("\r\n") + "\n").encode("utf-8")
        if len(payload) > MAX_FRAME_BYTES:
            raise SerialRpcError(
                f"Frame exceeds {MAX_FRAME_BYTES} byte limit ({len(payload)} bytes)."
            )
        try:
            if self._ser.write(payload) != len(payload):
                raise SerialRpcError("Incomplete serial frame write.")
            self._ser.flush()
        except (serial.SerialException, OSError) as exc:
            raise SerialRpcError(f"Serial write failed on {self.port}: {exc}") from exc

    def read_line(self, timeout_s: float = DEFAULT_TIMEOUT_S) -> str:
        if not self.is_open:
            raise SerialRpcError("Serial transport is closed.")
        try:
            self._ser.timeout = timeout_s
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


def _unique_object(pairs: list[tuple[str, Any]]) -> Dict[str, Any]:
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("Duplicate JSON field.")
    return data


def _loopback_request(line: str) -> Dict[str, Any]:
    """Mirror the firmware's restricted flat command schema."""
    req = json.loads(line, object_pairs_hook=_unique_object)
    if not isinstance(req, dict) or type(req.get("seq")) is not int or not 0 <= req["seq"] < 2**32:
        raise ValueError("Invalid sequence.")
    cmd = req.get("cmd")
    if not isinstance(cmd, str) or cmd not in COMMAND_TIMEOUTS_S or chr(92) in line:
        raise ValueError("Unknown command.")
    for alias in ("brightness", "cross_pol"):
        if alias in req:
            if "led_" + alias in req:
                raise ValueError("Duplicate LED field.")
            req["led_" + alias] = req.pop(alias)
    args = req.keys() - {"seq", "cmd"}
    if cmd.startswith("MOVE_"):
        unit = "mm" if cmd == "MOVE_Z" else "deg"
        target = "target_" + unit
        if args not in ({target}, {target, f"speed_{unit}_per_s"}):
            raise ValueError("Invalid movement fields.")
        for key in args:
            value = req[key]
            if type(value) not in (float, int) or not (value == 0 or 1.17549435e-38 <= abs(value) <= 3.40282347e38):
                raise ValueError("Invalid movement value.")
    elif cmd == "SET_LED":
        if (type(req.get("led_brightness")) is not int or type(req.get("led_cross_pol", True)) is not bool
                or args - {"led_brightness", "led_cross_pol"}):
            raise ValueError("Invalid LED fields.")
    elif args:
        raise ValueError("Unexpected fields.")
    return req


class LoopbackEsp32Transport(SerialTransport):
    """In-memory deterministic ESP32-S3 state machine matching `protocol_contract.h`.

    Enforces:
    - `is_homed` before `MOVE_TILT`, `MOVE_ROTATE`, `MOVE_Z` (`NOT_HOMED`).
    - Mechanical safety bounds (`OUT_OF_RANGE`):
      tilt `0..40 deg`, rotate `-360..360 deg`, Z `0..120 mm`, LED `0..255`.
    - `STOP` clears `is_homed`, enters `FAULT` state, and responds `EMERGENCY_STOP`.
    """

    def __init__(
        self,
        *,
        mass_kg: float = 0.245,
        com_m: tuple[float, float, float] = (0.012, 0.008, 0.039),
        dipole_pos_m: tuple[float, float, float] = (0.018, 0.014, 0.044),
        dipole_moment_Am2: tuple[float, float, float] = (0.004, -0.002, 0.018),
        load_cell_radius_m: float = 0.075,
        load_cell_z_offset_m: float = 0.012,
        mag_sensor_radius_m: float = 0.095,
    ) -> None:
        self._open = True
        self._queue: Deque[str] = deque()
        self.command_history: List[str] = []
        self.state: str = "IDLE"
        self.is_homed: bool = False
        self.tilt_deg: float = 0.0
        self.rotation_deg: float = 0.0
        self.z_mm: float = 0.0
        self.led_brightness: int = 0
        self.led_cross_pol: bool = True
        self._mass_kg: float = float(mass_kg)
        self._com_m: tuple[float, float, float] = tuple(float(v) for v in com_m)  # type: ignore[assignment]
        self._dipole_pos_m: tuple[float, float, float] = tuple(float(v) for v in dipole_pos_m)  # type: ignore[assignment]
        self._dipole_moment_Am2: tuple[float, float, float] = tuple(float(v) for v in dipole_moment_Am2)  # type: ignore[assignment]
        self._load_cell_radius_m: float = float(load_cell_radius_m)
        self._load_cell_z_offset_m: float = float(load_cell_z_offset_m)
        self._mag_sensor_radius_m: float = float(mag_sensor_radius_m)
        self._earth_bg_uT: List[float] = [21.4, -4.8, -43.2]
        self._tare_g = [0.0] * 3
        self.loaded = True
        self.load_cells_g: List[float] = self._compute_load_cells_g(0.0)
        self.mag_uT: List[float] = list(self._earth_bg_uT)
        self._timestamp_ms: int = 1000

    def _compute_load_cells_g(self, tilt_deg: float) -> List[float]:
        """Compute static-equilibrium 3x HX711 normal loads [g] for the simulated block."""
        theta = math.radians(tilt_deg)
        total_g = self._mass_kg * 1000.0 * math.cos(theta)
        x_cm, y_cm, z_cm = self._com_m
        x_proj = x_cm + (z_cm + self._load_cell_z_offset_m) * math.tan(theta)
        r = self._load_cell_radius_m
        sqrt3 = math.sqrt(3.0)
        f0 = total_g * (1.0 / 3.0 + (2.0 * x_proj) / (3.0 * r))
        f1 = total_g * (1.0 / 3.0 - x_proj / (3.0 * r) + y_cm / (r * sqrt3))
        f2 = total_g * (1.0 / 3.0 - x_proj / (3.0 * r) - y_cm / (r * sqrt3))
        return [round(f0, 4), round(f1, 4), round(f2, 4)]

    def _compute_mag_uT(self, rotation_deg: float, z_mm: float) -> List[float]:
        """Compute lab-frame Earth background + rotated cylindrical dipole field [uT]."""
        phi = math.radians(rotation_deg)
        c = math.cos(phi)
        s = math.sin(phi)
        r_s = self._mag_sensor_radius_m
        z_m = z_mm / 1000.0

        # Sensor position in body frame: R_z(-phi) @ (R_s, 0, z_m)
        px = r_s * c
        py = -r_s * s
        pz = z_m

        rx = px - self._dipole_pos_m[0]
        ry = py - self._dipole_pos_m[1]
        rz = pz - self._dipole_pos_m[2]
        r_norm = math.sqrt(rx * rx + ry * ry + rz * rz)
        if r_norm < 1e-9:
            return list(self._earth_bg_uT)

        mx, my, mz = self._dipole_moment_Am2
        m_dot_r = mx * rx + my * ry + mz * rz
        r3 = r_norm ** 3
        r5 = r_norm ** 5
        # mu_0 / (4*pi) = 1e-7 T*m/A; multiply by 1e6 -> 0.1 uT*m/A
        scale_uT = 0.1
        bx_body = scale_uT * (3.0 * m_dot_r * rx / r5 - mx / r3)
        by_body = scale_uT * (3.0 * m_dot_r * ry / r5 - my / r3)
        bz_body = scale_uT * (3.0 * m_dot_r * rz / r5 - mz / r3)

        # Rotate body-frame dipole field back to lab frame via R_z(+phi)
        bx_lab = c * bx_body - s * by_body
        by_lab = s * bx_body + c * by_body
        bz_lab = bz_body

        return [
            round(self._earth_bg_uT[0] + bx_lab, 4),
            round(self._earth_bg_uT[1] + by_lab, 4),
            round(self._earth_bg_uT[2] + bz_lab, 4),
        ]

    @property
    def is_open(self) -> bool:
        return self._open

    def close(self) -> None:
        self._open = False
        self._queue.clear()

    def _build_sensors(self) -> Dict[str, Any]:
        raw = self._compute_load_cells_g(self.tilt_deg) if self.loaded else [0.0] * 3
        self.load_cells_g = [value - tare for value, tare in zip(raw, self._tare_g)]
        self.mag_uT = (self._compute_mag_uT(self.rotation_deg, self.z_mm)
                       if self.loaded else list(self._earth_bg_uT))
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
            req = _loopback_request(line)
        except (ValueError, RecursionError):
            resp = {
                "seq": 0,
                "status": "INVALID_COMMAND",
                "state": self.state,
                "sensors": self._build_sensors(),
                "message": "invalid_json",
            }
            self._queue.append(json.dumps(resp, separators=(",", ":")))
            return

        seq_id = req["seq"]
        cmd = req["cmd"]
        self.command_history.append(cmd)
        status = "OK"
        message = "ok"

        if self.state == "FAULT" and cmd not in {"HOME", "STOP", "READ_SENSORS", "SET_LED"}:
            status = "NOT_HOMED"
            message = "fault_active_home_required"
        elif cmd.startswith("MOVE_") and not self.is_homed:
            status = "NOT_HOMED"
            message = "axis_not_homed"
        elif cmd.startswith("MOVE_") and (
            req.get("speed_mm_per_s", 20) * 400 < 1
            or req.get("speed_deg_per_s", 10) * (9600 if cmd == "MOVE_TILT" else 3200) / 360 < 1
        ):
            status = "OUT_OF_RANGE"
            message = "speed_out_of_range"
        elif cmd == "HOME":
            self.state = "HOMING"
            self.tilt_deg = 0.0
            self.rotation_deg = 0.0
            self.z_mm = 0.0
            self.is_homed = True
            self.state = "IDLE"
            message = "homed"

        elif cmd == "TARE":
            self.state = "TARING"
            self._tare_g = self._compute_load_cells_g(self.tilt_deg) if self.loaded else [0.0] * 3
            self.state = "IDLE"
            message = "tared"

        elif cmd == "MOVE_TILT":
            target = float(req.get("target_deg", 0.0))
            if not MIN_TILT_DEG <= target <= MAX_TILT_DEG or (target > 0 and self.z_mm < MIN_TILT_PARK_Z_MM):
                status = "OUT_OF_RANGE"
                message = f"tilt_deg must be in [{MIN_TILT_DEG}, {MAX_TILT_DEG}]"
            else:
                self.state = "SCANNING"
                self.tilt_deg = target
                self.state = "IDLE"
                message = "moved_tilt"

        elif cmd == "MOVE_ROTATE":
            target = float(req.get("target_deg", 0.0))
            if target < MIN_ROTATE_DEG or target > MAX_ROTATE_DEG:
                status = "OUT_OF_RANGE"
                message = f"rotation_deg must be in [{MIN_ROTATE_DEG}, {MAX_ROTATE_DEG}]"
            else:
                self.state = "SCANNING"
                self.rotation_deg = target
                self.state = "IDLE"
                message = "moved_rotate"

        elif cmd == "MOVE_Z":
            target = float(req.get("target_mm", 0.0))
            if not MIN_Z_MM <= target <= MAX_Z_MM or (target < MIN_TILT_PARK_Z_MM and self.tilt_deg > 0):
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
            if self.state == "FAULT" and brightness != 0:
                status = "NOT_HOMED"
            elif brightness < MIN_LED_BRIGHTNESS or brightness > MAX_LED_BRIGHTNESS:
                status = "OUT_OF_RANGE"
                message = f"led_brightness must be in [{MIN_LED_BRIGHTNESS}, {MAX_LED_BRIGHTNESS}]"
            else:
                self.led_brightness = brightness
                self.led_cross_pol = bool(req.get("led_cross_pol", True))
                message = "led_updated"

        elif cmd == "STOP":
            self.led_brightness = 0
            self.led_cross_pol = False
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
        self._write_lock = threading.Lock()
        self._stop_lock = threading.Lock()
        self._seq_id = 0
        self._last_sensor_ms: int | None = None
        # A stopped generation stays cancelled forever, including on workers
        # that have not yet entered the bridge. Only a STOP ack opens a new one.
        self._cancelled = threading.Event()
        self._scope: ContextVar[threading.Event | None] = ContextVar("serial_scope", default=None)

    @property
    def is_open(self) -> bool:
        return self._transport.is_open

    @property
    def is_physical_serial(self) -> bool:
        """True when backed by a real USB-CDC PySerialTransport (physical FabLab hardware)."""
        return isinstance(self._transport, PySerialTransport)

    def close(self) -> None:
        with self._stop_lock, self._lock:
            self._cancelled.set()
            self._transport.close()

    @contextmanager
    def command_scope(self) -> Iterator[None]:
        """Bind an acquisition before asyncio.to_thread copies its context."""
        cancelled = self._scope.get() or self._cancelled
        token = self._scope.set(cancelled)
        try:
            yield
        except BaseException:
            # Revoke queued work synchronously, before scheduling STOP I/O.
            cancelled.set()
            raise
        finally:
            self._scope.reset(token)

    def _next_seq_id(self) -> int:
        # Both call sites hold _write_lock until the frame is written.
        self._seq_id = self._seq_id % (2**32 - 1) + 1
        return self._seq_id

    def _read_and_parse_reply(self, cmd: str, seq_id: int) -> SerialRpcResponse:
        effective_timeout_s = max(self._timeout_s, COMMAND_TIMEOUTS_S.get(cmd, self._timeout_s))
        raw_reply = self._transport.read_line(timeout_s=effective_timeout_s)

        try:
            if len(raw_reply.encode("utf-8")) + 1 > MAX_FRAME_BYTES:
                raise ValueError("Oversized NDJSON reply.")
            data = json.loads(raw_reply, object_pairs_hook=_unique_object)
        except (ValueError, RecursionError) as exc:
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

        resp_seq = data.get("seq")
        if type(resp_seq) is not int or resp_seq != seq_id:
            raise SerialRpcError(
                f"RPC seq_id mismatch: expected {seq_id}, got {resp_seq}.",
                status_code="SEQ_MISMATCH",
                seq_id=seq_id,
            )
        if not isinstance(data.get("status"), str) or not isinstance(data.get("state"), str):
            raise SerialRpcError("Missing RPC status or state.", status_code="INVALID_JSON", seq_id=seq_id)
        response = SerialRpcResponse(
            seq_id=resp_seq,
            status=data["status"],
            state=data["state"],
            sensors=SerialSensorSnapshot.from_dict(data.get("sensors")),
            message=str(data.get("message", "")),
        )
        if response.ok and cmd in ("HOME", "READ_SENSORS"):
            stamp = response.sensors.timestamp_ms
            if self._last_sensor_ms is not None:
                # The ESP32 firmware samples millis() before each sensor conversion.
                elapsed = (stamp - self._last_sensor_ms) % 2**32
                if elapsed == 0 or elapsed >= 2**31:
                    self._last_sensor_ms = None
                    raise SerialRpcError("Stale sensor frame or device restart.", status_code="SENSOR_FAULT")
            self._last_sensor_ms = stamp
        return response

    def _send_rpc(self, cmd: str, **payload_fields: Any) -> SerialRpcResponse:
        cancelled = self._scope.get() or self._cancelled
        with self._lock:
            with self._write_lock:
                if not self._transport.is_open:
                    raise SerialRpcError("Cannot send RPC: serial transport is closed.")
                seq_id = self._next_seq_id()
                frame_dict: Dict[str, Any] = {"seq": seq_id, "cmd": cmd}
                frame_dict.update(payload_fields)
                try:
                    line = json.dumps(frame_dict, separators=(",", ":"), allow_nan=False)
                except ValueError as exc:
                    raise SerialRpcError("Non-finite command value.", status_code="INVALID_COMMAND") from exc
                if len(line.encode("utf-8")) + 1 > MAX_FRAME_BYTES:
                    raise SerialRpcError(
                        f"Outbound NDJSON frame exceeds {MAX_FRAME_BYTES} bytes.",
                        seq_id=seq_id,
                    )
                # Cancellation may arrive while encoding. This is the last
                # admission point before handing the frame to the transport.
                if cancelled.is_set():
                    raise SerialRpcError(
                        "RPC belongs to a stopped acquisition.",
                        status_code="EMERGENCY_STOP",
                        seq_id=seq_id,
                    )
                self._transport.write_line(line)
            return self._read_and_parse_reply(cmd, seq_id)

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

    def move_z(self, mm: float, speed_mm_per_s: Optional[float] = None) -> SerialRpcResponse:
        fields: Dict[str, Any] = {"target_mm": round(float(mm), 4)}
        if speed_mm_per_s is not None:
            fields["speed_mm_per_s"] = round(float(speed_mm_per_s), 3)
        return self._send_rpc("MOVE_Z", **fields)

    def read_sensors(self) -> SerialRpcResponse:
        return self._send_rpc("READ_SENSORS")

    def set_led(self, brightness: int, cross_pol: bool = True) -> SerialRpcResponse:
        return self._send_rpc(
            "SET_LED",
            led_brightness=int(brightness),
            led_cross_pol=bool(cross_pol),
        )

    def stop(self) -> SerialRpcResponse:
        # One STOP at a time. Never wait for the ordinary reader before writing.
        # Firmware replies to an interrupted command first, then to STOP. Revoke
        # all queued writers so none can consume the STOP reply ahead of us.
        with self._stop_lock:
            self._cancelled.set()
            with self._write_lock:
                if not self._transport.is_open:
                    raise SerialRpcError("Cannot send RPC: serial transport is closed.")
                stop_seq = self._next_seq_id()
                line = json.dumps({"seq": stop_seq, "cmd": "STOP"}, separators=(",", ":"))
                self._transport.write_line(line)
            with self._lock:
                reply = self._read_and_parse_reply("STOP", stop_seq)
                if (reply.status, reply.state) != ("EMERGENCY_STOP", "FAULT"):
                    raise SerialRpcError("Unexpected STOP acknowledgement.", seq_id=stop_seq)
                self._cancelled = threading.Event()
                return reply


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
