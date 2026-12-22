"""Rank antipodal two-finger grasps using a soft-finger contact model.

The force_closure flag assumes positive torsional resistance from deformable
pads. Two point contacts alone cannot resist torque about the grasp axis.
This geometric test does not certify motor force or gripper-body clearance.
"""

from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import numpy as np

from backend.models import GeometryData, GraspCandidate, GraspSynthesisResult, SurfaceType
from backend.pipeline.vision_mesh import _ensure_outward_trimesh

MIN_GRIPPER_WIDTH_M = 0.010
MAX_GRIPPER_WIDTH_M = 0.140
MIN_CLEARANCE_Z_M = 0.002
MAX_CONTACT_SAMPLES = 512


def _sample_surface_points(
    vertices: np.ndarray,
    faces: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray]:
    """Deterministically sample (point, outward_normal) pairs on accessible mesh faces.

    Excludes bottom resting faces (n_z < -0.7) and sub-millimeter table contact points.
    Subdivides large triangles via a regular barycentric grid so low-poly meshes
    (such as a 12-triangle box) still yield dense grasp candidates near the CoM.
    """
    points: List[np.ndarray] = []
    normals: List[np.ndarray] = []

    for face in faces:
        v0, v1, v2 = vertices[face[0]], vertices[face[1]], vertices[face[2]]
        cross = np.cross(v1 - v0, v2 - v0)
        norm_len = float(np.linalg.norm(cross))
        if norm_len < 1e-12:
            continue
        normal = cross / norm_len

        # Skip bottom face resting on the turntable (z = 0)
        if normal[2] < -0.7:
            continue

        area = 0.5 * norm_len
        # Choose deterministic subdivision density proportional to triangle size
        grid_n = max(1, min(6, int(round(math.sqrt(area) / 0.009))))
        if grid_n == 1:
            pt = (v0 + v1 + v2) / 3.0
            if pt[2] >= MIN_CLEARANCE_Z_M:
                points.append(pt)
                normals.append(normal)
        else:
            for i in range(grid_n):
                for j in range(grid_n - i):
                    # Barycentric centroid of each sub-triangle cell
                    u = (i + 1.0 / 3.0) / grid_n
                    v = (j + 1.0 / 3.0) / grid_n
                    w = 1.0 - u - v
                    pt = u * v0 + v * v1 + w * v2
                    if pt[2] >= MIN_CLEARANCE_Z_M:
                        points.append(pt)
                        normals.append(normal)

    if not points:
        return np.zeros((0, 3), dtype=float), np.zeros((0, 3), dtype=float)
    return np.array(points, dtype=float), np.array(normals, dtype=float)


def _unobstructed_chord(p1: np.ndarray, p2: np.ndarray, triangles: np.ndarray) -> bool:
    """Reject extra surface crossings along the entire finger approach line.

    The inward contact directions already place both ends within the solid.
    A third intersection indicates an air gap or an obstructed approach.
    Möller–Trumbore line/triangle intersections avoid missing thin slots
    between a fixed set of sample points.
    """
    v0, v1, v2 = triangles
    e1, e2 = v1 - v0, v2 - v0
    direction = p2 - p1
    offset = p1 - v0
    h = np.cross(direction, e2)
    det = np.sum(e1 * h, axis=1)
    nonparallel = np.abs(det) > 1e-16
    inv = np.divide(1.0, det, out=np.zeros_like(det), where=nonparallel)
    q = np.cross(offset, e1)
    u = inv * np.sum(offset * h, axis=1)
    v = inv * np.sum(direction * q, axis=1)
    t = inv * np.sum(e2 * q, axis=1)
    hit = nonparallel & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1.0 + 1e-9)
    extra = (np.abs(t) > 1e-7) & (np.abs(t - 1.0) > 1e-7)
    return not np.any(hit & extra)


def synthesize_grasps(
    geometry: GeometryData,
    com_m: Sequence[float],
    mu_s: float,
    gripper_surface: SurfaceType = "silicone",
    min_width_m: float = MIN_GRIPPER_WIDTH_M,
    max_width_m: float = MAX_GRIPPER_WIDTH_M,
    top_k: int = 5,
) -> GraspSynthesisResult:
    """Synthesize and rank top-K 2-finger parallel-jaw Force-Closure grasps."""
    vertices = np.array(geometry.vertices, dtype=float)
    faces = np.array(geometry.faces, dtype=int)
    com = np.array(com_m, dtype=float)
    if not math.isfinite(mu_s) or mu_s < 0:
        raise ValueError("Gripper friction must be finite and non-negative.")
    if not 0 < min_width_m <= max_width_m or not math.isfinite(max_width_m) or top_k < 1:
        raise ValueError("Invalid gripper opening or candidate count.")
    if com.shape != (3,) or not np.isfinite(com).all():
        raise ValueError("Expected finite 3D CoM coordinates.")
    tm = _ensure_outward_trimesh(vertices, faces, process=False)
    faces = np.asarray(tm.faces)
    max_dim = float(tm.extents.max())

    alpha_max = math.atan(mu_s)
    alpha_max_deg = math.degrees(alpha_max)
    cos_alpha_max = math.cos(alpha_max)

    pts, norms = _sample_surface_points(vertices, faces)
    # Bound the quadratic pair array for voxel and photogrammetry meshes.
    if len(pts) > MAX_CONTACT_SAMPLES:
        indices = np.linspace(0, len(pts) - 1, num=MAX_CONTACT_SAMPLES, dtype=int)
        pts, norms = pts[indices], norms[indices]
    n_pts = pts.shape[0]
    if n_pts < 2:
        return GraspSynthesisResult(
            gripper_surface=gripper_surface,
            mu_s=mu_s,
            friction_cone_half_angle_deg=round(alpha_max_deg, 3),
            candidates=[],
            best_grasp=None,
        )

    # Vectorized upper-triangle pair evaluation
    idx_i, idx_j = np.triu_indices(n_pts, k=1)
    p1 = pts[idx_i]
    p2 = pts[idx_j]
    n1 = norms[idx_i]
    n2 = norms[idx_j]

    diff = p2 - p1
    widths = np.linalg.norm(diff, axis=1)

    valid_w = (widths >= min_width_m) & (widths <= max_width_m)
    if not np.any(valid_w):
        return GraspSynthesisResult(
            gripper_surface=gripper_surface,
            mu_s=mu_s,
            friction_cone_half_angle_deg=round(alpha_max_deg, 3),
            candidates=[],
            best_grasp=None,
        )

    p1 = p1[valid_w]
    p2 = p2[valid_w]
    n1 = n1[valid_w]
    n2 = n2[valid_w]
    diff = diff[valid_w]
    widths = widths[valid_w]

    u = diff / widths[:, None]  # unit vector from p1 -> p2

    # Strictly inside both Coulomb cones for positive friction margin:
    # angle(u, -n1) < alpha_max  <=>  dot(u, -n1) > cos(alpha_max)
    # angle(-u, -n2) < alpha_max <=>  dot(u,  n2) > cos(alpha_max)
    cos_a1 = np.sum(u * (-n1), axis=1)
    cos_a2 = np.sum(u * n2, axis=1)

    fc_mask = (cos_a1 > cos_alpha_max + 1e-9) & (cos_a2 > cos_alpha_max + 1e-9)
    if not np.any(fc_mask):
        return GraspSynthesisResult(
            gripper_surface=gripper_surface,
            mu_s=mu_s,
            friction_cone_half_angle_deg=round(alpha_max_deg, 3),
            candidates=[],
            best_grasp=None,
        )

    p1 = p1[fc_mask]
    p2 = p2[fc_mask]
    n1 = n1[fc_mask]
    n2 = n2[fc_mask]
    u = u[fc_mask]
    widths = widths[fc_mask]
    cos_a1 = np.clip(cos_a1[fc_mask], -1.0, 1.0)
    cos_a2 = np.clip(cos_a2[fc_mask], -1.0, 1.0)

    # Perpendicular moment arm d_perp from CoM to the grasp axis
    v = com[None, :] - p1
    proj_t = np.sum(v * u, axis=1)
    perp_vec = v - proj_t[:, None] * u
    d_perp = np.linalg.norm(perp_vec, axis=1)

    # Keep grasps where the CoM projects between the two finger pads.
    between_mask = (proj_t >= 0.05 * widths) & (proj_t <= 0.95 * widths)

    alpha1 = np.arccos(cos_a1)
    alpha2 = np.arccos(cos_a2)
    worst_alpha = np.maximum(alpha1, alpha2)

    friction_margin = np.clip(1.0 - worst_alpha / max(alpha_max, 1e-6), 0.0, 1.0)
    com_score = np.exp(-d_perp / (0.30 * max_dim))
    quality = 0.45 * friction_margin + 0.55 * com_score

    order = np.argsort(-quality)
    order = order[between_mask[order]]

    # Select top_k spatially diverse candidates
    selected: List[GraspCandidate] = []
    selected_mids: List[np.ndarray] = []
    selected_axes: List[np.ndarray] = []
    min_mid_sep = 0.008  # 8 mm spatial separation for diversity

    triangles = vertices[faces].transpose(1, 0, 2)
    for idx in order:
        mid = 0.5 * (p1[idx] + p2[idx])
        axis = u[idx]
        too_close = False
        for prev_mid, prev_axis in zip(selected_mids, selected_axes):
            mid_dist = float(np.linalg.norm(mid - prev_mid))
            axis_align = abs(float(np.dot(axis, prev_axis)))
            if mid_dist < min_mid_sep and axis_align > 0.92:
                too_close = True
                break
        if too_close:
            continue
        if not _unobstructed_chord(p1[idx], p2[idx], triangles):
            continue

        selected_mids.append(mid)
        selected_axes.append(axis)
        selected.append(
            GraspCandidate(
                rank=len(selected) + 1,
                p1_m=[round(float(c), 6) for c in p1[idx]],
                p2_m=[round(float(c), 6) for c in p2[idx]],
                n1=[round(float(c), 6) for c in n1[idx]],
                n2=[round(float(c), 6) for c in n2[idx]],
                width_m=round(float(widths[idx]), 6),
                com_moment_arm_m=round(float(d_perp[idx]), 6),
                force_closure=True,
                quality_score=round(float(quality[idx]), 4),
            )
        )
        if len(selected) >= top_k:
            break

    return GraspSynthesisResult(
        gripper_surface=gripper_surface,
        mu_s=mu_s,
        friction_cone_half_angle_deg=round(alpha_max_deg, 3),
        candidates=selected,
        best_grasp=selected[0] if selected else None,
    )
