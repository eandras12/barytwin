"""Comprehensive verification suite for TwinForge 3D Vertical Slice 1 (AC-2..AC-6)."""

from __future__ import annotations

import math
from typing import Dict, Tuple

from fastapi.testclient import TestClient
import numpy as np
import pytest

from backend.hardware.mock_hardware import (
    GRAVITY_M_S2,
    MAG_NUM_ANGLES,
    MAG_SENSOR_RADIUS_M,
    MAG_Z_HEIGHTS_M,
    MockHardware,
    PROFILES,
    get_surface_friction_map,
)
from backend.main import app
from backend.models import DigitalTwinResult, ProfileId
from backend.pipeline.grasp_synthesis import synthesize_grasps
from backend.pipeline.magnetic_xray import localize_magnetic_dipole
from backend.pipeline.physics_com import compute_physics_com


def _mesh_signed_volume_and_euler(vertices: np.ndarray, faces: np.ndarray) -> Tuple[float, int, bool]:
    """Verify watertightness (every directed edge has opposite twin), Euler V-E+F, signed volume."""
    v0 = vertices[faces[:, 0]]
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    signed_vol = float(np.sum(np.einsum("ij,ij->i", v0, np.cross(v1, v2))) / 6.0)

    edge_counts: Dict[Tuple[int, int], int] = {}
    undirected_edges = set()
    for f in faces:
        for a, b in ((int(f[0]), int(f[1])), (int(f[1]), int(f[2])), (int(f[2]), int(f[0]))):
            edge_counts[(a, b)] = edge_counts.get((a, b), 0) + 1
            undirected_edges.add((min(a, b), max(a, b)))

    watertight = all(
        count == 1 and edge_counts.get((b, a), 0) == 1
        for (a, b), count in edge_counts.items()
    )
    euler = len(vertices) - len(undirected_edges) + len(faces)
    return signed_vol, euler, watertight


@pytest.mark.parametrize("profile_id", ["trick_cube", "gaming_mouse"])
def test_ac2_mock_hardware_geometry_and_sensors(profile_id: ProfileId) -> None:
    """AC-2: Watertight meshes, cos(theta) normal force scaling, determinism, 144 mag samples."""
    hw1 = MockHardware(profile_id=profile_id, seed=42)
    hw2 = MockHardware(profile_id=profile_id, seed=42)
    profile = PROFILES[profile_id]

    geom = hw1.get_geometry()
    verts = np.array(geom.vertices, dtype=float)
    faces = np.array(geom.faces, dtype=int)

    # Watertight outward-oriented mesh resting on z = 0 with exact dimensions
    signed_vol, euler, watertight = _mesh_signed_volume_and_euler(verts, faces)
    assert watertight, f"{profile_id} mesh must be watertight"
    assert euler == 2, f"{profile_id} mesh Euler characteristic must be 2, got {euler}"
    assert signed_vol > 0.0, f"{profile_id} mesh must have outward CCW normals (vol > 0)"
    assert pytest.approx(float(verts[:, 2].min()), abs=1e-6) == 0.0
    extents = verts.max(axis=0) - verts.min(axis=0)
    assert np.allclose(extents, profile.dimensions_m, atol=1e-4)

    # Load cell cos(theta) normal force scaling & determinism
    sweep1 = hw1.measure_upright_tilt_sweep()
    sweep2 = hw2.measure_upright_tilt_sweep()
    assert len(sweep1) == 5
    for m1, m2 in zip(sweep1, sweep2):
        assert np.allclose(m1.forces_N, m2.forces_N, atol=1e-12)
        expected_fn = profile.mass_kg * GRAVITY_M_S2 * math.cos(math.radians(m1.tilt_deg))
        assert abs(float(np.sum(m1.forces_N)) - expected_fn) < 0.01  # < 1 g error

    # Cylindrical magnetic scan sample count & radius
    mag_samples = hw1.measure_cylindrical_magnetic_scan()
    assert len(mag_samples) == MAG_NUM_ANGLES * len(MAG_Z_HEIGHTS_M)
    radii = [math.hypot(s.pos_body_m[0], s.pos_body_m[1]) for s in mag_samples]
    assert np.allclose(radii, MAG_SENSOR_RADIUS_M, atol=1e-6)


@pytest.mark.parametrize("profile_id", ["trick_cube", "gaming_mouse"])
@pytest.mark.parametrize("seed", [42, 101])
def test_ac3_physics_com_and_flip_and_stitch(profile_id: ProfileId, seed: int) -> None:
    """AC-3: 3D CoM accuracy < 2.0 mm and Flip-and-Stitch cross-validation passes."""
    hw = MockHardware(profile_id=profile_id, seed=seed)
    profile = hw.profile

    upright = hw.measure_upright_tilt_sweep()
    flipped = hw.measure_flipped_tilt_sweep()
    friction_map = get_surface_friction_map(profile)

    result = compute_physics_com(
        upright_measurements=upright,
        flipped_measurements=flipped,
        object_height_m=profile.dimensions_m[2],
        surface="acrylic",
        surface_friction=friction_map,
    )

    true_com = np.array(profile.true_com_m, dtype=float)
    est_com = np.array(result.com_m, dtype=float)
    com_error_mm = float(np.linalg.norm(est_com - true_com) * 1000.0)

    assert abs(result.mass_kg - profile.mass_kg) < 0.001
    assert com_error_mm < 2.0, f"{profile_id} CoM error {com_error_mm:.3f} mm >= 2.0 mm"
    assert result.cross_validation_error_mm < 2.0
    assert result.passed_validation is True
    assert result.tilt_regression_r2 > 0.99

    expected_crit = math.degrees(math.atan(profile.friction["acrylic"][0]))
    assert pytest.approx(result.active_friction.critical_angle_deg, abs=1e-2) == expected_crit
    assert result.active_friction.exceeds_40deg_ceiling is False


@pytest.mark.parametrize("profile_id", ["trick_cube", "gaming_mouse"])
@pytest.mark.parametrize("seed", [42, 101])
def test_ac4_magnetic_dipole_localization(profile_id: ProfileId, seed: int) -> None:
    """AC-4: Dipole localization position error < 3.0 mm and R^2 > 0.95 for both profiles."""
    hw = MockHardware(profile_id=profile_id, seed=seed)
    profile = hw.profile

    raw_samples = hw.measure_cylindrical_magnetic_scan(sensor_radius_m=MAG_SENSOR_RADIUS_M)
    mag_result = localize_magnetic_dipole(
        raw_samples=raw_samples,
        sensor_radius_m=MAG_SENSOR_RADIUS_M,
        true_dipole_pos_m=profile.true_dipole_pos_m,
    )

    assert mag_result.dipole.position_error_mm is not None
    assert mag_result.dipole.position_error_mm < 3.0, (
        f"{profile_id} dipole pos error {mag_result.dipole.position_error_mm:.3f} mm >= 3.0 mm"
    )
    assert mag_result.dipole.r2 > 0.95, (
        f"{profile_id} dipole R^2 {mag_result.dipole.r2:.4f} <= 0.95"
    )
    assert mag_result.max_anomaly_uT > 0.5


@pytest.mark.parametrize("profile_id", ["trick_cube", "gaming_mouse"])
def test_ac5_force_closure_grasp_synthesis(profile_id: ProfileId) -> None:
    """AC-5: At least 1 valid Force-Closure 2-finger grasp with silicone mu_s, ranked."""
    hw = MockHardware(profile_id=profile_id, seed=42)
    profile = hw.profile
    geom = hw.get_geometry()
    silicone_mu_s = profile.friction["silicone"][0]

    grasp_res = synthesize_grasps(
        geometry=geom,
        com_m=profile.true_com_m,
        mu_s=silicone_mu_s,
        gripper_surface="silicone",
    )

    assert len(grasp_res.candidates) >= 1
    assert grasp_res.best_grasp is not None
    assert grasp_res.best_grasp == grasp_res.candidates[0]
    assert grasp_res.gripper_surface == "silicone"

    alpha_max = math.atan(silicone_mu_s)
    prev_score = 2.0
    for idx, cand in enumerate(grasp_res.candidates, start=1):
        assert cand.rank == idx
        assert cand.force_closure is True
        assert cand.quality_score <= prev_score + 1e-9
        prev_score = cand.quality_score

        # Independent Coulomb friction cone verification
        p1 = np.array(cand.p1_m, dtype=float)
        p2 = np.array(cand.p2_m, dtype=float)
        n1 = np.array(cand.n1, dtype=float)
        n2 = np.array(cand.n2, dtype=float)
        u = (p2 - p1) / np.linalg.norm(p2 - p1)
        a1 = math.acos(max(-1.0, min(1.0, float(np.dot(u, -n1)))))
        a2 = math.acos(max(-1.0, min(1.0, float(np.dot(-u, -n2)))))
        assert a1 <= alpha_max + 1e-4
        assert a2 <= alpha_max + 1e-4


def test_ac6_fastapi_rest_and_websocket() -> None:
    """AC-6: FastAPI REST endpoints and live WebSocket telemetry stream."""
    client = TestClient(app)

    # GET /api/health
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json() == {"status": "ok", "mode": "mock", "version": "1.6.0-vs1"}

    # GET /api/profiles
    r_profiles = client.get("/api/profiles")
    assert r_profiles.status_code == 200
    profiles = r_profiles.json()
    ids = {p["id"] for p in profiles}
    assert {"trick_cube", "gaming_mouse"}.issubset(ids)

    # GET /api/twin/latest (auto-generates trick_cube + acrylic if empty)
    r_latest = client.get("/api/twin/latest")
    assert r_latest.status_code == 200
    latest = DigitalTwinResult.model_validate(r_latest.json())
    assert latest.profile_id == "trick_cube"
    assert latest.coordinate_frame == "z_up_meters"

    # POST /api/scan/run with gaming_mouse + silicone
    r_scan = client.post(
        "/api/scan/run",
        json={"profile_id": "gaming_mouse", "surface": "silicone", "seed": 42},
    )
    assert r_scan.status_code == 200
    twin = DigitalTwinResult.model_validate(r_scan.json())
    assert twin.profile_id == "gaming_mouse"
    assert twin.surface == "silicone"
    assert twin.physics_com.passed_validation is True
    assert twin.magnetic_xray.dipole.r2 > 0.95
    assert twin.grasp_synthesis.best_grasp is not None

    # WS /ws/telemetry live scan
    with client.websocket_connect("/ws/telemetry") as ws:
        ws.send_json(
            {
                "action": "start_scan",
                "profile_id": "trick_cube",
                "surface": "fabric",
                "seed": 42,
            }
        )
        phases_seen = set()
        complete_payload = None
        for _ in range(100):
            msg = ws.receive_json()
            if msg["type"] == "telemetry":
                phases_seen.add(msg["phase"])
                assert len(msg["load_cells_g"]) == 3
                assert len(msg["mag_uT"]) == 3
            elif msg["type"] == "scan_complete":
                complete_payload = msg["result"]
                break

        assert complete_payload is not None
        assert {
            "homing",
            "geometry_scan",
            "com_tilt_scan",
            "flip_and_stitch",
            "magnetic_xray",
            "grasp_synthesis",
        }.issubset(phases_seen)
        ws_result = DigitalTwinResult.model_validate(complete_payload)
        assert ws_result.profile_id == "trick_cube"
        assert ws_result.surface == "fabric"
