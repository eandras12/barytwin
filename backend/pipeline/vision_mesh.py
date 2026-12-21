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
from typing import Callable, List, Optional, Sequence, Tuple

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
    tm = trimesh.Trimesh(vertices=vertices, faces=faces, process=process)
    if tm.volume < 0.0:
        trimesh.repair.fix_normals(tm)
        if tm.volume < 0.0:
            tm.invert()
    return tm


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

        # Shift z_min to 0.0 if slightly drifted
        z_min = float(tm.vertices[:, 2].min())
        if abs(z_min) > 1e-7:
            tm.apply_translation([0.0, 0.0, -z_min])

        extents = tm.extents
        return GeometryData(
            kind=geometry.kind,
            dimensions_m=[round(float(extents[0]), 6), round(float(extents[1]), 6), round(float(extents[2]), 6)],
            vertices=[[round(float(v[0]), 6), round(float(v[1]), 6), round(float(v[2]), 6)] for v in tm.vertices],
            faces=[[int(f[0]), int(f[1]), int(f[2])] for f in tm.faces],
        )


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
        lx, ly, lz = bounds_m
        res = self.resolution
        pitch = max(lx, ly, lz) / float(res)

        nx = max(4, int(round(lx / pitch)))
        ny = max(4, int(round(ly / pitch)))
        nz = max(4, int(round(lz / pitch)))

        xs = np.linspace(-lx / 2.0 + pitch * 0.5, lx / 2.0 - pitch * 0.5, nx)
        ys = np.linspace(-ly / 2.0 + pitch * 0.5, ly / 2.0 - pitch * 0.5, ny)
        zs = np.linspace(pitch * 0.5, lz - pitch * 0.5, nz)

        gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
        occupancy = np.ones((nx, ny, nz), dtype=bool)

        half_r = 0.5 * max(lx, ly)
        for view_idx in range(max(1, num_views)):
            phi = math.pi * view_idx / max(1, num_views)
            u = gx * math.cos(phi) + gy * math.sin(phi)
            v = gz
            if silhouette_fn is not None:
                in_sil = np.asarray(silhouette_fn(u, v, phi), dtype=bool)
            else:
                in_sil = (np.abs(u) <= half_r) & (v >= 0.0) & (v <= lz)
            occupancy &= in_sil

        if not np.any(occupancy):
            # Fallback to single central voxel if carving removed everything
            occupancy[nx // 2, ny // 2, nz // 2] = True

        # Pad occupancy by 1 empty voxel on all sides so marching cubes is closed/watertight
        padded = np.pad(occupancy, pad_width=1, mode="constant", constant_values=False)
        origin = np.array(
            [
                -lx / 2.0 - pitch,
                -ly / 2.0 - pitch,
                -pitch,
            ],
            dtype=float,
        )
        transform = np.eye(4, dtype=float)
        transform[0, 0] = pitch
        transform[1, 1] = pitch
        transform[2, 2] = pitch
        transform[:3, 3] = origin

        grid = trimesh.voxel.VoxelGrid(encoding=padded, transform=transform)
        try:
            tm = grid.marching_cubes
        except Exception:
            tm = grid.as_boxes()

        tm = _ensure_outward_trimesh(np.asarray(tm.vertices, dtype=float), np.asarray(tm.faces, dtype=int))
        z_min = float(tm.vertices[:, 2].min())
        tm.apply_translation([0.0, 0.0, -z_min])

        extents = tm.extents
        return GeometryData(
            kind="mesh",
            dimensions_m=[round(float(extents[0]), 6), round(float(extents[1]), 6), round(float(extents[2]), 6)],
            vertices=[[round(float(v[0]), 6), round(float(v[1]), 6), round(float(v[2]), 6)] for v in tm.vertices],
            faces=[[int(f[0]), int(f[1]), int(f[2])] for f in tm.faces],
        )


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
        z_min = float(tm.vertices[:, 2].min())
        tm.apply_translation([0.0, 0.0, -z_min])
        extents = tm.extents
        return GeometryData(
            kind="mesh",
            dimensions_m=[round(float(extents[0]), 6), round(float(extents[1]), 6), round(float(extents[2]), 6)],
            vertices=[[round(float(v[0]), 6), round(float(v[1]), 6), round(float(v[2]), 6)] for v in tm.vertices],
            faces=[[int(f[0]), int(f[1]), int(f[2])] for f in tm.faces],
        )


def _geometry_cache_key(
    geometry: GeometryData,
    adapter_used: str,
    threshold: float,
    max_convex_hull: int,
) -> str:
    h = hashlib.sha256()
    h.update(adapter_used.encode("utf-8"))
    h.update(f"|{threshold:.6f}|{max_convex_hull}|".encode("utf-8"))
    verts = np.asarray(geometry.vertices, dtype=np.float64)
    faces = np.asarray(geometry.faces, dtype=np.int32)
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
    cache_key = _geometry_cache_key(geometry, adapter_used, threshold, max_convex_hull)
    with _COACD_CACHE_LOCK:
        cached = _COACD_CACHE.get(cache_key)
        if cached is not None:
            _COACD_CACHE.move_to_end(cache_key)
            return cached.model_copy(deep=True)

    verts = np.asarray(geometry.vertices, dtype=np.float64)
    faces = np.asarray(geometry.faces, dtype=np.int32)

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
    for idx, (hv, hf) in enumerate(raw_parts):
        hv_arr = np.asarray(hv, dtype=np.float64)
        hf_arr = np.asarray(hf, dtype=np.int32)
        if hv_arr.shape[0] < 4 or hf_arr.shape[0] < 4:
            continue

        hull_tm = _ensure_outward_trimesh(hv_arr, hf_arr, process=True)
        vol_cm3 = abs(float(hull_tm.volume)) * 1e6
        if vol_cm3 <= 1e-6:
            # Attempt convex hull cleanup if degenerate
            hull_tm = hull_tm.convex_hull
            vol_cm3 = abs(float(hull_tm.volume)) * 1e6
        if vol_cm3 <= 1e-6:
            continue

        total_vol_cm3 += vol_cm3
        hulls.append(
            CoacdHull(
                index=len(hulls),
                vertices=[
                    [round(float(v[0]), 6), round(float(v[1]), 6), round(float(v[2]), 6)]
                    for v in hull_tm.vertices
                ],
                faces=[[int(f[0]), int(f[1]), int(f[2])] for f in hull_tm.faces],
                volume_cm3=round(vol_cm3, 4),
            )
        )

    if not hulls:
        fallback_tm = input_tm.convex_hull
        fb_vol_cm3 = max(1e-4, abs(float(fallback_tm.volume)) * 1e6)
        total_vol_cm3 = fb_vol_cm3
        hulls.append(
            CoacdHull(
                index=0,
                vertices=[
                    [round(float(v[0]), 6), round(float(v[1]), 6), round(float(v[2]), 6)]
                    for v in fallback_tm.vertices
                ],
                faces=[[int(f[0]), int(f[1]), int(f[2])] for f in fallback_tm.faces],
                volume_cm3=round(fb_vol_cm3, 4),
            )
        )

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
