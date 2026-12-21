"""2-finger parallel-jaw Force-Closure grasp synthesis.

Samples opposing surface point pairs (p1, p2) with outward normals (n1, n2)
from the object's watertight triangular mesh, verifies 3D Coulomb friction cone
Force-Closure using silicone gripper mu_s, and ranks candidates by friction
margin + minimal perpendicular moment arm to the measured 3D Center of Mass.
"""

from __future__ import annotations

import math
from typing import List, Sequence, Tuple

import numpy as np

from backend.models import GeometryData, GraspCandidate, GraspSynthesisResult, SurfaceType

MIN_GRIPPER_WIDTH_M = 0.010
MAX_GRIPPER_WIDTH_M = 0.140
MIN_CLEARANCE_Z_M = 0.002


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


def _points_inside_mesh_winding(
    points: np.ndarray,
    vertices: np.ndarray,
    faces: np.ndarray,
) -> np.ndarray:
    """Vectorized 3D solid-angle winding number test (Van Oosterom & Strackee 1983).

    Returns boolean mask where True indicates point lies strictly inside a watertight
    outward-oriented triangular mesh (zero external dependencies).
    """
    v0 = vertices[faces[:, 0]]  # (F, 3)
    v1 = vertices[faces[:, 1]]
    v2 = vertices[faces[:, 2]]
    out = np.zeros(len(points), dtype=bool)
    chunk_size = 512
    for start in range(0, len(points), chunk_size):
        q = points[start : start + chunk_size]  # (B, 3)
        a = v0[None, :, :] - q[:, None, :]  # (B, F, 3)
        b = v1[None, :, :] - q[:, None, :]
        c = v2[None, :, :] - q[:, None, :]
        la = np.linalg.norm(a, axis=2)
        lb = np.linalg.norm(b, axis=2)
        lc = np.linalg.norm(c, axis=2)
        num = np.sum(a * np.cross(b, c), axis=2)
        den = (
            la * lb * lc
            + np.sum(a * b, axis=2) * lc
            + np.sum(b * c, axis=2) * la
            + np.sum(c * a, axis=2) * lb
        )
        omega = 2.0 * np.arctan2(num, den)
        winding = np.sum(omega, axis=1) / (4.0 * np.pi)
        out[start : start + chunk_size] = np.abs(winding) > 0.5
    return out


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
    max_dim = max(float(max(geometry.dimensions_m)), 0.02)

    alpha_max = math.atan(mu_s)
    alpha_max_deg = math.degrees(alpha_max)
    cos_alpha_max = math.cos(alpha_max)

    pts, norms = _sample_surface_points(vertices, faces)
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

    # 3D Coulomb friction cone Force-Closure:
    # angle(u, -n1) <= alpha_max  <=>  dot(u, -n1) >= cos(alpha_max)
    # angle(-u, -n2) <= alpha_max <=>  dot(u,  n2) >= cos(alpha_max)
    cos_a1 = np.sum(u * (-n1), axis=1)
    cos_a2 = np.sum(u * n2, axis=1)

    fc_mask = (cos_a1 >= cos_alpha_max) & (cos_a2 >= cos_alpha_max)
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

    # Verify interior containment along p1 -> p2 so concave meshes (e.g. L-bracket)
    # do not produce grasps whose connecting chord passes through empty air.
    if len(p1) > 0:
        fracs = np.array([0.15, 0.35, 0.50, 0.65, 0.85], dtype=float)
        chord_pts = p1[:, None, :] + fracs[None, :, None] * (p2 - p1)[:, None, :]
        inside = _points_inside_mesh_winding(
            chord_pts.reshape(-1, 3), vertices, faces
        ).reshape(len(p1), len(fracs))
        solid_mask = np.all(inside, axis=1)
        if not np.any(solid_mask):
            return GraspSynthesisResult(
                gripper_surface=gripper_surface,
                mu_s=mu_s,
                friction_cone_half_angle_deg=round(alpha_max_deg, 3),
                candidates=[],
                best_grasp=None,
            )
        p1 = p1[solid_mask]
        p2 = p2[solid_mask]
        n1 = n1[solid_mask]
        n2 = n2[solid_mask]
        u = u[solid_mask]
        widths = widths[solid_mask]
        cos_a1 = cos_a1[solid_mask]
        cos_a2 = cos_a2[solid_mask]

    # Perpendicular moment arm d_perp from CoM to the grasp axis
    v = com[None, :] - p1
    proj_t = np.sum(v * u, axis=1)
    perp_vec = v - proj_t[:, None] * u
    d_perp = np.linalg.norm(perp_vec, axis=1)

    # Prefer grasps where the CoM projects between the two finger pads
    between_mask = (proj_t >= 0.05 * widths) & (proj_t <= 0.95 * widths)
    if np.any(between_mask):
        p1 = p1[between_mask]
        p2 = p2[between_mask]
        n1 = n1[between_mask]
        n2 = n2[between_mask]
        u = u[between_mask]
        widths = widths[between_mask]
        cos_a1 = cos_a1[between_mask]
        cos_a2 = cos_a2[between_mask]
        d_perp = d_perp[between_mask]

    alpha1 = np.arccos(cos_a1)
    alpha2 = np.arccos(cos_a2)
    worst_alpha = np.maximum(alpha1, alpha2)

    friction_margin = np.clip(1.0 - worst_alpha / max(alpha_max, 1e-6), 0.0, 1.0)
    com_score = np.exp(-d_perp / (0.30 * max_dim))
    quality = 0.45 * friction_margin + 0.55 * com_score

    order = np.argsort(-quality)

    # Select top_k spatially diverse candidates
    selected: List[GraspCandidate] = []
    selected_mids: List[np.ndarray] = []
    selected_axes: List[np.ndarray] = []
    min_mid_sep = 0.008  # 8 mm spatial separation for diversity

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
