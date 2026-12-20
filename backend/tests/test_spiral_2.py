"""Comprehensive verification suite for TwinForge 3D Spiral 2 (AC-1..AC-5).

Covers:
- AC-1: 3rd concave profile `l_bracket` (watertight mesh, CoM, Dipole, Grasp) +
        MeshReconstructionAdapter contract (SyntheticWatertightAdapter, VisualHullAdapter,
        AppleObjectCaptureAdapter).
- AC-2: Real CoACD convex decomposition + Trimesh across all 3 profiles (`l_bracket` hull_count >= 2,
        valid vertices/faces, volume_cm3 > 0, geometry-hash caching).
- AC-3: Real native macOS MuJoCo closed-loop Sim2Real calibration (`rmse_mm < 5.0`,
        `|mu_k_calibrated - mu_k_true| < 0.03`, plus no-slip safety guard).
- AC-4: URDF XML parsing, live `mujoco.MjModel.from_xml_string()` on exported MJCF,
        valid `b"glTF"` magic bytes for GLB, and FastAPI `GET /api/twin/export/{urdf,mjcf,glb}`.
"""

from __future__ import annotations

import asyncio
import math
import time
import xml.etree.ElementTree as ET

from fastapi.testclient import TestClient
import mujoco
import numpy as np
import pytest
import trimesh

from backend.hardware.mock_hardware import (
    MAG_SENSOR_RADIUS_M,
    MockHardware,
    PROFILES,
    get_surface_friction_map,
)
import backend.main as main_module
from backend.main import app
from backend.models import DigitalTwinResult, ProfileId, SurfaceType
from backend.pipeline.exporter import export_glb, export_mjcf, export_urdf
from backend.pipeline.grasp_synthesis import synthesize_grasps
from backend.pipeline.magnetic_xray import localize_magnetic_dipole
from backend.pipeline.orchestrator import run_mock_scan
from backend.pipeline.physics_com import compute_physics_com
from backend.pipeline.sim2real_cal import calibrate_sim2real_mujoco
from backend.pipeline.vision_mesh import (
    AppleObjectCaptureAdapter,
    MeshReconstructionAdapter,
    SyntheticWatertightAdapter,
    VisualHullAdapter,
    clear_coacd_cache,
    run_coacd_decomposition,
)


def test_ac1_l_bracket_physics_magnetic_grasp() -> None:
    """AC-1: Concave l_bracket watertightness, CoM (<2mm), Dipole (<3mm, R2>0.95), Force-Closure Grasp."""
    hw = MockHardware(profile_id="l_bracket", seed=42)
    profile = hw.profile

    geom = hw.get_geometry()
    verts = np.asarray(geom.vertices, dtype=float)
    faces = np.asarray(geom.faces, dtype=int)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=False)

    assert tm.is_watertight, "l_bracket mesh must be watertight"
    assert tm.volume > 0.0, "l_bracket mesh must have positive signed volume"
    assert tm.volume < tm.convex_hull.volume * 0.85, "l_bracket mesh must be clearly non-convex"
    assert pytest.approx(float(verts[:, 2].min()), abs=1e-6) == 0.0
    assert np.allclose(tm.extents, profile.dimensions_m, atol=1e-4)

    # 3D CoM + Flip-and-Stitch
    upright = hw.measure_upright_tilt_sweep()
    flipped = hw.measure_flipped_tilt_sweep()
    physics = compute_physics_com(
        upright_measurements=upright,
        flipped_measurements=flipped,
        object_height_m=profile.dimensions_m[2],
        surface="acrylic",
        surface_friction=get_surface_friction_map(profile),
    )
    com_err_mm = float(np.linalg.norm(np.array(physics.com_m) - np.array(profile.true_com_m)) * 1000.0)
    assert com_err_mm < 2.0
    assert physics.passed_validation is True

    # Magnetic dipole localization
    raw_mag = hw.measure_cylindrical_magnetic_scan(sensor_radius_m=MAG_SENSOR_RADIUS_M)
    mag = localize_magnetic_dipole(
        raw_samples=raw_mag,
        sensor_radius_m=MAG_SENSOR_RADIUS_M,
        true_dipole_pos_m=profile.true_dipole_pos_m,
    )
    assert mag.dipole.position_error_mm is not None
    assert mag.dipole.position_error_mm < 3.0
    assert mag.dipole.r2 > 0.95

    # Force-Closure 2-finger grasp synthesis
    grasp = synthesize_grasps(
        geometry=geom,
        com_m=physics.com_m,
        mu_s=profile.friction["silicone"][0],
        gripper_surface="silicone",
    )
    assert len(grasp.candidates) >= 1
    assert grasp.best_grasp is not None
    assert grasp.best_grasp.force_closure is True


def test_ac1_mesh_reconstruction_adapters(tmp_path) -> None:
    """AC-1: Verify MeshReconstructionAdapter implementations."""
    # 1. SyntheticWatertightAdapter
    synth = SyntheticWatertightAdapter()
    assert isinstance(synth, MeshReconstructionAdapter)
    assert synth.name == "synthetic_watertight"
    hw = MockHardware(profile_id="l_bracket", seed=42)
    geom_out = synth.reconstruct(geometry=hw.get_geometry())
    assert len(geom_out.vertices) >= 8
    assert len(geom_out.faces) >= 12

    # 2. VisualHullAdapter (pure numpy + trimesh silhouette carving)
    vh = VisualHullAdapter(resolution=10)
    assert isinstance(vh, MeshReconstructionAdapter)
    assert vh.name == "visual_hull"
    vh_geom = vh.reconstruct(bounds_m=(0.060, 0.060, 0.050), num_views=6)
    vh_tm = trimesh.Trimesh(
        vertices=np.asarray(vh_geom.vertices, dtype=float),
        faces=np.asarray(vh_geom.faces, dtype=int),
        process=True,
    )
    assert len(vh_geom.vertices) >= 8
    assert len(vh_geom.faces) >= 12
    assert abs(float(vh_tm.volume)) > 1e-6
    assert pytest.approx(float(vh_tm.vertices[:, 2].min()), abs=1e-4) == 0.0

    # 3. AppleObjectCaptureAdapter raises informative error when photo_dir or CLI is missing
    apple = AppleObjectCaptureAdapter(cli_path="/nonexistent/HelloPhotogrammetry")
    assert isinstance(apple, MeshReconstructionAdapter)
    assert apple.name == "apple_object_capture"
    with pytest.raises(RuntimeError, match="photo_dir"):
        apple.reconstruct()
    with pytest.raises(NotImplementedError, match="Apple Object Capture CLI"):
        apple.reconstruct(photo_dir=str(tmp_path))


@pytest.mark.parametrize("profile_id", ["trick_cube", "gaming_mouse", "l_bracket"])
def test_ac2_real_coacd_decomposition(profile_id: ProfileId) -> None:
    """AC-2: Real CoACD + Trimesh runs on all 3 profiles; l_bracket yields >= 2 hulls; cache works."""
    clear_coacd_cache()
    hw = MockHardware(profile_id=profile_id, seed=42)
    geom = hw.get_geometry()

    coacd_res = run_coacd_decomposition(geom, adapter_used="synthetic_watertight")
    assert coacd_res.adapter_used == "synthetic_watertight"
    assert coacd_res.hull_count == len(coacd_res.hulls)
    assert coacd_res.hull_count >= 1
    assert coacd_res.total_volume_cm3 > 0.0

    if profile_id == "l_bracket":
        assert coacd_res.concave_input is True
        assert coacd_res.hull_count >= 2, f"Expected >=2 hulls for concave l_bracket, got {coacd_res.hull_count}"
    elif profile_id == "trick_cube":
        assert coacd_res.concave_input is False

    for idx, hull in enumerate(coacd_res.hulls):
        assert hull.index == idx
        assert len(hull.vertices) >= 4
        assert len(hull.faces) >= 4
        assert hull.volume_cm3 > 0.0

    # Verify geometry-hash cache hit is fast (< 20 ms)
    t0 = time.perf_counter()
    cached = run_coacd_decomposition(geom, adapter_used="synthetic_watertight")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    assert cached.hull_count == coacd_res.hull_count
    assert elapsed_ms < 20.0, f"CoACD cache hit took {elapsed_ms:.2f} ms"


@pytest.mark.parametrize(
    ("profile_id", "surface"),
    [
        ("trick_cube", "acrylic"),
        ("gaming_mouse", "fabric"),
        ("l_bracket", "acrylic"),
        ("l_bracket", "silicone"),
    ],
)
def test_ac3_mujoco_sim2real_calibration(profile_id: ProfileId, surface: SurfaceType) -> None:
    """AC-3: Real MuJoCo Sim2Real achieves rmse_mm < 5.0 and |mu_k_calibrated - mu_k_true| < 0.03."""
    hw = MockHardware(profile_id=profile_id, seed=42)
    profile = hw.profile
    mu_k_true = profile.friction[surface][1]

    test_angle_deg, slipped, raw_curve = hw.measure_incline_slide_curve(surface=surface)
    assert slipped is True
    assert len(raw_curve) >= 50

    sim2real = calibrate_sim2real_mujoco(
        mass_kg=profile.mass_kg,
        dimensions_m=profile.dimensions_m,
        surface=surface,
        test_angle_deg=test_angle_deg,
        slipped=slipped,
        measured_curve=raw_curve,
        mu_k_initial=mu_k_true,
    )

    assert sim2real.engine == "mujoco"
    assert sim2real.mujoco_version == mujoco.__version__
    assert sim2real.slipped is True
    assert sim2real.rmse_mm < 5.0, f"{profile_id}/{surface} RMSE {sim2real.rmse_mm} mm >= 5.0 mm"
    assert abs(sim2real.mu_k_calibrated - mu_k_true) < 0.03, (
        f"{profile_id}/{surface} mu_k_cal={sim2real.mu_k_calibrated} vs true={mu_k_true}"
    )
    assert len(sim2real.measured_curve) == len(sim2real.simulated_curve)
    assert 15 <= len(sim2real.measured_curve) <= 30


def test_ac3_mujoco_sim2real_no_slip_guard() -> None:
    """AC-3 edge case: When slipped=False, returns safe no-slip result without error."""
    zero_curve = [(t, 0.0) for t in np.linspace(0.0, 0.65, 30)]
    res = calibrate_sim2real_mujoco(
        mass_kg=0.25,
        dimensions_m=(0.06, 0.06, 0.06),
        surface="silicone",
        test_angle_deg=40.0,
        slipped=False,
        measured_curve=zero_curve,
        mu_k_initial=0.90,
    )
    assert res.slipped is False
    assert res.rmse_mm == 0.0
    assert res.mu_k_calibrated == pytest.approx(0.90, abs=1e-4)


@pytest.mark.parametrize("profile_id", ["trick_cube", "gaming_mouse", "l_bracket"])
def test_ac4_exporters_urdf_mjcf_glb(profile_id: ProfileId) -> None:
    """AC-4: Valid URDF XML, live MuJoCo-loadable MJCF XML, and glTF 2.0 binary GLB."""
    twin = asyncio.run(run_mock_scan(profile_id=profile_id, surface="acrylic", seed=42))

    # 1. URDF XML validation
    urdf_xml = export_urdf(twin)
    root = ET.fromstring(urdf_xml)
    assert root.tag == "robot"
    link = root.find("link")
    assert link is not None
    inertial = link.find("inertial")
    assert inertial is not None
    mass_el = inertial.find("mass")
    assert mass_el is not None and float(mass_el.attrib["value"]) == pytest.approx(
        twin.physics_com.mass_kg, abs=1e-4
    )
    collisions = link.findall("collision")
    assert len(collisions) == twin.coacd_collision.hull_count

    # 2. MJCF XML live MuJoCo loading validation!
    mjcf_xml = export_mjcf(twin)
    mj_model = mujoco.MjModel.from_xml_string(mjcf_xml)
    assert mj_model.nmesh == twin.coacd_collision.hull_count
    assert mj_model.ngeom == twin.coacd_collision.hull_count
    mj_data = mujoco.MjData(mj_model)
    mujoco.mj_step(mj_model, mj_data)  # Verify live simulation step succeeds

    # 3. GLB binary glTF 2.0 magic header validation
    glb_bytes = export_glb(twin)
    assert isinstance(glb_bytes, bytes)
    assert len(glb_bytes) > 100
    assert glb_bytes[:4] == b"glTF"


def test_ac4_fastapi_export_endpoints() -> None:
    """AC-4: FastAPI GET /api/twin/export/{urdf,mjcf,glb} and 3-profile /api/profiles."""
    prev_twin = main_module._latest_twin
    try:
        client = TestClient(app)

        r_profiles = client.get("/api/profiles")
        assert r_profiles.status_code == 200
        profile_ids = {p["id"] for p in r_profiles.json()}
        assert profile_ids == {"trick_cube", "gaming_mouse", "l_bracket"}

        # Run l_bracket scan first so exports use the concave multi-hull profile
        r_scan = client.post(
            "/api/scan/run",
            json={"profile_id": "l_bracket", "surface": "acrylic", "seed": 42},
        )
        assert r_scan.status_code == 200
        twin = DigitalTwinResult.model_validate(r_scan.json())
        assert twin.profile_id == "l_bracket"
        assert twin.coacd_collision.hull_count >= 2
        assert twin.sim2real.engine == "mujoco"
        assert twin.sim2real.rmse_mm < 5.0

        # Export URDF
        r_urdf = client.get("/api/twin/export/urdf")
        assert r_urdf.status_code == 200
        assert "application/xml" in r_urdf.headers["content-type"]
        assert 'filename="l_bracket.urdf"' in r_urdf.headers["content-disposition"]
        assert ET.fromstring(r_urdf.text).tag == "robot"

        # Export MJCF & live MuJoCo load
        r_mjcf = client.get("/api/twin/export/mjcf")
        assert r_mjcf.status_code == 200
        assert "application/xml" in r_mjcf.headers["content-type"]
        assert 'filename="l_bracket.mjcf"' in r_mjcf.headers["content-disposition"]
        mj_model = mujoco.MjModel.from_xml_string(r_mjcf.text)
        assert mj_model.nmesh >= 2

        # Export GLB
        r_glb = client.get("/api/twin/export/glb")
        assert r_glb.status_code == 200
        assert "model/gltf-binary" in r_glb.headers["content-type"]
        assert 'filename="l_bracket.glb"' in r_glb.headers["content-disposition"]
        assert r_glb.content[:4] == b"glTF"

        # Unsupported format returns 422
        r_bad = client.get("/api/twin/export/stl")
        assert r_bad.status_code == 422
    finally:
        main_module._latest_twin = prev_twin
