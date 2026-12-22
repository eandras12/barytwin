"""Gemini Vision AI Digital Twin Inspector with 100% offline deterministic fallback.

Security rules:
- Reads `GEMINI_API_KEY` from environment if `api_key` is not explicitly provided.
- Sends the API key strictly in the `x-goog-api-key` HTTP header (NEVER in URL query params).
- Never logs or returns the API key in responses or error messages.
- Safely falls back to deterministic physics-rule engineering analysis on missing key,
  timeout, network failure, or malformed JSON.
"""

from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Dict, List, Literal, Optional

import httpx
from pydantic import ValidationError

from backend.models import AiAnalysisResult

logger = logging.getLogger("barytwin.inspector")

GEMINI_MODEL = "gemini-2.5-flash"
GEMINI_ENDPOINT = (
    f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"
)
OFFLINE_MODEL = "barytwin-physics-rules-v1"
GEMINI_TIMEOUT_S = 12.0


def _strip_json_fences(raw_text: str) -> str:
    text = raw_text.strip()
    fence_match = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)
    if fence_match:
        return fence_match.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start != -1 and end > start:
        return text[start : end + 1].strip()
    return text


def _parse_strict_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        low = value.strip().lower()
        if low == "true":
            return True
        if low == "false":
            return False
    raise ValueError(f"Expected boolean value, got {value!r}")


def _offline_heuristic_analysis(twin_context: Dict[str, Any]) -> AiAnalysisResult:
    """Deterministic engineering analysis derived from the available twin metrics."""
    profile_id = str(twin_context.get("profile_id", "unknown"))
    name = str(twin_context.get("name", "Scanned Object"))
    surface = str(twin_context.get("surface", "acrylic"))
    mass_kg = float(twin_context.get("mass_kg", 0.0))
    mass_g = mass_kg * 1000.0
    com_m = twin_context.get("com_m") or [0.0, 0.0, 0.0]
    dims_m = twin_context.get("dimensions_m") or [0.06, 0.06, 0.06]
    com_xy_offset_mm = ((float(com_m[0]) ** 2 + float(com_m[1]) ** 2) ** 0.5) * 1000.0
    com_z_mm = float(com_m[2]) * 1000.0
    height_mm = max(1.0, float(dims_m[2]) * 1000.0)
    com_z_ratio = com_z_mm / height_mm

    dipole_pos_m = twin_context.get("dipole_pos_m") or [0.0, 0.0, 0.0]
    dipole_r2 = float(twin_context.get("dipole_r2", 0.0))
    max_anomaly_uT = float(twin_context.get("max_anomaly_uT", 0.0))

    coacd_hulls = int(twin_context.get("coacd_hull_count", 1))
    concave_input = bool(twin_context.get("concave_input", False))

    mu_s = float(twin_context.get("mu_s", 0.3))
    mu_k = float(twin_context.get("mu_k", 0.25))
    mu_k_cal = float(twin_context.get("mu_k_calibrated", mu_k))
    sim2real_rmse_mm = float(twin_context.get("sim2real_rmse_mm", 0.0))

    flow = twin_context.get("optical_flow") or {}
    slip_detected = bool(flow.get("slip_detected", False))
    tip_over_detected = bool(flow.get("tip_over_detected", False))
    raw_mu_k_cv = flow.get("mu_k_cv")
    mu_k_cv_str = f"{float(raw_mu_k_cv):.3f}" if raw_mu_k_cv is not None else "N/A"
    peak_disp_mm = float(flow.get("peak_displacement_mm", 0.0))

    best_grasp = twin_context.get("best_grasp") or {}
    grasp_width_mm = float(best_grasp.get("width_m", 0.0)) * 1000.0
    grasp_arm_mm = float(best_grasp.get("com_moment_arm_m", 0.0)) * 1000.0
    grasp_score = float(best_grasp.get("quality_score", 0.0))

    if profile_id == "trick_cube":
        object_category = "Asymmetric Weighted Calibration Block"
    elif profile_id == "gaming_mouse":
        object_category = "Ergonomic Consumer Peripheral (Internal Electronics)"
    elif profile_id == "l_bracket" or concave_input:
        object_category = "Non-Convex Structural CNC Bracket"
    else:
        object_category = "Rigid Industrial Test Specimen"

    hidden_metal_alert = bool(twin_context.get("dipole_pos_m") is not None and max_anomaly_uT >= 1.5 and dipole_r2 >= 0.85)
    if hidden_metal_alert:
        dx_mm = float(dipole_pos_m[0]) * 1000.0
        dy_mm = float(dipole_pos_m[1]) * 1000.0
        dz_mm = float(dipole_pos_m[2]) * 1000.0
        hidden_metal_detail = (
            f"Candidate magnetic dipole estimated at ({dx_mm:.1f}, {dy_mm:.1f}, {dz_mm:.1f}) mm "
            f"(peak {max_anomaly_uT:.1f} uT, R^2={dipole_r2:.3f})."
        )
    else:
        hidden_metal_detail = (
            f"Inconclusive magnetic signature, no reliable localization (peak {max_anomaly_uT:.2f} uT)."
        )

    friction_risk_level: Literal["low", "medium", "high"]
    if tip_over_detected or mu_s < 0.20:
        friction_risk_level = "high"
    elif mu_s < 0.50:
        friction_risk_level = "medium"
    else:
        friction_risk_level = "low"

    if best_grasp:
        grasp_recommendation = (
            f"Simulated soft-finger candidate at {grasp_width_mm:.1f} mm opening "
            f"(CoM moment arm {grasp_arm_mm:.1f} mm, quality {grasp_score:.2f}); "
            + (
                "compensate for off-center mass bias during lift."
                if com_xy_offset_mm >= 8.0
                else "balanced CoM alignment supports standard vertical lift."
            )
        )
    else:
        grasp_recommendation = (
            "No valid 2-finger force-closure grasp found; switch to high-friction silicone pads "
            "or a 3-finger enveloping gripper."
        )

    fit = (
        f"Simulated slide on {surface}: fitted mu_k={mu_k_cal:.3f} "
        f"(CV mu_k={mu_k_cv_str}, MuJoCo RMSE {sim2real_rmse_mm:.2f} mm)."
        if twin_context.get("slipped", slip_detected)
        else f"No kinetic fit on {surface}. Profile prior mu_k={mu_k:.3f}."
    )
    summary = (
        f"{name} profile ({twin_context.get('source', 'unknown')}, {mass_g:.1f} g), "
        f"lateral CoM offset {com_xy_offset_mm:.1f} mm, height {com_z_mm:.1f} mm. {fit}"
    )

    notes: List[str] = [
        f"3D CoM offset: {com_xy_offset_mm:.1f} mm XY, {com_z_mm:.1f} mm Z ({'top-heavy' if com_z_ratio > 0.55 else 'stable vertical profile'}).",
        f"CoACD decomposition: {coacd_hulls} convex hull(s) ({'concave geometry preserved' if concave_input else 'convex watertight body'}).",
        f"120 fps Optical Flow: {'TIP-OVER detected' if tip_over_detected else ('slip confirmed' if slip_detected else 'no-slip regime')} "
        f"(peak {peak_disp_mm:.1f} mm, mu_k_cv={mu_k_cv_str}).",
        "Geometry, friction, camera frames and infinite-plane slide reference are synthetic.",
    ]
    if hidden_metal_alert:
        notes.append(f"Magnetic X-Ray alert: {hidden_metal_detail}")

    return AiAnalysisResult(
        provider="offline_heuristic",
        model=OFFLINE_MODEL,
        object_category=object_category,
        summary=summary,
        hidden_metal_alert=hidden_metal_alert,
        hidden_metal_detail=hidden_metal_detail,
        grasp_recommendation=grasp_recommendation,
        friction_risk_level=friction_risk_level,
        engineering_notes=notes,
    )


def _build_gemini_prompt(twin_context: Dict[str, Any]) -> str:
    compact_json = json.dumps(twin_context, separators=(",", ":"), sort_keys=True)
    return (
        "You are a robotics and Real2Sim physical digital twin engineer. "
        "Respect the source and synthetic_inputs. Never present simulations as measurements. Return ONLY JSON "
        "with exact keys: object_category (str), summary (str), hidden_metal_alert (bool), "
        "hidden_metal_detail (str), grasp_recommendation (str), "
        'friction_risk_level ("low" | "medium" | "high"), engineering_notes (list of 3-5 concise strings).\n'
        f"Telemetry JSON:\n{compact_json}"
    )


def analyze_digital_twin(
    twin_context: Dict[str, Any],
    api_key: Optional[str] = None,
    transport: Optional[httpx.BaseTransport] = None,
) -> AiAnalysisResult:
    """Analyze a scanned Digital Twin using Gemini REST API or offline deterministic fallback."""
    resolved_key = api_key if api_key is not None else os.getenv("GEMINI_API_KEY")
    if not resolved_key or not resolved_key.strip():
        return _offline_heuristic_analysis(twin_context)

    clean_key = resolved_key.strip()
    payload = {
        "contents": [{"parts": [{"text": _build_gemini_prompt(twin_context)}]}],
        "generationConfig": {
            "responseMimeType": "application/json",
            "temperature": 0.2,
        },
    }
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": clean_key,
    }

    try:
        with httpx.Client(timeout=GEMINI_TIMEOUT_S, transport=transport) as client:
            resp = client.post(GEMINI_ENDPOINT, headers=headers, json=payload)
            resp.raise_for_status()
            body = resp.json()

        if not isinstance(body, dict):
            raise ValueError("Invalid response envelope.")
        candidates = body.get("candidates") or []
        parts = candidates[0]["content"]["parts"]
        raw_text = _strip_json_fences(str(parts[0]["text"]))
        if clean_key in raw_text:
            raise ValueError("Unexpected credential in response.")
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError("Gemini response JSON is not an object.")

        raw_notes = parsed.get("engineering_notes", [])
        if not isinstance(raw_notes, list) or not all(isinstance(n, str) for n in raw_notes):
            raise ValueError("Gemini response 'engineering_notes' must be a list of strings.")

        return AiAnalysisResult(
            provider="gemini_api",
            model=GEMINI_MODEL,
            object_category=str(parsed["object_category"])[:160],
            summary=str(parsed["summary"])[:1200],
            hidden_metal_alert=_parse_strict_bool(parsed["hidden_metal_alert"]),
            hidden_metal_detail=str(parsed["hidden_metal_detail"])[:400],
            grasp_recommendation=str(parsed["grasp_recommendation"])[:600],
            friction_risk_level=parsed["friction_risk_level"],
            engineering_notes=[n[:300] for n in raw_notes[:12]],
        )
    except (httpx.HTTPError, KeyError, IndexError, ValueError, TypeError, ValidationError):
        logger.warning(
            "Gemini AI Inspector request failed; falling back to offline physics heuristic."
        )
        return _offline_heuristic_analysis(twin_context)
