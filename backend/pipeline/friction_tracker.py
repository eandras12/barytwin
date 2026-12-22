"""Real OpenCV 120 fps Optical Flow slip and tip-over tracker (Spiral 3).

Uses:
- `cv2.goodFeaturesToTrack()` for Shi-Tomasi corner detection inside the object ROI
- `cv2.calcOpticalFlowPyrLK()` for frame-to-frame pyramidal Lucas-Kanade tracking
- `cv2.estimateAffinePartial2D(..., method=cv2.RANSAC)` for rigid translation +
  rotation estimation (separating pure slide from tip-over instability)
- Quadratic least-squares fit `s(t) = 0.5 * a * t^2` -> `mu_k_cv`
"""

from __future__ import annotations

import math
from typing import List, Optional, Sequence, Tuple

import cv2
import numpy as np

from backend.models import OpticalFlowResult

GRAVITY_M_S2 = 9.80665
SLIP_DISPLACEMENT_THRESHOLD_MM = 2.5
TIP_OVER_ROTATION_THRESHOLD_DEG = 6.0


def track_incline_optical_flow(
    frames: Sequence[np.ndarray],
    fps: int,
    px_per_m: float,
    test_angle_deg: float,
    roi: Optional[Tuple[int, int, int, int]] = None,
    frame_angles_deg: Optional[Sequence[float]] = None,
) -> OpticalFlowResult:
    """Measure incline slip acceleration, kinetic friction, and tip-over via OpenCV LK flow.

    Strictly derives all CV outputs from pixel optical flow — never echoes prior friction hints.
    For fixed-angle clips (`frame_angles_deg is None`), `slip_onset_angle_deg` and `mu_s_cv`
    are returned as `None`. For failed tracking, no-slip, or pure tip-over, `mu_k_cv` is `None`.
    """
    if len(frames) < 2:
        raise ValueError("track_incline_optical_flow requires at least 2 frames.")
    if fps <= 0:
        raise ValueError("fps must be > 0.")
    if not math.isfinite(px_per_m) or px_per_m <= 0.0:
        raise ValueError("px_per_m must be finite and > 0.")
    if not math.isfinite(test_angle_deg) or not (0.0 <= test_angle_deg <= 89.0):
        raise ValueError("test_angle_deg must be finite and in [0, 89].")
    if frame_angles_deg is not None:
        if len(frame_angles_deg) != len(frames):
            raise ValueError("frame_angles_deg length must match frames length.")
        if not all(0.0 <= a <= 89.0 for a in frame_angles_deg):
            raise ValueError("All frame angles must be finite and in [0, 89].")

    gray_frames: List[np.ndarray] = []
    expected_shape: Optional[Tuple[int, int]] = None
    for frame in frames:
        if frame.size == 0:
            raise ValueError("Empty frame encountered in track_incline_optical_flow.")
        if frame.dtype != np.uint8 or not (
            frame.ndim == 2 or (frame.ndim == 3 and frame.shape[2] in (3, 4))
        ):
            raise ValueError("Expected uint8 grayscale, BGR or BGRA frames.")
        g = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else np.ascontiguousarray(frame)
        if expected_shape is None:
            expected_shape = g.shape[:2]
        elif g.shape[:2] != expected_shape:
            raise ValueError("All frames in track_incline_optical_flow must have identical dimensions.")
        gray_frames.append(g)

    h, w = gray_frames[0].shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    if roi is not None:
        rx, ry, rw, rh = roi
        x1 = max(0, min(w - 1, int(rx)))
        y1 = max(0, min(h - 1, int(ry)))
        x2 = max(x1 + 1, min(w, int(rx + rw)))
        y2 = max(y1 + 1, min(h, int(ry + rh)))
        mask[y1:y2, x1:x2] = 255
    else:
        mask[4 : max(5, h - 4), 4 : max(5, w - 4)] = 255

    p0 = cv2.goodFeaturesToTrack(
        gray_frames[0],
        maxCorners=64,
        qualityLevel=0.02,
        minDistance=6,
        blockSize=5,
        mask=mask,
    )

    if p0 is None or len(p0) < 4:
        return OpticalFlowResult(
            fps=int(fps),
            frame_count=len(gray_frames),
            tracked_features=0 if p0 is None else int(len(p0)),
            slip_detected=False,
            tip_over_detected=False,
            slip_onset_angle_deg=None,
            mu_s_cv=None,
            mu_k_cv=None,
            peak_displacement_mm=0.0,
            max_rotation_deg=0.0,
            confidence=0.0,
        )

    initial_count = int(len(p0))
    pts_origin = p0.reshape(-1, 2).astype(np.float32)
    pts_prev = p0.astype(np.float32)

    lk_params = dict(
        winSize=(15, 15),
        maxLevel=3,
        criteria=(cv2.TERM_CRITERIA_EPS | cv2.TERM_CRITERIA_COUNT, 30, 0.01),
    )

    times_s: List[float] = [0.0]
    disp_m: List[float] = [0.0]
    rotations_deg: List[float] = [0.0]

    for idx in range(1, len(gray_frames)):
        pts_next, status, _ = cv2.calcOpticalFlowPyrLK(
            gray_frames[idx - 1],
            gray_frames[idx],
            pts_prev,
            None,
            **lk_params,
        )
        if pts_next is None or status is None:
            break

        valid = status.reshape(-1) == 1
        pts_next_2d = pts_next.reshape(-1, 2)
        in_bounds = (
            (pts_next_2d[:, 0] >= 1.0)
            & (pts_next_2d[:, 0] <= w - 2.0)
            & (pts_next_2d[:, 1] >= 1.0)
            & (pts_next_2d[:, 1] <= h - 2.0)
        )
        keep = valid & in_bounds
        if int(np.sum(keep)) < 4:
            break

        pts_origin = pts_origin[keep]
        pts_curr = pts_next_2d[keep]
        pts_prev = pts_curr.reshape(-1, 1, 2).astype(np.float32)

        M, inliers = cv2.estimateAffinePartial2D(
            pts_origin,
            pts_curr,
            method=cv2.RANSAC,
            ransacReprojThreshold=2.5,
            maxIters=1000,
            confidence=0.99,
        )
        if M is None or inliers is None or np.count_nonzero(inliers) < 4 or not np.isfinite(M).all():
            break
        inlier_mask = inliers.ravel().astype(bool)
        pts_origin = pts_origin[inlier_mask]
        pts_prev = pts_prev[inlier_mask]

        # The rectified camera's +X axis points downslope. Vertical jitter
        # and uphill motion are not downslope slip.
        c0 = np.mean(pts_origin, axis=0)
        c_curr = (M[:, :2] @ c0) + M[:, 2]
        delta_px = c_curr - c0
        dist_m = float(delta_px[0]) / px_per_m

        rot_deg = float(math.degrees(math.atan2(float(M[1, 0]), float(M[0, 0]))))

        times_s.append(idx / float(fps))
        disp_m.append(dist_m)
        rotations_deg.append(rot_deg)

    t_arr = np.asarray(times_s, dtype=float)
    s_arr = np.asarray(disp_m, dtype=float)
    rot_arr = np.asarray(rotations_deg, dtype=float)

    peak_displacement_mm = float(np.max(s_arr) * 1000.0) if len(s_arr) else 0.0
    max_rotation_deg = float(np.max(np.abs(rot_arr))) if len(rot_arr) else 0.0

    tip_over_detected = bool(max_rotation_deg > TIP_OVER_ROTATION_THRESHOLD_DEG)

    # Least-squares quadratic fit s(t) = 0.5 * a * t^2
    x = 0.5 * (t_arr**2)
    denom = float(np.dot(x, x))
    accel_est = float(np.dot(x, s_arr) / denom) if denom > 1e-12 else 0.0
    s_pred = accel_est * x

    # Rotation about an unknown pivot can move the centroid arbitrarily far.
    # This model cannot discriminate simultaneous tipping and sliding.
    slip_detected = not tip_over_detected and peak_displacement_mm > SLIP_DISPLACEMENT_THRESHOLD_MM

    theta_rad = math.radians(test_angle_deg)
    cos_t = max(math.cos(theta_rad), 1e-6)

    mu_k_cv: Optional[float] = None
    complete = len(times_s) == len(frames)
    if complete and frame_angles_deg is None and len(s_arr) >= 3 and slip_detected and accel_est > 0.02:
        mu_k_raw = math.tan(theta_rad) - accel_est / (GRAVITY_M_S2 * cos_t)
        if mu_k_raw >= 0.0:
            mu_k_cv = round(mu_k_raw, 4)

    slip_onset_angle_deg: Optional[float] = None
    mu_s_cv: Optional[float] = None
    if complete and frame_angles_deg is not None and np.ptp(frame_angles_deg) > 0.0 and slip_detected:
        onset_indices = np.where(s_arr * 1000.0 > SLIP_DISPLACEMENT_THRESHOLD_MM)[0]
        if len(onset_indices) > 0:
            onset_frame = int(round(t_arr[int(onset_indices[0])] * fps))
            onset_frame = max(0, min(len(frame_angles_deg) - 1, onset_frame))
            slip_onset_angle_deg = round(float(frame_angles_deg[onset_frame]), 2)
            mu_s_cv = round(math.tan(math.radians(slip_onset_angle_deg)), 4)

    # Compute confidence from feature survival, temporal frame coverage, and quadratic fit R^2
    surviving = int(len(pts_origin)) if complete else 0
    survival_ratio = min(1.0, surviving / max(1.0, float(initial_count)))
    frame_coverage = min(1.0, len(times_s) / max(1.0, float(len(gray_frames))))
    if not complete or len(s_arr) < 3:
        confidence = 0.0
    elif slip_detected:
        ss_res = float(np.sum((s_arr - s_pred) ** 2))
        ss_tot = float(np.sum((s_arr - float(np.mean(s_arr))) ** 2))
        r2 = max(0.0, 1.0 - ss_res / max(ss_tot, 1e-12))
        if r2 < 0.95:
            mu_k_cv = None
        confidence = min(0.99, max(0.05, frame_coverage * (0.35 * survival_ratio + 0.65 * r2)))
    else:
        confidence = min(0.96, max(0.05, frame_coverage * (0.45 + 0.50 * survival_ratio)))

    return OpticalFlowResult(
        fps=int(fps),
        frame_count=len(gray_frames),
        tracked_features=surviving,
        slip_detected=slip_detected,
        tip_over_detected=tip_over_detected,
        slip_onset_angle_deg=slip_onset_angle_deg,
        mu_s_cv=mu_s_cv,
        mu_k_cv=mu_k_cv,
        peak_displacement_mm=round(peak_displacement_mm, 2),
        max_rotation_deg=round(max_rotation_deg, 2),
        confidence=round(confidence, 3),
    )
