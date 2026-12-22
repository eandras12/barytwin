"""Spiral 6 negative controls and offline physical export checks."""

import asyncio
from io import BytesIO
from types import SimpleNamespace
import xml.etree.ElementTree as ET

import cv2
import mujoco
import numpy as np
import pytest
import trimesh

from backend.hardware.camera_client import OpenCvStreamCameraClient, SyntheticSlideCameraClient
from backend.hardware.mock_hardware import MAG_SENSOR_RADIUS_M, MockHardware, RawMagneticSample
from backend.models import GeometryData
from backend.pipeline import magnetic_xray, sim2real_cal, vision_mesh
from backend.pipeline.exporter import export_glb, export_hull_stl, export_mjcf, export_urdf
from backend.pipeline.friction_tracker import track_incline_optical_flow
from backend.pipeline.grasp_synthesis import synthesize_grasps
from backend.pipeline.orchestrator import run_mock_scan


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)


def test_dipole_against_independent_scalar_potential():
    # Avoid the simulator's vector-field function: use the negative numerical
    # gradient of a scalar potential at sensor positions off the default grid.
    location = np.array([-0.009, 0.023, 0.037])
    moment = np.array([0.007, -0.003, 0.015])

    def potential(p):
        r = p - location
        return 1e-7 * np.dot(moment, r) / np.linalg.norm(r)**3

    samples = []
    for z in [0.010, 0.034, 0.062]:
        for angle in range(0, 360, 20):
            rad = np.deg2rad(-angle)
            p = np.array([0.089 * np.cos(rad), 0.089 * np.sin(rad), z])
            delta = np.array([
                (potential(p - d) - potential(p + d)) / 2e-6 for d in np.eye(3) * 1e-6
            ])
            c, s = np.cos(rad), np.sin(rad)
            lab = np.array([[c, s, 0], [-s, c, 0], [0, 0, 1]]) @ delta
            samples.append(RawMagneticSample(angle, z, p, lab, np.zeros(3), delta))
    fit = magnetic_xray.localize_magnetic_dipole(samples, 0.089).dipole
    assert fit is not None
    assert np.allclose(fit.position_m, location, atol=1e-5)
    assert np.allclose(fit.moment_Am2, moment, atol=1e-5)


def test_dipole_requires_spatial_information_and_field_variation():
    samples = MockHardware("trick_cube").measure_cylindrical_magnetic_scan()
    with pytest.raises(ValueError, match="azimuths"):
        magnetic_xray.localize_magnetic_dipole([samples[0]] * 72, MAG_SENSOR_RADIUS_M)
    rng = np.random.default_rng(42)
    for constant in ([0.0] * 3, [0.002, 0.001, -0.003], None):
        for sample in samples:
            sample.delta_b_body_T = np.array(constant) if constant else rng.normal(0, 1e-7, 3)
        field = magnetic_xray.localize_magnetic_dipole(samples, MAG_SENSOR_RADIUS_M)
        assert field.dipole is None
        assert len(field.samples) == len(samples)
    samples[0].delta_b_body_T[0] = np.nan
    with pytest.raises(ValueError, match="finite"):
        magnetic_xray.localize_magnetic_dipole(samples, MAG_SENSOR_RADIUS_M)


def test_optimizer_failure_is_not_an_estimate(monkeypatch):
    hw = MockHardware("trick_cube")
    monkeypatch.setattr(magnetic_xray, "least_squares",
                        lambda *_, **kw: SimpleNamespace(x=np.zeros(6), success=False))
    with pytest.raises(RuntimeError, match="converge"):
        magnetic_xray.localize_magnetic_dipole(
            hw.measure_cylindrical_magnetic_scan(), MAG_SENSOR_RADIUS_M
        )
    angle, slipped, curve = hw.measure_incline_slide_curve("fabric")
    monkeypatch.setattr(sim2real_cal, "minimize_scalar",
                        lambda *_, **kw: SimpleNamespace(x=0.4, success=False))
    with pytest.raises(RuntimeError, match="converge"):
        _fit(curve, angle, slipped)


def _fit(curve, angle=30.0, slipped=True):
    return sim2real_cal.calibrate_sim2real_mujoco(
        mass_kg=0.245, dimensions_m=(0.06,) * 3, surface="fabric", test_angle_deg=angle,
        slipped=slipped, measured_curve=curve, mu_k_initial=0.82,
    )


@pytest.mark.parametrize("curve", [
    [], [(0, 0)], [(0, 0), (0.1, 0), (0.2, 0)],
    [(0, 0), (0.1, 5), (0.1, 10)], [(0, 0), (0.1, np.nan), (0.2, 10)],
    [(0, 0), (0.1, 300), (0.2, 600)], [(0, 0), (0.1, 75), (0.2, 5)],
])
def test_bad_slide_traces_are_not_successful_calibrations(curve):
    with pytest.raises(ValueError):
        _fit(curve)


def test_friction_estimates_independent_of_prior():
    angle, slipped, curve = MockHardware("trick_cube").measure_incline_slide_curve("fabric")
    fit = _fit(curve, angle, slipped)
    assert fit.mu_k_measured_est == pytest.approx(0.40, abs=0.005)
    assert fit.mu_k_calibrated == pytest.approx(0.40, abs=0.005)
    with pytest.raises(ValueError, match="No-slip"):
        _fit(curve, angle, False)


def test_visual_hull_maintains_units_and_has_no_internal_faces():
    adapter = vision_mesh.VisualHullAdapter(resolution=10)
    with pytest.raises(ValueError, match="No occupied"):
        adapter.reconstruct(silhouette_fn=lambda u, v, p: np.zeros_like(u, dtype=bool))
    geometry = adapter.reconstruct(bounds_m=(0.060, 0.060, 0.050))
    mesh = trimesh.Trimesh(geometry.vertices, geometry.faces, process=False)
    assert mesh.is_volume
    assert np.allclose(mesh.bounds, [[-0.03, -0.03, 0], [0.03, 0.03, 0.05]])
    assert mesh.euler_number == 2


def test_open_and_incomplete_meshes_cannot_pass_as_coacd(monkeypatch):
    geometry = MockHardware("trick_cube").get_geometry()
    broken = geometry.model_copy(deep=True)
    broken.faces.pop()
    with pytest.raises(ValueError, match="watertight"):
        vision_mesh.SyntheticWatertightAdapter().reconstruct(broken)
    broken.faces[0][0] = -1
    with pytest.raises(ValueError, match="indices"):
        vision_mesh.run_coacd_decomposition(broken)
    monkeypatch.setattr(vision_mesh.coacd, "run_coacd", lambda *_, **kw: [])
    with pytest.raises(RuntimeError, match="no collision"):
        vision_mesh.run_coacd_decomposition(geometry, adapter_used="empty_decomposition")


def test_grasp_requires_friction_and_continuous_material():
    hw = MockHardware("l_bracket")
    assert synthesize_grasps(hw.get_geometry(), hw.profile.true_com_m, 0).best_grasp is None
    with pytest.raises(ValueError, match="friction"):
        synthesize_grasps(hw.get_geometry(), hw.profile.true_com_m, -0.5)

    # A thin slot 25% of the way along the grasp eluded the old five probes.
    left = trimesh.creation.box(extents=[0.0195, 0.02, 0.02])
    right = trimesh.creation.box(extents=[0.0595, 0.02, 0.02])
    left.apply_translation([-0.03025, 0, 0.01])
    right.apply_translation([0.01025, 0, 0.01])
    mesh = trimesh.util.concatenate([left, right])
    geometry = GeometryData(
        kind="mesh", dimensions_m=mesh.extents.tolist(),
        vertices=mesh.vertices.tolist(), faces=mesh.faces.tolist(),
    )
    result = synthesize_grasps(geometry, [0, 0, 0.01], 0.72, min_width_m=0.075)
    assert result.candidates == []


def test_no_friction_from_untracked_or_impossible_motion(monkeypatch):
    clip = SyntheticSlideCameraClient().capture_slide_sequence(
        test_angle_deg=30, slipped=True, mu_k=0.2, fps=60, frame_count=22
    )
    assert clip.source == "synthetic_60fps"
    # The same apparent acceleration at zero incline would require a driving force.
    invalid = track_incline_optical_flow(clip.frames, clip.fps, clip.px_per_m, 0, roi=clip.roi)
    assert invalid.slip_detected
    assert invalid.mu_k_cv is None
    monkeypatch.setattr(cv2, "calcOpticalFlowPyrLK", lambda *_, **kw: (None, None, None))
    lost = track_incline_optical_flow(clip.frames, clip.fps, clip.px_per_m, 30, roi=clip.roi)
    assert lost.tracked_features == 0
    assert lost.confidence == 0.0
    assert lost.mu_k_cv is None


def test_stream_must_not_relabel_30fps_as_120(monkeypatch):
    stream = SimpleNamespace(isOpened=lambda: True, get=lambda _: 30, release=lambda: None)
    monkeypatch.setattr(cv2, "VideoCapture", lambda _: stream)
    client = OpenCvStreamCameraClient(0)
    with pytest.raises(RuntimeError, match="frame rate"):
        client.capture_slide_sequence(test_angle_deg=30, mu_k=0.2, slipped=True)
    assert client._cap is None


@pytest.mark.parametrize("profile", ["trick_cube", "gaming_mouse", "l_bracket"])
@pytest.mark.parametrize("surface", ["acrylic", "silicone", "fabric"])
def test_export_matrix_with_physical_contact(profile, surface):
    twin = asyncio.run(run_mock_scan(profile, surface))
    assert twin.source == "mock"
    assert twin.sim2real.slipped and twin.sim2real.rmse_mm < 5
    assert twin.optical_flow.mu_k_cv == pytest.approx(twin.sim2real.mu_k_calibrated, abs=0.02)

    urdf = export_urdf(twin)
    mjcf = export_mjcf(twin)
    for xml in (urdf, mjcf):
        assert twin.scan_id in xml and "geometry=synthetic" in xml and "source=mock" in xml
    robot = ET.fromstring(urdf)
    assert robot.find(".//visual/geometry/mesh").get("filename") == f"{profile}.glb"
    collisions = robot.findall(".//collision/geometry/mesh")
    assert len(collisions) == twin.coacd_collision.hull_count > 0
    for i, element in enumerate(collisions):
        assert element.get("filename") == f"{profile}_hull_{i}.stl"
        stl = export_hull_stl(twin, i)
        assert twin.scan_id.encode() in stl[:80] and b"geometry=synthetic" in stl[:80]
        hull = trimesh.load_mesh(BytesIO(stl), file_type="stl")
        assert hull.is_volume and hull.is_convex
        assert hull.volume * 1e6 == pytest.approx(twin.coacd_collision.hulls[i].volume_cm3, abs=0.001)
    glb = export_glb(twin)
    assert twin.scan_id.encode() in glb and b"synthetic" in glb
    visual = trimesh.load_mesh(BytesIO(glb), file_type="glb")
    assert visual.is_volume
    assert np.allclose(visual.extents, twin.geometry.dimensions_m)

    model = mujoco.MjModel.from_xml_string(mjcf)
    assert model.ngeom == len(collisions)
    assert model.body_mass[1] == pytest.approx(twin.physics_com.mass_kg)
    assert np.allclose(model.body_ipos[1], twin.physics_com.com_m)
    assert np.allclose(model.geom_friction[:, 0], twin.sim2real.mu_k_calibrated)
    principal = np.sort(model.body_inertia[1])
    assert principal[0] > 0 and principal[2] < sum(principal[:2])

    # The exported free body falls in a vacuum. Add a plane below it and
    # require actual contacts, not merely a successful simulation call.
    root = ET.fromstring(mjcf)
    ET.SubElement(root.find("worldbody"), "geom", type="plane", size="1 1 0.01", pos="0 0 -0.03")
    scene = mujoco.MjModel.from_xml_string(ET.tostring(root, encoding="unicode"))
    data = mujoco.MjData(scene)
    contacts = 0
    for _ in range(100):
        mujoco.mj_step(scene, data)
        assert np.isfinite(data.qpos).all() and np.isfinite(data.qvel).all()
        contacts += data.ncon
    assert contacts > 0
    assert -0.04 < data.qpos[2] < -0.015


def test_inconsistent_mass_and_geometry_are_not_exported():
    twin = asyncio.run(run_mock_scan())
    twin.physics_com.com_m = [0.5, 0.0, 0.03]
    with pytest.raises(ValueError, match="convex hull"):
        export_mjcf(twin)
    twin.physics_com.mass_kg = 0
    with pytest.raises(ValueError, match="mass"):
        export_urdf(twin)


def test_no_slip_file_declares_prior_instead_of_fit():
    twin = asyncio.run(run_mock_scan())
    twin.sim2real.slipped = False
    twin.sim2real.mu_k_calibrated = 0.91
    xml = export_mjcf(twin)
    assert "kinetic_fit=none" in xml
    model = mujoco.MjModel.from_xml_string(xml)
    assert np.allclose(model.geom_friction[:, 0], twin.physics_com.active_friction.mu_k)
    twin.coacd_collision.hulls.clear()
    with pytest.raises(ValueError, match="collision hulls"):
        export_mjcf(twin)
