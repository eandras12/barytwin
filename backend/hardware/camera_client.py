"""120 fps Incline Camera Clients for BaryTwin (V1.6).

Provides:
- `CameraClient` ABC
- `SyntheticSlideCameraClient`: renders deterministic 320x200 grayscale 120 fps
  incline-plane video sequences of a textured rigid block translating at exact
  `s(t) = 0.5 * a * t^2 * px_per_m` (and optionally tipping/rotating) for real
  OpenCV Lucas-Kanade Optical Flow verification.
- `OpenCvStreamCameraClient`: prepared adapter for live USB/IP smartphone camera
  streams (`cv2.VideoCapture`), raising a clear `RuntimeError` if unavailable.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import math
from typing import List, Tuple, Union

import cv2
import numpy as np

GRAVITY_M_S2 = 9.80665


@dataclass(frozen=True)
class CameraFrameBatch:
    frames: List[np.ndarray]
    fps: int
    px_per_m: float
    roi: Tuple[int, int, int, int]  # (x, y, w, h) in frame 0
    source: str


class CameraClient(ABC):
    """Abstract camera adapter for 120 fps incline slide capture."""

    @abstractmethod
    def capture_slide_sequence(
        self,
        *,
        test_angle_deg: float,
        mu_k: float,
        slipped: bool,
        frame_count: int = 48,
        fps: int = 120,
        tip_over_deg: float = 0.0,
    ) -> CameraFrameBatch:
        """Capture or render a sequence of grayscale frames for optical flow."""

    def close(self) -> None:
        """Release any underlying camera resources."""


class SyntheticSlideCameraClient(CameraClient):
    """Deterministic OpenCV synthetic 120 fps incline-slide camera renderer.

    Renders a 320x200 grayscale uint8 frame sequence of a rigid textured block
    on a lightly textured incline plane, warped with subpixel accuracy via
    `cv2.warpAffine` so `cv2.goodFeaturesToTrack` + `cv2.calcOpticalFlowPyrLK`
    track 20+ strong corners cleanly.
    """

    def __init__(
        self,
        width: int = 320,
        height: int = 200,
        seed: int = 42,
        noise_std: float = 1.2,
    ) -> None:
        self.width = width
        self.height = height
        self.seed = seed
        self.noise_std = noise_std

    def _build_textured_block(
        self,
        rng: np.random.Generator,
        block_w: int,
        block_h: int,
    ) -> np.ndarray:
        """Create a high-contrast checkerboard + fiducial speckle block texture."""
        block = np.full((block_h, block_w), 185, dtype=np.uint8)
        cell = 8
        for r in range(0, block_h, cell):
            for c in range(0, block_w, cell):
                if ((r // cell) + (c // cell)) % 2 == 0:
                    block[r : r + cell, c : c + cell] = 55

        # Add crisp nested fiducial squares and deterministic high-contrast dots
        cv2.rectangle(block, (2, 2), (block_w - 3, block_h - 3), 240, 2)
        cv2.rectangle(block, (10, 10), (block_w - 11, block_h - 11), 25, 2)
        for _ in range(18):
            cx = int(rng.integers(12, max(13, block_w - 12)))
            cy = int(rng.integers(12, max(13, block_h - 12)))
            val = int(rng.choice([20, 245]))
            cv2.rectangle(block, (cx - 2, cy - 2), (cx + 2, cy + 2), val, -1)

        return block

    def _build_background(self, rng: np.random.Generator) -> np.ndarray:
        """Create a low-contrast static incline plane background with scale ticks."""
        bg = np.full((self.height, self.width), 32, dtype=np.uint8)
        # Subtle horizontal incline deck line below the block
        deck_y = int(self.height * 0.78)
        cv2.line(bg, (0, deck_y), (self.width - 1, deck_y), 75, 2)
        for x in range(10, self.width, 20):
            cv2.line(bg, (x, deck_y), (x, deck_y + 8), 85, 1)
        grain = rng.normal(0.0, 2.0, size=(self.height, self.width))
        return np.clip(bg.astype(np.float32) + grain, 0, 255).astype(np.uint8)

    def capture_slide_sequence(
        self,
        *,
        test_angle_deg: float,
        mu_k: float,
        slipped: bool,
        frame_count: int = 48,
        fps: int = 120,
        tip_over_deg: float = 0.0,
    ) -> CameraFrameBatch:
        if frame_count < 2:
            raise ValueError("frame_count must be >= 2.")
        if fps <= 0:
            raise ValueError("fps must be > 0.")
        if not 0 <= test_angle_deg < 90 or not math.isfinite(mu_k) or mu_k < 0:
            raise ValueError("Invalid incline angle or friction.")
        if not math.isfinite(tip_over_deg) or self.width <= 112 or self.height < 88:
            raise ValueError("Invalid tip angle or frame size.")

        rng = np.random.default_rng(self.seed)
        block_w, block_h = 72, 68
        x0 = 24
        y0 = int(self.height * 0.78) - block_h

        block_tex = self._build_textured_block(rng, block_w, block_h)
        bg = self._build_background(rng)

        # Place block into a full-frame template and binary mask for exact subpixel warping
        template = np.zeros((self.height, self.width), dtype=np.uint8)
        mask_template = np.zeros((self.height, self.width), dtype=np.uint8)
        template[y0 : y0 + block_h, x0 : x0 + block_w] = block_tex
        mask_template[y0 : y0 + block_h, x0 : x0 + block_w] = 255

        theta = math.radians(test_angle_deg)
        accel_m_s2 = 0.0
        if slipped:
            accel_m_s2 = GRAVITY_M_S2 * (math.sin(theta) - mu_k * math.cos(theta))
            if accel_m_s2 <= 0.0:
                raise ValueError("Slip from rest requires positive downslope acceleration.")

        duration_s = (frame_count - 1) / float(fps)
        max_disp_m = 0.5 * accel_m_s2 * (duration_s**2)

        # Keep block comfortably inside 320x200 viewport: default 1000 px/m (1 px = 1 mm)
        available_px = float(self.width - (x0 + block_w) - 16)
        px_per_m = 1000.0
        if max_disp_m * px_per_m > available_px and max_disp_m > 1e-6:
            px_per_m = round(available_px / max_disp_m, 3)

        # Pivot near bottom-right leading edge for realistic tip-over rotation
        pivot_x = float(x0 + block_w - 4)
        pivot_y = float(y0 + block_h - 2)

        frames: List[np.ndarray] = []
        for idx in range(frame_count):
            t_s = idx / float(fps)
            frac = idx / float(frame_count - 1)

            dx_px = 0.5 * accel_m_s2 * (t_s**2) * px_per_m
            dy_px = 0.0
            rot_deg = float(tip_over_deg) * (frac**2)

            # Build 2x3 affine matrix: rotate around pivot by +rot_deg (CW in image coords), then translate
            rad = math.radians(rot_deg)
            c, s = math.cos(rad), math.sin(rad)
            tx = dx_px + (1.0 - c) * pivot_x + s * pivot_y
            ty = dy_px - s * pivot_x + (1.0 - c) * pivot_y
            M = np.array([[c, -s, tx], [s, c, ty]], dtype=np.float32)

            warped_block = cv2.warpAffine(
                template,
                M,
                (self.width, self.height),
                flags=cv2.INTER_LINEAR,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
            warped_mask = cv2.warpAffine(
                mask_template,
                M,
                (self.width, self.height),
                flags=cv2.INTER_NEAREST,
                borderMode=cv2.BORDER_CONSTANT,
                borderValue=0,
            )

            frame = bg.copy()
            fg = warped_mask > 127
            frame[fg] = warped_block[fg]

            if self.noise_std > 0.0 and idx > 0:
                noise = rng.normal(0.0, self.noise_std, size=frame.shape)
                frame = np.clip(frame.astype(np.float32) + noise, 0, 255).astype(np.uint8)

            frames.append(frame)

        roi = (x0 + 2, y0 + 2, block_w - 4, block_h - 4)
        return CameraFrameBatch(
            frames=frames,
            fps=fps,
            px_per_m=px_per_m,
            roi=roi,
            source=f"synthetic_{fps}fps",
        )


class OpenCvStreamCameraClient(CameraClient):
    """Prepared adapter for live USB or IP smartphone camera streams via OpenCV."""

    def __init__(
        self,
        source: Union[int, str],
        px_per_m: float = 1000.0,
    ) -> None:
        if isinstance(source, str) and not source.strip():
            raise ValueError("Camera stream URL/path must be a non-empty string.")
        if isinstance(source, int) and source < 0:
            raise ValueError("Camera device index must be >= 0.")
        if not math.isfinite(px_per_m) or px_per_m <= 0.0:
            raise ValueError("Camera scale must be finite and positive.")
        self.source = source
        self.px_per_m = px_per_m
        self._cap: cv2.VideoCapture | None = None

    def capture_slide_sequence(
        self,
        *,
        test_angle_deg: float,
        mu_k: float,
        slipped: bool,
        frame_count: int = 48,
        fps: int = 120,
        tip_over_deg: float = 0.0,
    ) -> CameraFrameBatch:
        del test_angle_deg, mu_k, slipped, tip_over_deg
        if frame_count < 2 or fps <= 0:
            raise ValueError("Expected at least two frames and positive fps.")
        cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            cap.release()
            raise RuntimeError(
                "Unable to open OpenCV camera stream. "
                "Verify camera permissions, USB connection, or RTSP/HTTP URL."
            )
        self._cap = cap
        frames: List[np.ndarray] = []
        try:
            # Do not silently interpret a 30 Hz recording as a 120 Hz sequence:
            # acceleration scales with the square of the assumed frame rate.
            reported_fps = cap.get(cv2.CAP_PROP_FPS)
            if not math.isclose(reported_fps, fps, rel_tol=0.005):
                raise RuntimeError("Camera frame rate is unavailable or differs from the requested fps.")
            for _ in range(frame_count):
                ok, frame = cap.read()
                if not ok or frame is None:
                    break
                gray = (
                    cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
                    if frame.ndim == 3
                    else frame.astype(np.uint8)
                )
                frames.append(gray)
        finally:
            self.close()

        if len(frames) != frame_count:
            raise RuntimeError("Camera stream returned an incomplete frame sequence.")
        h, w = frames[0].shape[:2]
        roi = (w // 8, h // 4, w // 3, h // 2)
        return CameraFrameBatch(
            frames=frames,
            fps=fps,
            px_per_m=self.px_per_m,
            roi=roi,
            source="opencv_stream",
        )

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None
