"""3D watertight mesh reconstruction adapters and CoACD convex decomposition.

Implements:
- MeshReconstructionAdapter ABC:
  - SyntheticWatertightAdapter (default V1.6 mock/trimesh-validated watertight adapter)
  - VisualHullAdapter (lightweight silhouette/voxel-grid visual hull fallback in pure numpy/trimesh)
  - AppleObjectCaptureAdapter (prepared macOS xcrun / RealityKit PhotogrammetrySession CLI wrapper)
- run_coacd_decomposition(): real CoACD convex decomposition with trimesh volume calculation
  and geometry-hash caching.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import OrderedDict
import hashlib
import math
from pathlib import Path
import shutil
import subprocess
import threading
from typing import Callable, List, Literal, Optional, Tuple

import coacd
import numpy as np
import trimesh

from backend.models import CoacdCollisionData, CoacdHull, GeometryData

# Silence verbose CoACD C++ logging if supported
if hasattr(coacd, "set_log_level"):
    coacd.set_log_level("error")

_COACD_CACHE_LOCK = threading.Lock()
_COACD_CACHE: "OrderedDict[str, CoacdCollisionData]" = OrderedDict()
_COACD_CACHE_MAX_SIZE = 64
_ALLOWED_APPLE_DETAILS = frozenset({"preview", "reduced", "medium", "full", "raw"})


def _ensure_outward_trimesh(
    vertices: np.ndarray,
    faces: np.ndarray,
    process: bool = True,
) -> trimesh.Trimesh:
    """Create a Trimesh and ensure outward-facing normals (positive signed volume)."""
    if (
        vertices.ndim != 2 or vertices.shape[1] != 3 or len(vertices) < 4
        or not np.isfinite(vertices).all()
        or faces.ndim != 2 or faces.shape[1] != 3 or len(faces) < 4
        or np.any(faces < 0) or np.any(faces >= len(vertices))
    ):
        raise ValueError("Invalid 3D mesh vertices or triangle indices.")
    tm = trimesh.Trimesh(vertices=vertices, faces=faces, process=process)
    if tm.volume < 0.0:
        trimesh.repair.fix_normals(tm)
        if tm.volume < 0.0:
            tm.invert()
    if not tm.is_volume or not np.isfinite(tm.volume) or np.any(tm.area_faces <= 0.0):
        raise ValueError("Expected a consistently oriented, watertight mesh with positive volume.")
    return tm


def _geometry_from_mesh(tm: trimesh.Trimesh, kind: Literal["mesh", "box"] = "mesh") -> GeometryData:
    """Rest the mesh on z=0 and validate the actual API-precision geometry."""
    verts = np.array(tm.vertices, dtype=float)
    verts[:, 2] -= verts[:, 2].min()
    rounded = _ensure_outward_trimesh(verts.round(6), np.asarray(tm.faces), process=False)
    return GeometryData(
        kind=kind,
        dimensions_m=rounded.extents.round(6).tolist(),
        vertices=rounded.vertices.tolist(),
        faces=rounded.faces.tolist(),
    )


class MeshReconstructionAdapter(ABC):
    """Abstract base class for watertight 3D mesh reconstruction backends."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Unique adapter identifier."""

    @abstractmethod
    def reconstruct(self, **kwargs) -> GeometryData:
        """Reconstruct and return a watertight GeometryData in Z-up SI meters."""


class SyntheticWatertightAdapter(MeshReconstructionAdapter):
    """Validates and normalizes a watertight synthetic or pre-scanned GeometryData mesh."""

    @property
    def name(self) -> str:
        return "synthetic_watertight"

    def reconstruct(self, geometry: GeometryData, **kwargs) -> GeometryData:
        verts = np.asarray(geometry.vertices, dtype=float)
        faces = np.asarray(geometry.faces, dtype=int)
        tm = _ensure_outward_trimesh(verts, faces, process=False)

        return _geometry_from_mesh(tm, kind=geometry.kind)


class VisualHullAdapter(MeshReconstructionAdapter):
    """Lightweight voxel-carving Visual Hull fallback in pure NumPy + Trimesh.

    Projects a 3D voxel grid onto synthetic orthographic turntable silhouettes
    around the Z-axis and extracts a watertight mesh resting on z = 0.
    """

    def __init__(self, resolution: int = 16) -> None:
        self.resolution = max(6, int(resolution))

    @property
    def name(self) -> str:
        return "visual_hull"

    def reconstruct(
        self,
        bounds_m: Tuple[float, float, float] = (0.060, 0.060, 0.060),
        silhouette_fn: Optional[Callable[[np.ndarray, np.ndarray, float], np.ndarray]] = None,
        num_views: int = 8,
        **kwargs,
    ) -> GeometryData:
        """Carve a voxel grid from `num_views` turntable angles.

        Args:
            bounds_m: (lx, ly, lz) bounding box in meters (centered in X/Y, z in [0, lz]).
            silhouette_fn: Optional predicate `(u, v, phi_rad) -> bool_mask` where `u` is
                horizontal image coordinate and `v` is vertical height coordinate `z`.
                Defaults to an elliptical/box silhouette filling `bounds_m`.
            num_views: Number of equally spaced turntable azimuth views in [0, pi).
        """
        bounds = np.asarray(bounds_m, dtype=float)
        if bounds.shape != (3,) or not np.isfinite(bounds).all() or np.any(bounds <= 0):
            raise ValueError("Visual hull dimensions must be finite and positive.")
        if num_views < 1:
            raise ValueError("At least one silhouette view is required.")
        lx, ly, lz = bounds
        counts = np.maximum(4, np.rint(bounds * self.resolution / bounds.max()).astype(int))
        # Use the same cell centers for the silhouette projections and physical
        # mesh. Rounding the grid shape must not change its metric extents.
        spacing = bounds / counts
        origin = np.array([-lx / 2.0, -ly / 2.0, 0.0])
        axes = [origin[i] + (np.arange(counts[i]) + 0.5) * spacing[i] for i in range(3)]
        gx, gy, gz = np.meshgrid(*axes, indexing="ij")
        occupancy = np.ones(tuple(counts), dtype=bool)

        half_r = 0.5 * max(lx, ly)
        for view_idx in range(num_views):
            phi = math.pi * view_idx / num_views
            u = gx * math.cos(phi) + gy * math.sin(phi)
            v = gz
            if silhouette_fn is not None:
                in_sil = np.asarray(silhouette_fn(u, v, phi))
                if in_sil.shape != occupancy.shape or in_sil.dtype != bool:
                    raise ValueError("The silhouette must return a boolean mask matching the grid.")
            else:
                in_sil = (np.abs(u) <= half_r) & (v >= 0.0) & (v <= lz)
            occupancy &= in_sil

        if not np.any(occupancy):
            raise ValueError("No occupied voxels remain after silhouette carving.")

        # Emit only exposed quads. Joining complete voxel boxes leaves internal
        # faces and non-manifold edges. Index corners before converting to SI.
        padded = np.pad(occupancy, 1)
        quads = []
        unit = np.eye(3, dtype=int)
        for axis in range(3):
            u_axis, v_axis = unit[(axis + 1) % 3], unit[(axis + 2) % 3]
            offsets = np.array([np.zeros(3, dtype=int), u_axis, u_axis + v_axis, v_axis])
            for side in (-1, 1):
                neighbor = np.roll(padded, -side, axis=axis)[1:-1, 1:-1, 1:-1]
                cells = np.argwhere(occupancy & ~neighbor)
                corners = offsets + unit[axis] if side > 0 else offsets[::-1]
                quads.append(cells[:, None, :] + corners)
        points, indices = np.unique(
            np.concatenate(quads).reshape(-1, 3), axis=0, return_inverse=True
        )
        triangles = indices.reshape(-1, 4)[:, [0, 1, 2, 0, 2, 3]].reshape(-1, 3)
        tm = _ensure_outward_trimesh(points * spacing + origin, triangles, process=False)
        return _geometry_from_mesh(tm)


class AppleObjectCaptureAdapter(MeshReconstructionAdapter):
    """Prepared macOS RealityKit PhotogrammetrySession / xcrun CLI wrapper.

    In Spiral 2 (V1.6), no compiled Swift CLI binary is bundled; calling `reconstruct()`
    without a valid CLI binary and photo directory raises an informative error.
    """

    def __init__(self, cli_path: Optional[str] = None) -> None:
        self.cli_path = cli_path or shutil.which("HelloPhotogrammetry")

    @property
    def name(self) -> str:
        return "apple_object_capture"

    def reconstruct(
        self,
        photo_dir: Optional[str] = None,
        output_usdz: Optional[str] = None,
        detail: str = "medium",
        **kwargs,
    ) -> GeometryData:
        if not photo_dir or not Path(photo_dir).is_dir():
            raise RuntimeError(
                "AppleObjectCaptureAdapter requires an existing `photo_dir` containing "
                "cross-polarized photogrammetry images."
            )
        if not self.cli_path or not Path(self.cli_path).exists():
            raise NotImplementedError(
                "Apple Object Capture CLI binary (RealityKit PhotogrammetrySession) is not "
                "installed. Provide `cli_path` pointing to a compiled macOS Swift CLI binary "
                "or use SyntheticWatertightAdapter / VisualHullAdapter."
            )

        if detail not in _ALLOWED_APPLE_DETAILS:
            raise ValueError(
                f"Invalid Apple Object Capture detail level {detail!r}; "
                f"expected one of {sorted(_ALLOWED_APPLE_DETAILS)}."
            )
        out_path = Path(output_usdz) if output_usdz else Path(photo_dir) / "reconstructed.obj"
        if out_path.exists():
            raise ValueError("Object Capture output already exists. Choose a new output path.")
        cmd = [self.cli_path, str(photo_dir), str(out_path), "--detail", detail]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=300)
        if proc.returncode != 0 or not out_path.exists():
            raise RuntimeError(
                f"Apple Object Capture CLI failed (code={proc.returncode}): {proc.stderr.strip()}"
            )

        loaded = trimesh.load(str(out_path), force="mesh")
        tm = _ensure_outward_trimesh(
            np.asarray(loaded.vertices, dtype=float),
            np.asarray(loaded.faces, dtype=int),
        )
        return _geometry_from_mesh(tm)


def _geometry_cache_key(
    geometry: GeometryData,
    adapter_used: str,
    threshold: float,
    max_convex_hull: int,
) -> str:
    h = hashlib.sha256()
    h.update(adapter_used.encode("utf-8"))
    h.update(f"|{threshold!r}|{max_convex_hull}|".encode("utf-8"))
    verts = np.asarray(geometry.vertices, dtype=np.float64)
    faces = np.asarray(geometry.faces, dtype=np.int64)
    h.update(f"|v={verts.shape}|f={faces.shape}|".encode("utf-8"))
    h.update(verts.tobytes())
    h.update(faces.tobytes())
    return h.hexdigest()


def clear_coacd_cache() -> None:
    """Clear the in-memory CoACD decomposition cache."""
    with _COACD_CACHE_LOCK:
        _COACD_CACHE.clear()


def run_coacd_decomposition(
    geometry: GeometryData,
    adapter_used: str = "synthetic_watertight",
    threshold: float = 0.05,
    max_convex_hull: int = 12,
) -> CoacdCollisionData:
    """Decompose a watertight mesh into convex hulls using real CoACD + Trimesh.

    Results are cached in memory by geometry hash so repeated scans of the same
    profile complete in < 5 ms.
    """
    if not math.isfinite(threshold) or threshold <= 0 or max_convex_hull < 1:
        raise ValueError("Invalid CoACD threshold or hull count.")
    cache_key = _geometry_cache_key(geometry, adapter_used, threshold, max_convex_hull)
    with _COACD_CACHE_LOCK:
        cached = _COACD_CACHE.get(cache_key)
        if cached is not None:
            _COACD_CACHE.move_to_end(cache_key)
            return cached.model_copy(deep=True)

    verts = np.asarray(geometry.vertices, dtype=np.float64)
    faces = np.asarray(geometry.faces, dtype=np.int64)

    input_tm = _ensure_outward_trimesh(verts, faces, process=False)
    input_vol = abs(float(input_tm.volume))
    ch_vol = abs(float(input_tm.convex_hull.volume))
    concave_input = bool(ch_vol > 1e-12 and input_vol < ch_vol * 0.995)

    coacd_mesh = coacd.Mesh(np.asarray(input_tm.vertices, dtype=np.float64), np.asarray(input_tm.faces, dtype=np.int32))
    raw_parts = coacd.run_coacd(
        coacd_mesh,
        threshold=float(threshold),
        max_convex_hull=int(max_convex_hull),
        mcts_iterations=80,
        seed=42,
    )

    hulls: List[CoacdHull] = []
    total_vol_cm3 = 0.0
    for hv, hf in raw_parts:
        hv_arr = np.asarray(hv, dtype=np.float64)
        hf_arr = np.asarray(hf, dtype=np.int64)
        # Revalidate after rounding at API precision. A missing or malformed
        # part must not silently turn a failed decomposition into a success.
        hull_tm = _ensure_outward_trimesh(np.round(hv_arr, 6), hf_arr, process=True)
        vol_cm3 = float(hull_tm.volume) * 1e6
        if not hull_tm.is_convex or round(vol_cm3, 4) <= 0.0:
            raise ValueError("CoACD returned a non-convex or degenerate hull.")

        total_vol_cm3 += vol_cm3
        hulls.append(
            CoacdHull(
                index=len(hulls),
                vertices=hull_tm.vertices.tolist(),
                faces=hull_tm.faces.tolist(),
                volume_cm3=round(vol_cm3, 4),
            )
        )

    if not hulls:
        raise RuntimeError("CoACD returned no collision hulls.")

    result = CoacdCollisionData(
        adapter_used=adapter_used,
        hull_count=len(hulls),
        total_volume_cm3=round(total_vol_cm3, 4),
        concave_input=concave_input,
        hulls=hulls,
    )

    with _COACD_CACHE_LOCK:
        if len(_COACD_CACHE) >= _COACD_CACHE_MAX_SIZE:
            _COACD_CACHE.popitem(last=False)
        _COACD_CACHE[cache_key] = result.model_copy(deep=True)
    return result
