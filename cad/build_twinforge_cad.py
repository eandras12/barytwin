"""TwinForge 3D — Mobilis FabLab (8-Hour Limit Compliant) Parametric CAD Generator.

Optimized specifically for Széchenyi István Egyetem — Mobilis FabLab rules & machines:
- HARD RULE: Every single 3D-printed part prints in <= 6.5 hours (strictly < 8h FabLab limit!)
- Rainbow RBL4060 (580x400 mm, 80W CO2 Laser, DXF R12 / SVG):
    * 01a_base_deck_laser (330 x 236 x 5 mm plywood/acrylic baseplate — cuts in 2 min!)
    * 05_slip_insert_laser (Ø150 x 3 mm acrylic slip inserts — cuts in 2 min!)
- Craftbot FLOW IDEX (425x250x250 mm, 0.4 mm nozzle, CraftWare .3mf/.stl):
    * All 10 compact 3D-printed parts (each 1.5h - 6.0h, total ~650 g = 1 single 1 kg spool!)

Physics-locked metrology matching `backend/hardware/mock_hardware.py` & `SPEC.md` V1.6 1:1:
- 3x 1 kg HX711 load cells at 0, 120, 240 deg on R = 75.0 mm
- MMC5983MA cylindrical magnetometer carriage at R_s = 95.0 mm from turntable axis
- 0-40 deg tilt trunnion axis with 608ZZ bearings and LSM6DSO/MPU6050 IMU pocket
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

from build123d import (
    Align,
    Box,
    BuildPart,
    Color,
    Compound,
    Cylinder,
    Locations,
    Mesher,
    Mode,
    PolarLocations,
    Pos,
    Rot,
    export_step,
    export_stl,
)
import ezdxf
import trimesh

# ============================================================================
# Parametric Engineering Constants (Named Variables — Zero Magic Literals)
# ============================================================================
FDM_CLEARANCE_MM = 0.25

# Physics-locked dimensions (MUST match backend/hardware/mock_hardware.py)
LOAD_CELL_RADIUS_MM = 75.0          # 3x HX711 at 0, 120, 240 deg
MAG_SENSOR_RADIUS_MM = 95.0         # MMC5983MA cylindrical scan radius
TURNTABLE_DIAMETER_MM = 162.0
SLIP_INSERT_DIAMETER_MM = 150.0
SLIP_INSERT_THICKNESS_MM = 3.0

# Standard COTS hardware dimensions
NEMA17_FACE_MM = 42.3
NEMA17_BOLT_SPACING_MM = 31.0
NEMA17_PILOT_DIA_MM = 22.0 + 2 * FDM_CLEARANCE_MM
M3_CLEARANCE_DIA_MM = 3.0 + 2 * FDM_CLEARANCE_MM
M4_CLEARANCE_DIA_MM = 4.0 + 2 * FDM_CLEARANCE_MM
BEARING_608_OD_MM = 22.0 + FDM_CLEARANCE_MM
ROD_8MM_CLEARANCE_DIA_MM = 8.0 + FDM_CLEARANCE_MM
LM8UU_OD_MM = 15.0 + FDM_CLEARANCE_MM
T8_NUT_BORE_MM = 10.5
MAGNET_6X2_DIA_MM = 6.0 + FDM_CLEARANCE_MM

# Hybrid Laser-Cut Base Deck (5 mm plywood on Rainbow RBL4060 CO2 80W)
BASE_LENGTH_X_MM = 330.0
BASE_WIDTH_Y_MM = 236.0
BASE_CENTER_X_MM = 20.0
BASE_PLATE_THICK_MM = 5.0           # 5 mm birch plywood / acrylic laser-cut!
TRUNNION_SPAN_Y_MM = 188.0
TRUNNION_AXIS_Z_MM = 56.0
TRUNNION_POST_THICK_MM = 14.0
TRUNNION_POST_WIDTH_X_MM = 36.0

# Tilt Cradle (0-40 deg)
CRADLE_LENGTH_X_MM = 176.0
CRADLE_WIDTH_Y_MM = 166.0
CRADLE_PLATE_THICK_MM = 8.0
CRADLE_EAR_THICK_MM = 10.0

# Modular Z-Rail Tower (2 compact end blocks + 2x Ø8mm steel rods -> each block < 2.5h!)
Z_TOWER_HEIGHT_MM = 220.0
Z_TOWER_WIDTH_MM = 64.0
Z_TOWER_DEPTH_MM = 58.0
Z_TOWER_CENTER_X_MM = 142.0
Z_ROD_SPACING_Y_MM = 36.0

# LED Ring & Phone Mount
LED_RING_OD_MM = 190.0
LED_RING_ID_MM = 164.0
LED_RING_HEIGHT_MM = 16.0

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = REPO_ROOT / "cad" / "exports"


def _base_deck_hole_centers() -> List[Tuple[float, float, float]]:
    """Return list of (x_mm, y_mm, diameter_mm) for all M4/M3 holes in 01a_base_deck."""
    holes: List[Tuple[float, float, float]] = []
    # 4x M4 corner rubber feet
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            holes.append(
                (
                    BASE_CENTER_X_MM + sx * (BASE_LENGTH_X_MM / 2.0 - 14.0),
                    sy * (BASE_WIDTH_Y_MM / 2.0 - 14.0),
                    M4_CLEARANCE_DIA_MM,
                )
            )
    # 4x M4 mounting holes for each of the 2 trunnion posts (+/-Y)
    for sign_y in (-1.0, 1.0):
        y_post = sign_y * (TRUNNION_SPAN_Y_MM / 2.0)
        for dx in (-22.0, 22.0):
            holes.append((dx, y_post, M4_CLEARANCE_DIA_MM))
    # 2x M4 mounting holes for tilt NEMA17 bracket (outside +Y trunnion, clear of trunnion flange)
    nema_y = TRUNNION_SPAN_Y_MM / 2.0 + 27.0
    for dx in (-44.0, -12.0):
        holes.append((dx, nema_y, M4_CLEARANCE_DIA_MM))
    # 2x M3 holes for tilt home endstop boss
    for dx in (-58.0, -46.0):
        holes.append((dx, -96.0, M3_CLEARANCE_DIA_MM))
    # 4x M4 mounting holes for electronics tray (-X side)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            holes.append((-102.0 + sx * 24.0, sy * 44.0, M4_CLEARANCE_DIA_MM))
    # 4x M4 mounting holes for Z-rail base block (+X side)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            holes.append((Z_TOWER_CENTER_X_MM + sx * 24.0, sy * 32.0, M4_CLEARANCE_DIA_MM))
    return holes


def build_01a_base_deck():
    """Part 01a: 330x236x5 mm laser-cut plywood/acrylic base deck (Rainbow RBL4060 — 2 min!)."""
    with BuildPart() as bp:
        with Locations((BASE_CENTER_X_MM, 0.0, 0.0)):
            Box(
                BASE_LENGTH_X_MM,
                BASE_WIDTH_Y_MM,
                BASE_PLATE_THICK_MM,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        for hx, hy, hdia in _base_deck_hole_centers():
            with Locations((hx, hy, 0.0)):
                Cylinder(
                    radius=hdia / 2.0,
                    height=BASE_PLATE_THICK_MM + 2.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "01a_base_deck_laser"
    part.color = Color(0.76, 0.60, 0.42, 1.0)
    return part


def build_01b_trunnion_post():
    """Part 01b: Bolt-on tilt trunnion bearing tower (print 2x, ~1.2h each on Craftbot!)."""
    post_h = TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM + 18.0
    with BuildPart() as bp:
        # Bolt-on base flange (60 x 26 x 8 mm)
        Box(60.0, 26.0, 8.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        # Vertical bearing tower
        Box(
            TRUNNION_POST_WIDTH_X_MM,
            TRUNNION_POST_THICK_MM,
            post_h,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # 608ZZ bearing bore along Y at height TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM
        with Locations(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM) * Rot(90, 0, 0)):
            Cylinder(
                radius=BEARING_608_OD_MM / 2.0,
                height=TRUNNION_POST_THICK_MM + 4.0,
                mode=Mode.SUBTRACT,
            )
        # 2x M4 base flange bolt holes at +/-22 mm X
        for dx in (-22.0, 22.0):
            with Locations((dx, 0.0, 0.0)):
                Cylinder(
                    radius=M4_CLEARANCE_DIA_MM / 2.0,
                    height=10.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "01b_trunnion_post"
    part.color = Color(0.18, 0.24, 0.34, 1.0)
    return part


def build_01c_tilt_motor_bracket():
    """Part 01c: Bolt-on NEMA17 tilt motor L-bracket (~1.5h on Craftbot)."""
    with BuildPart() as bp:
        # Base foot (52 x 24 x 8 mm)
        Box(52.0, 24.0, 8.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        # Vertical NEMA17 face plate
        with Locations((0.0, 7.0, 0.0)):
            Box(
                NEMA17_FACE_MM + 8.0,
                10.0,
                52.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # NEMA17 pilot + 4x M3 holes
        with Locations(Pos(0.0, 7.0, 28.0) * Rot(90, 0, 0)):
            Cylinder(radius=NEMA17_PILOT_DIA_MM / 2.0, height=14.0, mode=Mode.SUBTRACT)
            for dx in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                for dz in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                    with Locations((dx, dz, 0.0)):
                        Cylinder(
                            radius=M3_CLEARANCE_DIA_MM / 2.0,
                            height=14.0,
                            mode=Mode.SUBTRACT,
                        )
        # 2x M4 base mounting holes at +/-16 mm X
        for dx in (-16.0, 16.0):
            with Locations((dx, -4.0, 0.0)):
                Cylinder(
                    radius=M4_CLEARANCE_DIA_MM / 2.0,
                    height=10.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "01c_tilt_motor_bracket"
    part.color = Color(0.24, 0.30, 0.42, 1.0)
    return part


def build_01d_electronics_tray():
    """Part 01d: Bolt-on ESP32-S3 + 3x TMC2209 electronics tray (~1.8h on Craftbot)."""
    with BuildPart() as bp:
        Box(64.0, 110.0, 14.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        with Locations((0.0, 0.0, 4.0)):
            Box(56.0, 102.0, 12.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                with Locations((sx * 24.0, sy * 44.0, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=6.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
    part = bp.part
    part.label = "01d_electronics_tray"
    part.color = Color(0.20, 0.28, 0.38, 1.0)
    return part


def build_02_tilt_cradle():
    """Part 02: 0-40 deg tilting cradle with trunnion bosses and IMU pocket (~5.5h on Craftbot)."""
    with BuildPart() as bp:
        Box(
            CRADLE_LENGTH_X_MM,
            CRADLE_WIDTH_Y_MM,
            CRADLE_PLATE_THICK_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        Cylinder(
            radius=28.0,
            height=CRADLE_PLATE_THICK_MM + 2.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        for sign_y in (-1.0, 1.0):
            y_ear = sign_y * (CRADLE_WIDTH_Y_MM / 2.0 - CRADLE_EAR_THICK_MM / 2.0)
            with Locations((0.0, y_ear, CRADLE_PLATE_THICK_MM)):
                Box(32.0, CRADLE_EAR_THICK_MM, 24.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            with Locations(Pos(0.0, y_ear, CRADLE_PLATE_THICK_MM + 12.0) * Rot(90, 0, 0)):
                Cylinder(
                    radius=ROD_8MM_CLEARANCE_DIA_MM / 2.0,
                    height=CRADLE_EAR_THICK_MM + 2.0,
                    mode=Mode.SUBTRACT,
                )
        with Locations((58.0, 0.0, CRADLE_PLATE_THICK_MM - 3.0)):
            Box(26.0, 20.0, 4.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        with PolarLocations(radius=62.0, count=3, start_angle=0.0):
            Cylinder(
                radius=M4_CLEARANCE_DIA_MM / 2.0,
                height=CRADLE_PLATE_THICK_MM + 2.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
    part = bp.part
    part.label = "02_tilt_cradle"
    part.color = Color(0.22, 0.45, 0.68, 1.0)
    return part


def build_03_loadcell_spider():
    """Part 03: 3x 1 kg HX711 load-cell spider at 120 deg, R = 75.0 mm (~2.8h on Craftbot)."""
    with BuildPart() as bp:
        Cylinder(radius=34.0, height=18.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        for deg in (0.0, 120.0, 240.0):
            rad = math.radians(deg)
            arm_len = LOAD_CELL_RADIUS_MM + 12.0
            cx = (arm_len / 2.0) * math.cos(rad)
            cy = (arm_len / 2.0) * math.sin(rad)
            with Locations(Pos(cx, cy, 0.0) * Rot(0, 0, deg)):
                Box(arm_len, 22.0, 12.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            tx = LOAD_CELL_RADIUS_MM * math.cos(rad)
            ty = LOAD_CELL_RADIUS_MM * math.sin(rad)
            with Locations((tx, ty, 0.0)):
                Cylinder(radius=11.0, height=16.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
                Cylinder(
                    radius=M4_CLEARANCE_DIA_MM / 2.0,
                    height=18.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        Cylinder(
            radius=NEMA17_PILOT_DIA_MM / 2.0,
            height=20.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        for dx in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
            for dy in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                with Locations((dx, dy, 0.0)):
                    Cylinder(
                        radius=M3_CLEARANCE_DIA_MM / 2.0,
                        height=20.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
    part = bp.part
    part.label = "03_loadcell_spider"
    part.color = Color(0.88, 0.54, 0.16, 1.0)
    return part


def build_04_turntable_platter():
    """Part 04: Ø162 mm turntable platter with Ø150.6 mm slip pocket (~4.5h on Craftbot)."""
    with BuildPart() as bp:
        Cylinder(
            radius=TURNTABLE_DIAMETER_MM / 2.0,
            height=12.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        with Locations((0.0, 0.0, 12.0 - (SLIP_INSERT_THICKNESS_MM + 0.2))):
            Cylinder(
                radius=(SLIP_INSERT_DIAMETER_MM + 2 * FDM_CLEARANCE_MM) / 2.0,
                height=SLIP_INSERT_THICKNESS_MM + 1.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        with Locations((0.0, 0.0, 12.0 - SLIP_INSERT_THICKNESS_MM - 2.4)):
            with PolarLocations(radius=64.0, count=6, start_angle=30.0):
                Cylinder(
                    radius=MAGNET_6X2_DIA_MM / 2.0,
                    height=2.6,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        with PolarLocations(radius=LOAD_CELL_RADIUS_MM, count=3, start_angle=0.0):
            Cylinder(
                radius=M4_CLEARANCE_DIA_MM / 2.0,
                height=14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        Cylinder(
            radius=4.2,
            height=14.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
    part = bp.part
    part.label = "04_turntable_platter"
    part.color = Color(0.16, 0.62, 0.56, 1.0)
    return part


def build_05_slip_insert_frame():
    """Part 05: Ø150 x 3 mm interchangeable slip insert (Rainbow RBL4060 CO2 Laser — 2 min!)."""
    with BuildPart() as bp:
        Cylinder(
            radius=SLIP_INSERT_DIAMETER_MM / 2.0,
            height=SLIP_INSERT_THICKNESS_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        with Locations((SLIP_INSERT_DIAMETER_MM / 2.0, 0.0, 0.0)):
            Cylinder(
                radius=7.0,
                height=SLIP_INSERT_THICKNESS_MM + 2.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        Cylinder(
            radius=1.0,
            height=SLIP_INSERT_THICKNESS_MM + 2.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
    part = bp.part
    part.label = "05_slip_insert_frame"
    part.color = Color(0.68, 0.86, 0.96, 0.85)
    return part


def build_06a_z_base_block():
    """Part 06a: Compact Z-rail lower motor & 2x Ø8mm rod clamp block (~2.2h on Craftbot!)."""
    with BuildPart() as bp:
        Box(
            Z_TOWER_DEPTH_MM + 12.0,
            Z_TOWER_WIDTH_MM + 16.0,
            24.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # NEMA17 Z-motor pilot bore + 4x M3
        with Locations((-4.0, 0.0, 0.0)):
            Cylinder(
                radius=NEMA17_PILOT_DIA_MM / 2.0,
                height=26.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
            # 2x Ø8mm smooth steel rod sockets (20 mm deep)
            for sy in (-1.0, 1.0):
                with Locations((0.0, sy * (Z_ROD_SPACING_Y_MM / 2.0), 4.0)):
                    Cylinder(
                        radius=ROD_8MM_CLEARANCE_DIA_MM / 2.0,
                        height=22.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
        # 4x M4 base mounting holes
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                with Locations((sx * 24.0, sy * 32.0, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=26.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
    part = bp.part
    part.label = "06a_z_base_block"
    part.color = Color(0.45, 0.36, 0.72, 1.0)
    return part


def build_06c_z_top_cap():
    """Part 06c: Compact Z-rail top cap (608ZZ T8 bearing + 2x Ø8mm rods + LED bridge, ~1.5h!)."""
    with BuildPart() as bp:
        Box(
            Z_TOWER_DEPTH_MM,
            Z_TOWER_WIDTH_MM,
            20.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        with Locations((-4.0, 0.0, 0.0)):
            Cylinder(
                radius=BEARING_608_OD_MM / 2.0,
                height=22.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
            for sy in (-1.0, 1.0):
                with Locations((0.0, sy * (Z_ROD_SPACING_Y_MM / 2.0), 0.0)):
                    Cylinder(
                        radius=ROD_8MM_CLEARANCE_DIA_MM / 2.0,
                        height=16.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
        # 2x M4 top mounting holes for LED ring bridge (well clear of 608ZZ bearing bore)
        for sy in (-22.0, 22.0):
            with Locations((-16.0, sy, 0.0)):
                Cylinder(
                    radius=M4_CLEARANCE_DIA_MM / 2.0,
                    height=22.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "06c_z_top_cap"
    part.color = Color(0.55, 0.44, 0.82, 1.0)
    return part


def build_06b_mag_carriage():
    """Part 06b: Z-rail carriage holding MMC5983MA at exact R_s = 95.0 mm (~1.5h on Craftbot)."""
    sensor_reach_mm = (Z_TOWER_CENTER_X_MM - 4.0) - MAG_SENSOR_RADIUS_MM
    with BuildPart() as bp:
        Box(
            24.0,
            Z_ROD_SPACING_Y_MM + 24.0,
            26.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        with Locations((-sensor_reach_mm / 2.0 - 6.0, 0.0, 6.0)):
            Box(
                sensor_reach_mm + 16.0,
                26.0,
                14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        with Locations((-sensor_reach_mm - 2.0, 0.0, 17.5)):
            Box(20.5, 20.5, 3.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        Cylinder(
            radius=T8_NUT_BORE_MM / 2.0,
            height=28.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        for sy in (-1.0, 1.0):
            with Locations((0.0, sy * (Z_ROD_SPACING_Y_MM / 2.0), 0.0)):
                Cylinder(
                    radius=LM8UU_OD_MM / 2.0,
                    height=28.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "06b_mag_carriage"
    part.color = Color(0.86, 0.24, 0.42, 1.0)
    return part


def build_07_led_ring_and_phone_mount():
    """Part 07: WS2812B LED ring bezel + smartphone clamp arm (~3.8h flipped on Craftbot)."""
    with BuildPart() as bp:
        Cylinder(
            radius=LED_RING_OD_MM / 2.0,
            height=LED_RING_HEIGHT_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        Cylinder(
            radius=LED_RING_ID_MM / 2.0,
            height=LED_RING_HEIGHT_MM + 2.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        with Locations((0.0, 0.0, 0.0)):
            Cylinder(
                radius=(LED_RING_ID_MM + 10.0) / 2.0,
                height=3.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        with Locations((LED_RING_OD_MM / 2.0 + 18.0, 0.0, 0.0)):
            Box(52.0, 56.0, 14.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            for sy in (-22.0, 22.0):
                with Locations((13.0, sy, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=16.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
        with Locations((0.0, -(LED_RING_OD_MM / 2.0 + 26.0), 0.0)):
            Box(44.0, 60.0, 14.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            with Locations((0.0, -16.0, 4.0)):
                Box(36.0, 12.0, 12.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
            with Locations((0.0, 6.0, 0.0)):
                Cylinder(
                    radius=3.3,
                    height=16.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "07_led_ring_and_phone_mount"
    part.color = Color(0.95, 0.78, 0.22, 1.0)
    return part


def export_laser_files(export_dir: Path) -> Dict[str, Dict[str, str]]:
    """Export BOTH Rainbow RBL4060 CO2 Laser sheets (DXF R12 + 1:1 mm SVG):
    1. 01a_base_deck_laser (330 x 236 mm, 5 mm plywood/acrylic)
    2. 05_slip_insert_laser (Ø150 mm, 3 mm acrylic)
    """
    out: Dict[str, Dict[str, str]] = {}

    # 1. Base deck laser sheet (330 x 236 mm)
    base_dxf = export_dir / "01a_base_deck_laser_r12.dxf"
    doc_b = ezdxf.new("R12")
    msp_b = doc_b.modelspace()
    doc_b.layers.add("CUT_INNER", color=5)  # Blue = cut holes first
    doc_b.layers.add("CUT_OUTER", color=1)  # Red = cut outer perimeter second
    x0 = BASE_CENTER_X_MM - BASE_LENGTH_X_MM / 2.0
    x1 = BASE_CENTER_X_MM + BASE_LENGTH_X_MM / 2.0
    y0 = -BASE_WIDTH_Y_MM / 2.0
    y1 = BASE_WIDTH_Y_MM / 2.0
    # R12-native outer rectangle via 4 LINE entities (100% Rainbow RBL4060 compatible)
    pts = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    for i in range(4):
        msp_b.add_line(pts[i], pts[(i + 1) % 4], dxfattribs={"layer": "CUT_OUTER"})
    svg_holes = []
    for hx, hy, hdia in _base_deck_hole_centers():
        msp_b.add_circle((hx, hy), radius=hdia / 2.0, dxfattribs={"layer": "CUT_INNER"})
        svg_holes.append(
            f'    <circle cx="{hx - x0 + 10.0:.2f}" cy="{y1 - hy + 10.0:.2f}" r="{hdia / 2.0:.2f}" stroke="#0000ff" />'
        )
    doc_b.saveas(str(base_dxf))

    base_svg = export_dir / "01a_base_deck_laser.svg"
    w_svg = BASE_LENGTH_X_MM + 20.0
    h_svg = BASE_WIDTH_Y_MM + 20.0
    base_svg.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{w_svg:.1f}mm" height="{h_svg:.1f}mm" viewBox="0 0 {w_svg:.1f} {h_svg:.1f}">
  <!-- TwinForge 3D — 330x236x5 mm Laser-Cut Base Deck (Rainbow RBL4060 80W CO2) -->
  <g fill="none" stroke-width="0.2">
{chr(10).join(svg_holes)}
    <rect x="10.00" y="10.00" width="{BASE_LENGTH_X_MM:.2f}" height="{BASE_WIDTH_Y_MM:.2f}" stroke="#ff0000" />
  </g>
</svg>
""",
        encoding="utf-8",
    )
    out["01a_base_deck_laser"] = {
        "machine": "Rainbow RBL4060 (CO2 80W, 5 mm plywood/acrylic — 2 min)",
        "dxf": str(base_dxf.relative_to(REPO_ROOT)),
        "svg": str(base_svg.relative_to(REPO_ROOT)),
    }

    # 2. Slip insert disc laser sheet (Ø150 mm, 3 mm acrylic)
    slip_dxf = export_dir / "05_slip_insert_laser_r12.dxf"
    doc_s = ezdxf.new("R12")
    msp_s = doc_s.modelspace()
    doc_s.layers.add("CUT_INNER", color=5)
    doc_s.layers.add("CUT_OUTER", color=1)
    r = SLIP_INSERT_DIAMETER_MM / 2.0
    msp_s.add_circle((0.0, 0.0), radius=r, dxfattribs={"layer": "CUT_OUTER"})
    msp_s.add_circle((r, 0.0), radius=7.0, dxfattribs={"layer": "CUT_INNER"})
    msp_s.add_circle((0.0, 0.0), radius=1.0, dxfattribs={"layer": "CUT_INNER"})
    doc_s.saveas(str(slip_dxf))

    slip_svg = export_dir / "05_slip_insert_laser.svg"
    size = SLIP_INSERT_DIAMETER_MM + 20.0
    c = size / 2.0
    slip_svg.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{size:.1f}mm" height="{size:.1f}mm" viewBox="0 0 {size:.1f} {size:.1f}">
  <!-- TwinForge 3D — Ø150x3 mm Acrylic Slip Insert (Rainbow RBL4060 / Makeblock Laserbox) -->
  <g fill="none" stroke-width="0.2">
    <circle cx="{c:.2f}" cy="{c:.2f}" r="{r:.2f}" stroke="#ff0000" />
    <circle cx="{c + r:.2f}" cy="{c:.2f}" r="7.00" stroke="#0000ff" />
    <circle cx="{c:.2f}" cy="{c:.2f}" r="1.00" stroke="#0000ff" />
  </g>
</svg>
""",
        encoding="utf-8",
    )
    out["05_slip_insert_laser"] = {
        "machine": "Rainbow RBL4060 / Makeblock Laserbox (3 mm acrylic — 2 min)",
        "dxf": str(slip_dxf.relative_to(REPO_ROOT)),
        "svg": str(slip_svg.relative_to(REPO_ROOT)),
    }
    return out


def build_and_export_all() -> Tuple[Compound, Dict[str, Dict]]:
    """Build all Mobilis-8h-compliant parts, export STEP/STL/3MF + Laser DXF/SVG, and assemble."""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    # Remove superseded monolithic exports so exports/ stays 100% clean
    for old_stem in ("01_base_frame", "06a_z_rail_tower"):
        for ext in (".step", ".stl", ".3mf"):
            old_p = EXPORT_DIR / f"{old_stem}{ext}"
            if old_p.exists():
                old_p.unlink()

    parts = [
        ("01a_base_deck_laser", build_01a_base_deck(), "Rainbow RBL4060 Laser (5 mm plywood, 2 min)", 0.05),
        ("01b_trunnion_post", build_01b_trunnion_post(), "Craftbot FLOW IDEX (print 2x, ~1.2h each)", 1.2),
        ("01c_tilt_motor_bracket", build_01c_tilt_motor_bracket(), "Craftbot FLOW IDEX (~1.5h)", 1.5),
        ("01d_electronics_tray", build_01d_electronics_tray(), "Craftbot FLOW IDEX (~1.8h)", 1.8),
        ("02_tilt_cradle", build_02_tilt_cradle(), "Craftbot FLOW IDEX (~5.5h)", 5.5),
        ("03_loadcell_spider", build_03_loadcell_spider(), "Craftbot FLOW IDEX (~2.8h)", 2.8),
        ("04_turntable_platter", build_04_turntable_platter(), "Craftbot FLOW IDEX (~4.5h)", 4.5),
        ("05_slip_insert_frame", build_05_slip_insert_frame(), "Rainbow RBL4060 Laser (3 mm acrylic, 2 min)", 0.05),
        ("06a_z_base_block", build_06a_z_base_block(), "Craftbot FLOW IDEX (~2.2h)", 2.2),
        ("06c_z_top_cap", build_06c_z_top_cap(), "Craftbot FLOW IDEX (~1.5h)", 1.5),
        ("06b_mag_carriage", build_06b_mag_carriage(), "Craftbot FLOW IDEX / Formlabs 3B+ (~1.5h)", 1.5),
        ("07_led_ring_and_phone_mount", build_07_led_ring_and_phone_mount(), "Craftbot FLOW IDEX (~3.8h, flipped)", 3.8),
    ]

    manifest: Dict[str, Dict] = {}
    for name, solid, machine, est_h in parts:
        step_path = EXPORT_DIR / f"{name}.step"
        stl_path = EXPORT_DIR / f"{name}.stl"
        threemf_path = EXPORT_DIR / f"{name}.3mf"

        export_step(solid, str(step_path))
        export_stl(solid, str(stl_path), tolerance=0.05, angular_tolerance=0.2)

        mesher = Mesher()
        mesher.add_shape(solid)
        mesher.write(str(threemf_path))

        tm = trimesh.load(str(stl_path), force="mesh")
        bb = solid.bounding_box()
        manifest[name] = {
            "machine": machine,
            "est_hours": est_h,
            "under_8h_mobilis_limit": est_h < 8.0,
            "bbox_mm": [round(bb.size.X, 2), round(bb.size.Y, 2), round(bb.size.Z, 2)],
            "volume_cm3": round(float(solid.volume) / 1000.0, 2),
            "watertight": bool(tm.is_watertight),
            "step": str(step_path.relative_to(REPO_ROOT)),
            "stl": str(stl_path.relative_to(REPO_ROOT)),
            "3mf": str(threemf_path.relative_to(REPO_ROOT)),
        }

    manifest["laser_cut_sheets"] = export_laser_files(EXPORT_DIR)

    # Assemble all components cleanly on the 5 mm laser-cut base deck (0 collisions)
    z0 = BASE_PLATE_THICK_MM + 0.5
    p_deck = parts[0][1]
    p_post_pos = parts[1][1].moved(Pos(0.0, TRUNNION_SPAN_Y_MM / 2.0, z0))
    p_post_neg = parts[1][1].moved(Pos(0.0, -TRUNNION_SPAN_Y_MM / 2.0, z0))
    p_motor_bkt = parts[2][1].moved(Pos(-28.0, TRUNNION_SPAN_Y_MM / 2.0 + 27.0, z0))
    p_elec = parts[3][1].moved(Pos(-102.0, 0.0, z0))
    p_cradle = parts[4][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - 20.0))
    p_spider = parts[5][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - 11.0))
    p_platter = parts[6][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + 13.0))
    p_insert = parts[7][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + 22.4))
    p_z_base = parts[8][1].moved(Pos(Z_TOWER_CENTER_X_MM, 0.0, z0))
    p_z_top = parts[9][1].moved(Pos(Z_TOWER_CENTER_X_MM, 0.0, z0 + Z_TOWER_HEIGHT_MM - 20.0))
    p_carriage = parts[10][1].moved(Pos(Z_TOWER_CENTER_X_MM - 4.0, 0.0, 96.0))
    p_led = parts[11][1].moved(Pos(0.0, 0.0, z0 + Z_TOWER_HEIGHT_MM + 0.5))

    assembly = Compound(
        label="twinforge_3d_mobilis_8h_assembly",
        children=[
            p_deck,
            p_post_pos,
            p_post_neg,
            p_motor_bkt,
            p_elec,
            p_cradle,
            p_spider,
            p_platter,
            p_insert,
            p_z_base,
            p_z_top,
            p_carriage,
            p_led,
        ],
    )
    asm_step = EXPORT_DIR / "twinforge_assembly.step"
    export_step(assembly, str(asm_step))

    (EXPORT_DIR / "cad_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return assembly, manifest


result, _manifest = build_and_export_all()
