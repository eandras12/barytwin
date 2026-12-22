"""Digital Twin exporters for URDF, MuJoCo MJCF, and binary glTF 2.0 (GLB).

The inertia tensor is a uniform-density geometric estimate about the supplied
CoM. The mass distribution inside the object is not measured. Keep provenance
alongside the geometry so detached files retain the synthetic data warning.
"""

from __future__ import annotations

from typing import Tuple
import xml.etree.ElementTree as ET

import numpy as np
import trimesh
from scipy.spatial import ConvexHull

from backend.models import DigitalTwinResult
from backend.pipeline.vision_mesh import _ensure_outward_trimesh


def _provenance(twin: DigitalTwinResult) -> dict[str, str]:
    return {
        "scan_id": twin.scan_id,
        "source": twin.source,
        "geometry": twin.geometry_source,
        "friction": twin.friction_source,
        "kinetic_fit": "simulated_slide" if twin.sim2real.slipped else "none",
        "inertia": "uniform_mesh_estimate",
        "flip": (
            "unavailable" if twin.physics_com.com_flipped_m is None
            else "passed" if twin.physics_com.passed_validation else "failed"
        ),
    }


def _annotate_xml(root: ET.Element, twin: DigitalTwinResult) -> None:
    fields = " ".join(f"{key}={value}" for key, value in _provenance(twin).items())
    root.append(ET.Comment(f" BaryTwin {fields} "))


def _compute_trimesh_and_full_inertia(
    twin: DigitalTwinResult,
) -> Tuple[trimesh.Trimesh, Tuple[float, float, float, float, float, float]]:
    """Build an outward-oriented Trimesh and compute symmetric 3x3 inertia about measured CoM.

    Returns (tm, (ixx, iyy, izz, ixy, ixz, iyz)) in kg*m^2 (MuJoCo fullinertia order).
    """
    collision = twin.coacd_collision
    if (
        not collision.hulls or len(collision.hulls) != collision.hull_count
        or any(h.index != i for i, h in enumerate(collision.hulls))
    ):
        raise ValueError("Missing or inconsistent collision hulls.")
    verts = np.asarray(twin.geometry.vertices, dtype=np.float64)
    faces = np.asarray(twin.geometry.faces, dtype=np.int64)
    tm = _ensure_outward_trimesh(verts, faces, process=False)
    mass_kg = float(twin.physics_com.mass_kg)
    com = np.asarray(twin.physics_com.com_m, dtype=float)
    if not np.isfinite(mass_kg) or mass_kg <= 0.0:
        raise ValueError("A positive finite mass is required for export.")
    if com.shape != (3,) or not np.isfinite(com).all():
        raise ValueError("A finite 3D CoM is required for export.")
    # A concave object's CoM may lie outside its solid but never outside
    # its convex hull. Allow one micrometre for the API coordinate rounding.
    planes = ConvexHull(verts).equations
    if np.any(planes[:, :3] @ com + planes[:, 3] > 1e-6):
        raise ValueError("Measured CoM lies outside the selected profile's convex hull.")

    tm.density = mass_kg / float(tm.volume)
    inertia_mat = np.asarray(tm.moment_inertia, dtype=float).copy()
    d = np.asarray(tm.center_mass, dtype=float) - com
    inertia_mat += mass_kg * (float(np.dot(d, d)) * np.eye(3) - np.outer(d, d))
    inertia_mat = 0.5 * (inertia_mat + inertia_mat.T)
    principal = np.linalg.eigvalsh(inertia_mat)
    if not np.isfinite(principal).all() or principal[0] <= 0 or principal[2] > principal[0] + principal[1]:
        raise ValueError("Geometric inertia estimate is not physically valid.")
    ixx, iyy, izz = inertia_mat.diagonal()
    ixy, ixz, iyz = inertia_mat[np.triu_indices(3, 1)]
    return tm, (ixx, iyy, izz, ixy, ixz, iyz)


def export_urdf(twin: DigitalTwinResult) -> str:
    """Export a standards-compliant URDF XML string for the Digital Twin."""
    _, (ixx, iyy, izz, ixy, ixz, iyz) = _compute_trimesh_and_full_inertia(twin)
    com = twin.physics_com.com_m
    mass = twin.physics_com.mass_kg
    pid = twin.profile_id

    robot = ET.Element("robot", {"name": f"barytwin_{pid}"})
    _annotate_xml(robot, twin)
    link = ET.SubElement(robot, "link", {"name": f"{pid}_link"})

    inertial = ET.SubElement(link, "inertial")
    ET.SubElement(
        inertial,
        "origin",
        {"xyz": f"{com[0]:.6f} {com[1]:.6f} {com[2]:.6f}", "rpy": "0 0 0"},
    )
    ET.SubElement(inertial, "mass", {"value": f"{mass:.6f}"})
    ET.SubElement(
        inertial,
        "inertia",
        {
            "ixx": f"{ixx:.8e}",
            "ixy": f"{ixy:.8e}",
            "ixz": f"{ixz:.8e}",
            "iyy": f"{iyy:.8e}",
            "iyz": f"{iyz:.8e}",
            "izz": f"{izz:.8e}",
        },
    )

    visual = ET.SubElement(link, "visual", {"name": f"{pid}_visual"})
    ET.SubElement(visual, "origin", {"xyz": "0 0 0", "rpy": "0 0 0"})
    v_geom = ET.SubElement(visual, "geometry")
    ET.SubElement(v_geom, "mesh", {"filename": f"{pid}.glb", "scale": "1 1 1"})

    for hull in twin.coacd_collision.hulls:
        coll = ET.SubElement(link, "collision", {"name": f"{pid}_coacd_hull_{hull.index}"})
        ET.SubElement(coll, "origin", {"xyz": "0 0 0", "rpy": "0 0 0"})
        c_geom = ET.SubElement(coll, "geometry")
        ET.SubElement(
            c_geom,
            "mesh",
            {"filename": f"{pid}_hull_{hull.index}.stl", "scale": "1 1 1"},
        )

    ET.indent(robot)
    xml_body = ET.tostring(robot, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + xml_body + "\n"


def export_mjcf(twin: DigitalTwinResult) -> str:
    """Export a MuJoCo MJCF XML string with inline CoACD convex mesh assets.

    Loads directly via `mujoco.MjModel.from_xml_string(xml)`.
    """
    _, (ixx, iyy, izz, ixy, ixz, iyz) = _compute_trimesh_and_full_inertia(twin)
    com = twin.physics_com.com_m
    mass = twin.physics_com.mass_kg
    mu_k = (
        twin.sim2real.mu_k_calibrated
        if twin.sim2real.slipped
        else twin.physics_com.active_friction.mu_k
    )
    if not np.isfinite(mu_k) or mu_k < 0:
        raise ValueError("Invalid friction coefficient.")
    pid = twin.profile_id

    mj = ET.Element("mujoco", {"model": f"barytwin_{pid}"})
    _annotate_xml(mj, twin)
    ET.SubElement(mj, "compiler", {"angle": "radian"})
    ET.SubElement(mj, "option", {"gravity": "0 0 -9.80665", "timestep": "0.002"})

    asset = ET.SubElement(mj, "asset")
    for hull in twin.coacd_collision.hulls:
        vertex_tokens = []
        for v in hull.vertices:
            vertex_tokens.append(f"{v[0]:.6f} {v[1]:.6f} {v[2]:.6f}")
        ET.SubElement(
            asset,
            "mesh",
            {
                "name": f"hull_{hull.index}",
                "vertex": " ".join(vertex_tokens),
            },
        )

    worldbody = ET.SubElement(mj, "worldbody")
    body = ET.SubElement(worldbody, "body", {"name": f"{pid}_body", "pos": "0 0 0"})
    ET.SubElement(body, "freejoint", {"name": f"{pid}_freejoint"})
    ET.SubElement(
        body,
        "inertial",
        {
            "pos": f"{com[0]:.6f} {com[1]:.6f} {com[2]:.6f}",
            "mass": f"{mass:.6f}",
            "fullinertia": f"{ixx:.8e} {iyy:.8e} {izz:.8e} {ixy:.8e} {ixz:.8e} {iyz:.8e}",
        },
    )

    friction_str = f"{mu_k:.4f} 0.005 0.0001"
    for hull in twin.coacd_collision.hulls:
        ET.SubElement(
            body,
            "geom",
            {
                "name": f"hull_{hull.index}_geom",
                "type": "mesh",
                "mesh": f"hull_{hull.index}",
                "condim": "3",
                "friction": friction_str,
            },
        )

    ET.indent(mj)
    return ET.tostring(mj, encoding="unicode") + "\n"


def export_glb(twin: DigitalTwinResult) -> bytes:
    """Export a valid binary glTF 2.0 (.glb) representation of the Digital Twin mesh."""
    tm, _ = _compute_trimesh_and_full_inertia(twin)
    scene = trimesh.Scene()
    scene.metadata["barytwin"] = _provenance(twin)
    scene.add_geometry(tm, node_name=twin.profile_id, geom_name=f"{twin.profile_id}_mesh")
    glb_data = scene.export(file_type="glb")
    if not isinstance(glb_data, (bytes, bytearray)):
        raise RuntimeError("Trimesh GLB export did not return binary bytes.")
    return bytes(glb_data)


def export_hull_stl(twin: DigitalTwinResult, hull_index: int) -> bytes:
    """Export an individual CoACD convex collision hull as binary STL for URDF loaders."""
    matching = [h for h in twin.coacd_collision.hulls if h.index == hull_index]
    if not matching:
        raise IndexError(f"CoACD hull index {hull_index} not found.")
    hull = matching[0]
    tm = _ensure_outward_trimesh(
        vertices=np.asarray(hull.vertices, dtype=np.float64),
        faces=np.asarray(hull.faces, dtype=np.int64),
        process=False,
    )
    if not tm.is_convex:
        raise ValueError("Invalid convex collision hull.")
    stl_data = tm.export(file_type="stl")
    if not isinstance(stl_data, (bytes, bytearray)) or len(stl_data) < 84:
        raise RuntimeError("Trimesh did not return a binary STL.")
    # Binary STL reserves an 80-byte header before its triangle count.
    header = f"BaryTwin source={twin.source} geometry=synthetic {twin.scan_id}".encode("ascii")
    return header[:80].ljust(80, b" ") + stl_data[80:]
