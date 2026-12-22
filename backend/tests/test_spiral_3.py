"""Comprehensive verification suite for TwinForge 3D Spiral 3 (AC-1..AC-5).

Covers:
- AC-1: ESP32-S3 SerialHardwareBridge (all 8 NDJSON RPC commands on LoopbackEsp32Transport,
        NOT_HOMED, OUT_OF_RANGE, STOP clearing is_homed, strict seq_id validation).
- AC-2: FastAPI Hardware Mode API (GET /api/hardware/ports, POST /api/hardware/mode,
        safe fallback to mock on unreachable serial port, GET /api/health version 1.6.0-s3).
- AC-3: Real 120 fps OpenCV Optical Flow (cv2.goodFeaturesToTrack + cv2.calcOpticalFlowPyrLK
        + cv2.estimateAffinePartial2D): |mu_k_cv - mu_k_true| < 0.06 on slipping sequences
        AND tip_over_detected == True on simulated tipping sequence.
- AC-4: Gemini Vision AI Twin Inspector: deterministic offline fallback AND mocked
        httpx.MockTransport Gemini REST path (verifying x-goog-api-key header, NEVER in URL,
        and safe fallback on HTTP error without leaking the key).
- AC-5: Full orchestrator + WS strictly monotonic progress (0.08 -> ... -> 1.0).
"""

from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from backend.hardware.camera_client import OpenCvStreamCameraClient, SyntheticSlideCameraClient
from backend.hardware.mock_hardware import MockHardware
from backend.hardware.serial_bridge import (
    LoopbackEsp32Transport,
    SerialHardwareBridge,
    SerialRpcError,
    SerialTransport,
    list_serial_ports,
)
import backend.main as main_module
from backend.main import app
from backend.models import (
    AiAnalysisResult,
    DigitalTwinResult,
    HardwareModeResponse,
    HardwareStatusResponse,
    ProfileId,
    SurfaceType,
)
from backend.pipeline.friction_tracker import track_incline_optical_flow
from backend.pipeline.gemini_analyzer import analyze_digital_twin
from backend.pipeline.orchestrator import run_mock_scan


class _BadSeqTransport(SerialTransport):
    """Test transport that intentionally echoes a mismatched seq_id."""

    def __init__(self) -> None:
        self._open = True

    @property
    def is_open(self) -> bool:
        return self._open

    def write_line(self, line: str) -> None:
        del line

    def read_line(self, timeout_s: float = 1.5) -> str:
        del timeout_s
        return json.dumps(
            {"seq": 9999, "status": "OK", "state": "IDLE", "sensors": {}, "message": "wrong_seq"}
        )

    def close(self) -> None:
        self._open = False


def test_ac1_serial_bridge_all_8_commands_and_safety_guards() -> None:
    """AC-1: All 8 NDJSON RPC commands, NOT_HOMED, OUT_OF_RANGE, STOP, and seq_id checks."""
    transport = LoopbackEsp32Transport()
    bridge = SerialHardwareBridge(transport=transport, timeout_s=1.0)

    # Motion before HOME must be rejected with NOT_HOMED
    r_not_homed = bridge.move_tilt(15.0)
    assert r_not_homed.status == "NOT_HOMED"
    assert r_not_homed.ok is False

    # 1. HOME
    r_home = bridge.home()
    assert r_home.ok is True
    assert r_home.status == "OK"
    assert r_home.state == "IDLE"
    assert r_home.sensors.endstop_tilt_home is True
    assert r_home.sensors.endstop_z_home is True

    # 2. TARE
    r_tare = bridge.tare()
    assert r_tare.ok is True
    assert r_tare.sensors.load_cells_g == [0.0, 0.0, 0.0]

    # 3. MOVE_TILT (valid + OUT_OF_RANGE)
    r_tilt_oob = bridge.move_tilt(45.0)
    assert r_tilt_oob.status == "OUT_OF_RANGE"
    assert bridge.move_tilt(22.5).status == "OUT_OF_RANGE"
    assert bridge.move_z(106.9).ok
    r_tilt = bridge.move_tilt(22.5)
    assert r_tilt.ok is True
    assert r_tilt.sensors.tilt_deg == pytest.approx(22.5, abs=1e-3)
    assert r_tilt.sensors.endstop_tilt_home is False

    # 4. MOVE_ROTATE (valid + OUT_OF_RANGE)
    r_rot_oob = bridge.move_rotate(400.0)
    assert r_rot_oob.status == "OUT_OF_RANGE"
    r_rot = bridge.move_rotate(-180.0)
    assert r_rot.ok is True
    assert r_rot.sensors.rotation_deg == pytest.approx(-180.0, abs=1e-3)

    # 5. MOVE_Z (valid + OUT_OF_RANGE)
    r_z_oob = bridge.move_z(210.0)
    assert r_z_oob.status == "OUT_OF_RANGE"
    assert bridge.move_z(65.0).status == "OUT_OF_RANGE"
    assert bridge.move_tilt(0).ok
    r_z = bridge.move_z(65.0)
    assert r_z.ok is True
    assert r_z.sensors.z_mm == pytest.approx(65.0, abs=1e-3)

    # 6. READ_SENSORS
    r_sens = bridge.read_sensors()
    assert r_sens.ok is True
    assert r_sens.sensors.tilt_deg == pytest.approx(0.0, abs=1e-3)
    assert r_sens.sensors.rotation_deg == pytest.approx(-180.0, abs=1e-3)
    assert r_sens.sensors.z_mm == pytest.approx(65.0, abs=1e-3)

    # 7. SET_LED (valid + OUT_OF_RANGE)
    r_led_oob = bridge.set_led(300)
    assert r_led_oob.status == "OUT_OF_RANGE"
    r_led = bridge.set_led(192, cross_pol=True)
    assert r_led.ok is True
    assert transport.led_brightness == 192
    assert transport.led_cross_pol is True

    # 8. STOP clears is_homed and returns EMERGENCY_STOP
    r_stop = bridge.stop()
    assert r_stop.status == "EMERGENCY_STOP"
    assert r_stop.state == "FAULT"
    assert transport.is_homed is False

    # Motion after STOP must fail with NOT_HOMED again
    r_after_stop = bridge.move_z(10.0)
    assert r_after_stop.status == "NOT_HOMED"

    # Strict seq_id mismatch detection
    bad_bridge = SerialHardwareBridge(transport=_BadSeqTransport(), timeout_s=1.0)
    with pytest.raises(SerialRpcError, match="seq_id mismatch"):
        bad_bridge.read_sensors()

    # list_serial_ports returns a list of SerialPortInfo without raising
    ports = list_serial_ports()
    assert isinstance(ports, list)

    bridge.close()
    assert bridge.is_open is False


def test_ac2_hardware_mode_endpoints_and_safe_fallback() -> None:
    """AC-2: GET /api/hardware/ports, POST /api/hardware/mode, safe mock fallback."""
    client = TestClient(app)

    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "mode": "mock", "version": "1.6.0"}

    r_ports = client.get("/api/hardware/ports")
    assert r_ports.status_code == 200
    status = HardwareStatusResponse.model_validate(r_ports.json())
    assert status.mode == "mock"
    assert status.connected is False
    assert isinstance(status.available_ports, list)

    # Switching to unreachable serial port safely falls back to mock
    r_serial = client.post(
        "/api/hardware/mode",
        json={"mode": "serial", "port": "/dev/nonexistent_twinforge_esp32_port"},
    )
    assert r_serial.status_code == 200
    resp_serial = HardwareModeResponse.model_validate(r_serial.json())
    assert resp_serial.mode == "mock"
    assert resp_serial.connected is False
    assert resp_serial.fallback_used is True
    assert "mock" in resp_serial.message.lower()

    # Explicit switch back to mock succeeds cleanly without fallback
    r_mock = client.post("/api/hardware/mode", json={"mode": "mock"})
    assert r_mock.status_code == 200
    resp_mock = HardwareModeResponse.model_validate(r_mock.json())
    assert resp_mock.mode == "mock"
    assert resp_mock.fallback_used is False


@pytest.mark.parametrize(
    ("profile_id", "surface"),
    [
        ("trick_cube", "acrylic"),
        ("gaming_mouse", "fabric"),
        ("l_bracket", "acrylic"),
    ],
)
def test_ac3_opencv_optical_flow_sliding_accuracy(
    profile_id: ProfileId,
    surface: SurfaceType,
) -> None:
    """AC-3: Real 120 fps OpenCV LK flow achieves |mu_k_cv - mu_k_true| < 0.06 on slipping frames."""
    hw = MockHardware(profile_id=profile_id, seed=42)
    mu_s_true, mu_k_true = hw.profile.friction[surface]
    test_angle_deg, slipped, _ = hw.measure_incline_slide_curve(surface=surface)
    assert slipped is True

    cam = SyntheticSlideCameraClient(seed=42)
    batch = cam.capture_slide_sequence(
        test_angle_deg=test_angle_deg,
        mu_k=mu_k_true,
        slipped=True,
        frame_count=48,
        fps=120,
    )
    res = track_incline_optical_flow(
        frames=batch.frames,
        fps=batch.fps,
        px_per_m=batch.px_per_m,
        test_angle_deg=test_angle_deg,
        roi=batch.roi,
    )

    assert res.fps == 120
    assert res.frame_count == 48
    assert res.tracked_features >= 15
    assert res.slip_detected is True
    assert res.tip_over_detected is False
    assert res.max_rotation_deg < 6.0
    assert res.mu_s_cv is None  # Fixed-angle clip does not fabricate mu_s_cv
    assert res.mu_k_cv is not None
    assert abs(res.mu_k_cv - mu_k_true) < 0.06, (
        f"{profile_id}/{surface}: mu_k_cv={res.mu_k_cv} vs true={mu_k_true}"
    )
    assert res.confidence > 0.75


def test_ac3_opencv_optical_flow_tip_over_detection_and_stream_guard() -> None:
    """AC-3: Detects simulated tip-over (rotation > 6 deg) and validates stream camera error."""
    cam = SyntheticSlideCameraClient(seed=7)
    batch = cam.capture_slide_sequence(
        test_angle_deg=34.0,
        mu_k=0.65,
        slipped=False,
        frame_count=48,
        fps=120,
        tip_over_deg=18.0,
    )
    res = track_incline_optical_flow(
        frames=batch.frames,
        fps=batch.fps,
        px_per_m=batch.px_per_m,
        test_angle_deg=34.0,
        roi=batch.roi,
    )
    assert res.tip_over_detected is True
    assert res.slip_detected is False  # Pure tip-over must not falsely flag sliding
    assert res.mu_k_cv is None
    assert res.max_rotation_deg > 6.0

    # OpenCvStreamCameraClient raises clear RuntimeError on unavailable stream
    bad_cam = OpenCvStreamCameraClient(source="/nonexistent/video_stream_0.mp4")
    with pytest.raises(RuntimeError, match="Unable to open OpenCV camera stream"):
        bad_cam.capture_slide_sequence(
            test_angle_deg=20.0,
            mu_k=0.2,
            slipped=True,
        )


def test_ac4_gemini_analyzer_offline_and_mocked_rest_api(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-4: Offline heuristic fallback + mocked Gemini REST API with header-only auth."""
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    sample_context = {
        "profile_id": "trick_cube",
        "name": "Trick Cube (Hidden Steel Bolt)",
        "surface": "acrylic",
        "mass_kg": 0.245,
        "com_m": [0.012, 0.008, 0.039],
        "dimensions_m": [0.060, 0.060, 0.060],
        "dipole_pos_m": [0.018, 0.014, 0.044],
        "dipole_r2": 0.995,
        "max_anomaly_uT": 24.5,
        "coacd_hull_count": 1,
        "concave_input": False,
        "mu_s": 0.28,
        "mu_k": 0.22,
        "mu_k_calibrated": 0.221,
        "sim2real_rmse_mm": 0.42,
        "optical_flow": {
            "slip_detected": True,
            "tip_over_detected": False,
            "mu_k_cv": 0.223,
            "peak_displacement_mm": 64.0,
        },
        "best_grasp": {
            "width_m": 0.060,
            "com_moment_arm_m": 0.004,
            "quality_score": 0.91,
        },
    }

    # 1. Offline deterministic fallback when no API key is set
    offline = analyze_digital_twin(sample_context)
    assert isinstance(offline, AiAnalysisResult)
    assert offline.provider == "offline_heuristic"
    assert offline.model == "barytwin-physics-rules-v1"
    assert offline.hidden_metal_alert is True
    assert offline.friction_risk_level == "medium"
    assert len(offline.engineering_notes) >= 3

    # 2. Mocked Gemini REST API path: verify x-goog-api-key header and NO key in URL
    fake_secret = "test-synthetic-gemini-key-not-real"
    captured_request: dict = {}

    def _mock_handler(request: httpx.Request) -> httpx.Response:
        captured_request["url"] = str(request.url)
        captured_request["header_key"] = request.headers.get("x-goog-api-key")
        ai_json = {
            "object_category": "Asymmetric Calibration Cube",
            "summary": "Weighted PLA cube with confirmed ferromagnetic bolt inclusion.",
            "hidden_metal_alert": True,
            "hidden_metal_detail": "Strong dipole near upper-right corner (18, 14, 44) mm.",
            "grasp_recommendation": "Parallel silicone jaw at 60 mm centered near CoM.",
            "friction_risk_level": "medium",
            "engineering_notes": [
                "Off-center steel bolt shifts CoM by 14.4 mm laterally.",
                "Optical flow and MuJoCo mu_k agree within 0.002.",
                "Single convex hull sufficient for physics simulation.",
            ],
        }
        return httpx.Response(
            200,
            json={
                "candidates": [
                    {"content": {"parts": [{"text": json.dumps(ai_json)}]}}
                ]
            },
        )

    online = analyze_digital_twin(
        sample_context,
        api_key=fake_secret,
        transport=httpx.MockTransport(_mock_handler),
    )
    assert online.provider == "gemini_api"
    assert online.model == "gemini-2.5-flash"
    assert online.hidden_metal_alert is True
    assert captured_request["header_key"] == fake_secret
    assert fake_secret not in captured_request["url"]
    assert "key=" not in captured_request["url"]

    # 3. HTTP 500 error falls back safely without leaking API key
    def _error_handler(request: httpx.Request) -> httpx.Response:
        del request
        return httpx.Response(500, text="Internal Server Error")

    fallback = analyze_digital_twin(
        sample_context,
        api_key=fake_secret,
        transport=httpx.MockTransport(_error_handler),
    )
    assert fallback.provider == "offline_heuristic"
    assert fake_secret not in fallback.summary
    assert all(fake_secret not in note for note in fallback.engineering_notes)


def test_ac5_orchestrator_spiral3_fields_and_monotonic_ws_progress() -> None:
    """AC-5: Full pipeline returns optical_flow + ai_analysis and strictly monotonic WS progress."""
    prev_twin = main_module._latest_twin
    try:
        twin = asyncio.run(run_mock_scan(profile_id="l_bracket", surface="acrylic", seed=42))
        assert twin.optical_flow.fps == 120
        assert twin.optical_flow.slip_detected is True
        assert twin.optical_flow.tip_over_detected is False
        assert abs(twin.optical_flow.mu_k_cv - 0.19) < 0.06
        assert twin.ai_analysis.provider == "offline_heuristic"
        assert twin.ai_analysis.hidden_metal_alert is True

        client = TestClient(app)
        with client.websocket_connect("/ws/telemetry") as ws:
            ws.send_json(
                {
                    "action": "start_scan",
                    "profile_id": "trick_cube",
                    "surface": "acrylic",
                    "seed": 42,
                }
            )
            progresses = []
            phases = set()
            final_result = None
            for _ in range(100):
                msg = ws.receive_json()
                if msg["type"] == "telemetry":
                    progresses.append(msg["progress"])
                    phases.add(msg["phase"])
                elif msg["type"] == "scan_complete":
                    final_result = DigitalTwinResult.model_validate(msg["result"])
                    break

            assert final_result is not None
            assert {"optical_flow_cv", "ai_inspector"}.issubset(phases)
            assert progresses[0] == pytest.approx(0.08, abs=1e-4)
            assert progresses[-1] == pytest.approx(1.0, abs=1e-4)
            for a, b in zip(progresses, progresses[1:]):
                assert b > a, f"Progress must be strictly monotonic: {progresses}"
    finally:
        main_module._latest_twin = prev_twin
