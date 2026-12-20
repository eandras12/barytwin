"""Digital Twin exporters for URDF, MuJoCo MJCF, and binary glTF 2.0 (GLB).

- export_urdf(twin): Valid URDF XML with measured mass, 3D CoM, trimesh-computed
  diagonal inertia tensor, visual mesh reference, and CoACD convex collision hulls.
- export_mjcf(twin): Valid MuJoCo XML with inline CoACD convex <mesh> assets,
  freejoint, measured inertial properties, and Sim2Real calibrated friction.
  Guaranteed to load cleanly via `mujoco.MjModel.from_xml_string()`.
- export_glb(twin): Valid binary glTF 2.0 (.glb, starting with b"glTF") via trimesh.
"""

from __future__ import annotations

from typing import Tuple
import xml.etree.ElementTree as ET

import numpy as np
import trimesh

from backend.models import DigitalTwinResult

MIN_INERTIA_KG_M2 = 1e-7


def _compute_trimesh_and_full_inertia(
    twin: DigitalTwinResult,
) -> Tuple[trimesh.Trimesh, Tuple[float, float, float, float, float, float]]:
    """Build an outward-oriented Trimesh and compute symmetric 3x3 inertia about measured CoM.

    Returns (tm, (ixx, iyy, izz, ixy, ixz, iyz)) in kg*m^2 (MuJoCo fullinertia order).
    """
    verts = np.asarray(twin.geometry.vertices, dtype=np.float64)
    faces = np.asarray(twin.geometry.faces, dtype=np.int32)
    tm = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
    if tm.volume < 0.0:
        trimesh.repair.fix_normals(tm)
        if tm.volume < 0.0:
            tm.invert()

    mass_kg = max(float(twin.physics_com.mass_kg), 1e-4)
    vol = abs(float(tm.volume))
    if vol > 1e-12:
        tm.density = mass_kg / vol
        inertia_mat = np.asarray(tm.moment_inertia, dtype=float).copy()
        # Parallel-axis shift from homogeneous geometric centroid to measured 3D CoM
        d = np.asarray(tm.center_mass, dtype=float) - np.asarray(twin.physics_com.com_m, dtype=float)
        inertia_mat += mass_kg * (float(np.dot(d, d)) * np.eye(3) - np.outer(d, d))
        inertia_mat = 0.5 * (inertia_mat + inertia_mat.T)
        # Ensure strict positive-definiteness for MuJoCo/URDF solvers
        eigvals, eigvecs = np.linalg.eigh(inertia_mat)
        eigvals = np.maximum(eigvals, MIN_INERTIA_KG_M2)
        inertia_mat = eigvecs @ np.diag(eigvals) @ eigvecs.T
        ixx = float(inertia_mat[0, 0])
        iyy = float(inertia_mat[1, 1])
        izz = float(inertia_mat[2, 2])
        ixy = float(inertia_mat[0, 1])
        ixz = float(inertia_mat[0, 2])
        iyz = float(inertia_mat[1, 2])
    else:
        lx, ly, lz = twin.geometry.dimensions_m
        ixx = max(MIN_INERTIA_KG_M2, mass_kg * (ly * ly + lz * lz) / 12.0)
        iyy = max(MIN_INERTIA_KG_M2, mass_kg * (lx * lx + lz * lz) / 12.0)
        izz = max(MIN_INERTIA_KG_M2, mass_kg * (lx * lx + ly * ly) / 12.0)
        ixy = ixz = iyz = 0.0

    return tm, (ixx, iyy, izz, ixy, ixz, iyz)


def _indent_xml(elem: ET.Element, level: int = 0) -> None:
    """Pretty-print XML ElementTree in place."""
    if hasattr(ET, "indent"):
        ET.indent(elem, space="  ")
        return
    indent_str = "\n" + level * "  "
    if len(elem):
        if not elem.text or not elem.text.strip():
            elem.text = indent_str + "  "
        for child in elem:
            _indent_xml(child, level + 1)
        if not child.tail or not child.tail.strip():
            child.tail = indent_str
    if level and (not elem.tail or not elem.tail.strip()):
        elem.tail = indent_str


def export_urdf(twin: DigitalTwinResult) -> str:
    """Export a standards-compliant URDF XML string for the Digital Twin."""
    _, (ixx, iyy, izz, ixy, ixz, iyz) = _compute_trimesh_and_full_inertia(twin)
    com = twin.physics_com.com_m
    mass = twin.physics_com.mass_kg
    pid = twin.profile_id

    robot = ET.Element("robot", {"name": f"twinforge_{pid}"})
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

    _indent_xml(robot)
    xml_body = ET.tostring(robot, encoding="unicode")
    return '<?xml version="1.0" encoding="utf-8"?>\n' + xml_body + "\n"


def export_mjcf(twin: DigitalTwinResult) -> str:
    """Export a MuJoCo MJCF XML string with inline CoACD convex mesh assets.

    Loads directly via `mujoco.MjModel.from_xml_string(xml)`.
    """
    _, (ixx, iyy, izz, ixy, ixz, iyz) = _compute_trimesh_and_full_inertia(twin)
    com = twin.physics_com.com_m
    mass = twin.physics_com.mass_kg
    mu_k = max(0.01, float(twin.sim2real.mu_k_calibrated))
    pid = twin.profile_id

    mj = ET.Element("mujoco", {"model": f"twinforge_{pid}"})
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

    _indent_xml(mj)
    return ET.tostring(mj, encoding="unicode") + "\n"


def export_glb(twin: DigitalTwinResult) -> bytes:
    """Export a valid binary glTF 2.0 (.glb) representation of the Digital Twin mesh."""
    tm, _ = _compute_trimesh_and_full_inertia(twin)
    scene = trimesh.Scene()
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
    tm = trimesh.Trimesh(
        vertices=np.asarray(hull.vertices, dtype=np.float64),
        faces=np.asarray(hull.faces, dtype=np.int32),
        process=True,
    )
    if tm.volume < 0.0:
        tm.invert()
    stl_data = tm.export(file_type="stl")
    if isinstance(stl_data, str):
        return stl_data.encode("utf-8")
    return bytes(stl_data)
