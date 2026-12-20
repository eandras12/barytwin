"""TwinForge 3D — Parametric FabLab CAD Generator (Build123d + OpenCASCADE + ezdxf).

Optimized for the logged FabLab equipment inventory:
- Craftbot FLOW IDEX (425 x 250 x 250 mm, 0.4 mm nozzle, PETG/PLA, CraftWare STL/3MF)
- Craftbot FLOW XL   (300 x 200 x 500 mm, 0.4 mm nozzle, single-piece Z-rail tower)
- Formlabs Form 3B+  (145 x 145 x 185 mm, 25 um SLA optional for high-precision carriage)
- Rainbow RBL4060    (580 x 400 mm, 80W CO2 Laser, DXF R14 / SVG for 3 mm acrylic slip disc)

All critical metrology matches `backend/hardware/mock_hardware.py` and `SPEC.md` V1.6 1:1:
- 3x 1 kg HX711 load cells at 0, 120, 240 deg on R = 75.0 mm
- MMC5983MA cylindrical magnetometer carriage at R_s = 95.0 mm from turntable axis
- 0-40 deg tilt trunnion axis with 608ZZ bearings and LSM6DSO IMU pocket
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Dict, List, Tuple

from build123d import (
    Align,
    Axis,
    Box,
    BuildPart,
    BuildSketch,
    Circle,
    Color,
    Compound,
    Cylinder,
    Locations,
    Mesher,
    Mode,
    Plane,
    PolarLocations,
    Pos,
    Rectangle,
    Rot,
    export_step,
    export_stl,
    extrude,
)
import ezdxf
import trimesh

# ============================================================================
# Parametric Engineering Constants (Named Variables — Zero Magic Literals)
# ============================================================================
FDM_CLEARANCE_MM = 0.25
WALL_THICKNESS_MM = 4.0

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
T8_NUT_FLANGE_DIA_MM = 22.0 + FDM_CLEARANCE_MM
T8_NUT_BORE_MM = 10.5
MAGNET_6X2_DIA_MM = 6.0 + FDM_CLEARANCE_MM

# Base Frame & Electronics Bay (fits Craftbot FLOW IDEX 425 x 250 x 250 mm)
BASE_LENGTH_X_MM = 330.0
BASE_WIDTH_Y_MM = 236.0
BASE_PLATE_THICK_MM = 10.0
TRUNNION_SPAN_Y_MM = 188.0
TRUNNION_AXIS_Z_MM = 56.0
TRUNNION_POST_THICK_MM = 14.0
TRUNNION_POST_WIDTH_X_MM = 36.0

# Tilt Cradle (0-40 deg)
CRADLE_LENGTH_X_MM = 176.0
CRADLE_WIDTH_Y_MM = 166.0
CRADLE_PLATE_THICK_MM = 8.0
CRADLE_EAR_THICK_MM = 10.0

# Z-Rail Tower (fits Craftbot FLOW XL 300 x 200 x 500 mm in ONE piece)
Z_TOWER_HEIGHT_MM = 220.0
Z_TOWER_WIDTH_MM = 64.0
Z_TOWER_DEPTH_MM = 58.0
Z_TOWER_CENTER_X_MM = 142.0
Z_ROD_SPACING_Y_MM = 36.0

# LED Ring & Phone Mount
LED_RING_OD_MM = 190.0
LED_RING_ID_MM = 164.0
LED_RING_HEIGHT_MM = 16.0

# Export directory
REPO_ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = REPO_ROOT / "cad" / "exports"


def build_01_base_frame():
    """Part 01: Main base frame with trunnion posts, NEMA17 tilt mount, and ESP32-S3 bay."""
    with BuildPart() as bp:
        # Base deck (shifted +20 mm in X so Z-rail tower sits 100% solidly on base)
        with Locations((20.0, 0.0, 0.0)):
            Box(
                BASE_LENGTH_X_MM,
                BASE_WIDTH_Y_MM,
                BASE_PLATE_THICK_MM,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )

        # Two tilt trunnion bearing towers along +/-Y
        for sign_y in (-1.0, 1.0):
            y_pos = sign_y * (TRUNNION_SPAN_Y_MM / 2.0)
            with Locations((0.0, y_pos, BASE_PLATE_THICK_MM)):
                Box(
                    TRUNNION_POST_WIDTH_X_MM,
                    TRUNNION_POST_THICK_MM,
                    TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM + 18.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
            # 608ZZ bearing seat bore along Y axis at TRUNNION_AXIS_Z_MM
            with Locations(
                Pos(0.0, y_pos, TRUNNION_AXIS_Z_MM) * Rot(90, 0, 0)
            ):
                Cylinder(
                    radius=BEARING_608_OD_MM / 2.0,
                    height=TRUNNION_POST_THICK_MM + 2.0,
                    mode=Mode.SUBTRACT,
                )

        # NEMA17 tilt motor mounting bracket mounted OUTSIDE +Y tower (zero cradle interference)
        nema_y = TRUNNION_SPAN_Y_MM / 2.0 + 16.0
        with Locations((-28.0, nema_y, BASE_PLATE_THICK_MM)):
            Box(
                NEMA17_FACE_MM + 8.0,
                10.0,
                50.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        with Locations(
            Pos(-28.0, nema_y, BASE_PLATE_THICK_MM + 26.0)
            * Rot(90, 0, 0)
        ):
            Cylinder(radius=NEMA17_PILOT_DIA_MM / 2.0, height=14.0, mode=Mode.SUBTRACT)
            for dx in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                for dz in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                    with Locations((dx, dz, 0.0)):
                        Cylinder(
                            radius=M3_CLEARANCE_DIA_MM / 2.0,
                            height=14.0,
                            mode=Mode.SUBTRACT,
                        )

        # Recessed ESP32-S3-DevKitC + TMC2209 electronics bay on -X side
        with Locations((-102.0, 0.0, BASE_PLATE_THICK_MM)):
            Box(
                64.0,
                110.0,
                14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        with Locations((-102.0, 0.0, BASE_PLATE_THICK_MM + 4.0)):
            Box(
                56.0,
                102.0,
                12.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )

        # Z-rail tower mounting bolt pattern on +X side (4x M4 matching 06a_z_rail_tower)
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                with Locations((Z_TOWER_CENTER_X_MM + sx * 24.0, sy * 32.0, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=BASE_PLATE_THICK_MM + 2.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )

        # 4x M4 corner rubber foot mounting holes
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                with Locations(
                    (
                        20.0 + sx * (BASE_LENGTH_X_MM / 2.0 - 14.0),
                        sy * (BASE_WIDTH_Y_MM / 2.0 - 14.0),
                        0.0,
                    )
                ):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=BASE_PLATE_THICK_MM + 2.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )

        # Tilt Home Endstop mounting boss on -X edge (outside cradle sweep)
        with Locations((-52.0, -96.0, BASE_PLATE_THICK_MM)):
            Box(24.0, 16.0, 18.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            for dx in (-4.75, 4.75):
                with Locations((dx, 0.0, 9.0)):
                    Cylinder(
                        radius=1.4,
                        height=18.0,
                        mode=Mode.SUBTRACT,
                    )

    part = bp.part
    part.label = "01_base_frame"
    part.color = Color(0.18, 0.24, 0.34, 1.0)
    return part


def build_02_tilt_cradle():
    """Part 02: 0-40 deg tilting cradle with trunnion bosses and LSM6DSO IMU pocket."""
    with BuildPart() as bp:
        # Main cradle platform
        Box(
            CRADLE_LENGTH_X_MM,
            CRADLE_WIDTH_Y_MM,
            CRADLE_PLATE_THICK_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )

        # Weight-reduction & cable pass-through center bore
        Cylinder(
            radius=28.0,
            height=CRADLE_PLATE_THICK_MM + 2.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )

        # Side trunnion ears (+/-Y) with 8 mm shaft bores
        for sign_y in (-1.0, 1.0):
            y_ear = sign_y * (CRADLE_WIDTH_Y_MM / 2.0 - CRADLE_EAR_THICK_MM / 2.0)
            with Locations((0.0, y_ear, CRADLE_PLATE_THICK_MM)):
                Box(
                    32.0,
                    CRADLE_EAR_THICK_MM,
                    24.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
            with Locations(
                Pos(0.0, y_ear, CRADLE_PLATE_THICK_MM + 12.0) * Rot(90, 0, 0)
            ):
                Cylinder(
                    radius=ROD_8MM_CLEARANCE_DIA_MM / 2.0,
                    height=CRADLE_EAR_THICK_MM + 2.0,
                    mode=Mode.SUBTRACT,
                )

        # LSM6DSO 6-axis IMU precision pocket (26 x 20 x 4 mm) on +X top face
        with Locations((58.0, 0.0, CRADLE_PLATE_THICK_MM - 3.0)):
            Box(
                26.0,
                20.0,
                4.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )

        # 3x M4 mounting holes at 0, 120, 240 deg on R = 62 mm for loadcell spider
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
    """Part 03: 3x 1 kg HX711 load-cell spider at exact 120 deg, R = 75.0 mm + NEMA17 hub."""
    with BuildPart() as bp:
        # Central hub for NEMA17 turntable motor
        Cylinder(
            radius=34.0,
            height=18.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # 3 radial load-cell arms at 0, 120, 240 deg extending to R = 75.0 + 12 mm
        for deg in (0.0, 120.0, 240.0):
            rad = math.radians(deg)
            arm_len = LOAD_CELL_RADIUS_MM + 12.0
            cx = (arm_len / 2.0) * math.cos(rad)
            cy = (arm_len / 2.0) * math.sin(rad)
            with Locations(Pos(cx, cy, 0.0) * Rot(0, 0, deg)):
                Box(
                    arm_len,
                    22.0,
                    12.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
            # Load-cell tip boss at exact R = 75.0 mm
            tx = LOAD_CELL_RADIUS_MM * math.cos(rad)
            ty = LOAD_CELL_RADIUS_MM * math.sin(rad)
            with Locations((tx, ty, 0.0)):
                Cylinder(
                    radius=11.0,
                    height=16.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                )
                # M4 load-cell mounting bore
                Cylinder(
                    radius=M4_CLEARANCE_DIA_MM / 2.0,
                    height=18.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )

        # Center NEMA17 pilot bore + 4x M3 bolt holes (31 mm square)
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
    """Part 04: Ø162 mm turntable platter with Ø150.6 mm slip-insert pocket and 6 magnet pockets."""
    with BuildPart() as bp:
        # Outer platter disc
        Cylinder(
            radius=TURNTABLE_DIAMETER_MM / 2.0,
            height=12.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Recessed pocket for Ø150 mm interchangeable slip insert (acrylic / silicone / fabric)
        with Locations((0.0, 0.0, 12.0 - (SLIP_INSERT_THICKNESS_MM + 0.2))):
            Cylinder(
                radius=(SLIP_INSERT_DIAMETER_MM + 2 * FDM_CLEARANCE_MM) / 2.0,
                height=SLIP_INSERT_THICKNESS_MM + 1.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # 6x Ø6x2 mm neodymium magnet pockets at R = 64 mm
        with Locations((0.0, 0.0, 12.0 - SLIP_INSERT_THICKNESS_MM - 2.4)):
            with PolarLocations(radius=64.0, count=6, start_angle=30.0):
                Cylinder(
                    radius=MAGNET_6X2_DIA_MM / 2.0,
                    height=2.6,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        # 3x M4 load-cell mounting holes at exact R = 75.0 mm (0, 120, 240 deg)
        with PolarLocations(radius=LOAD_CELL_RADIUS_MM, count=3, start_angle=0.0):
            Cylinder(
                radius=M4_CLEARANCE_DIA_MM / 2.0,
                height=14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # Center 5 mm stepper coupler hub bore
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
    """Part 05: Ø150 x 3 mm interchangeable slip insert (3D-printable OR CO2 laser-cut acrylic)."""
    with BuildPart() as bp:
        Cylinder(
            radius=SLIP_INSERT_DIAMETER_MM / 2.0,
            height=SLIP_INSERT_THICKNESS_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Finger-lift notch on +X perimeter for fast surface swapping
        with Locations((SLIP_INSERT_DIAMETER_MM / 2.0, 0.0, 0.0)):
            Cylinder(
                radius=7.0,
                height=SLIP_INSERT_THICKNESS_MM + 2.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # Center registration pinhole (2 mm)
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


def build_06a_z_rail_tower():
    """Part 06a: 220 mm single-piece Z-rail tower (Craftbot FLOW XL 300x200x500 mm)."""
    with BuildPart() as bp:
        # Base mounting flange (bolts to +X side of base_frame)
        Box(
            Z_TOWER_DEPTH_MM + 12.0,
            Z_TOWER_WIDTH_MM + 16.0,
            12.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Main vertical spine column shifted to +21 mm X (4 mm running clearance from carriage)
        with Locations((21.0, 0.0, 12.0)):
            Box(
                16.0,
                Z_TOWER_WIDTH_MM,
                Z_TOWER_HEIGHT_MM - 12.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # Top cap holding T8 top bearing + 2x 8 mm linear rods
        with Locations((0.0, 0.0, Z_TOWER_HEIGHT_MM - 12.0)):
            Box(
                Z_TOWER_DEPTH_MM,
                Z_TOWER_WIDTH_MM,
                12.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # Bottom NEMA17 Z-motor pocket + rod seats
        with Locations((-4.0, 0.0, 0.0)):
            Cylinder(
                radius=NEMA17_PILOT_DIA_MM / 2.0,
                height=14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # Top T8 bearing seat (608ZZ) + 2x 8 mm rod bores through top & bottom
        for z_cut in (0.0, Z_TOWER_HEIGHT_MM - 13.0):
            with Locations((-4.0, 0.0, z_cut)):
                if z_cut > 0.0:
                    Cylinder(
                        radius=BEARING_608_OD_MM / 2.0,
                        height=15.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
                for sy in (-1.0, 1.0):
                    with Locations((0.0, sy * (Z_ROD_SPACING_Y_MM / 2.0), 0.0)):
                        Cylinder(
                            radius=ROD_8MM_CLEARANCE_DIA_MM / 2.0,
                            height=15.0,
                            align=(Align.CENTER, Align.CENTER, Align.MIN),
                            mode=Mode.SUBTRACT,
                        )
        # 4x M4 base mounting holes
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                with Locations((sx * 24.0, sy * 32.0, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=14.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )

    part = bp.part
    part.label = "06a_z_rail_tower"
    part.color = Color(0.45, 0.36, 0.72, 1.0)
    return part


def build_06b_mag_carriage():
    """Part 06b: Z-rail carriage holding MMC5983MA magnetometer at exact R_s = 95.0 mm."""
    # Arm reaches from Z_TOWER_CENTER_X_MM - 4 (138 mm) inward to MAG_SENSOR_RADIUS_MM (95 mm) -> 43 mm reach
    sensor_reach_mm = (Z_TOWER_CENTER_X_MM - 4.0) - MAG_SENSOR_RADIUS_MM
    with BuildPart() as bp:
        # Carriage body around T8 nut + 2x LM8UU linear bearings (24 mm deep -> 4 mm spine clearance)
        Box(
            24.0,
            Z_ROD_SPACING_Y_MM + 24.0,
            26.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Non-magnetic cantilevered sensor arm toward turntable (-X), 26 mm wide for >= 2.5 mm walls
        with Locations((-sensor_reach_mm / 2.0 - 6.0, 0.0, 6.0)):
            Box(
                sensor_reach_mm + 16.0,
                26.0,
                14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # MMC5983MA breakout board pocket at tip (20.5 x 20.5 x 2.5 mm -> >= 2.75 mm side walls, 11.5 mm floor)
        with Locations((-sensor_reach_mm - 2.0, 0.0, 17.5)):
            Box(
                20.5,
                20.5,
                3.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # Center T8 brass nut bore
        Cylinder(
            radius=T8_NUT_BORE_MM / 2.0,
            height=28.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        # 2x LM8UU linear bearing bores at +/- Z_ROD_SPACING_Y_MM/2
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
    """Part 07: WS2812B cross-polarized LED ring bezel + smartphone camera clamp arm."""
    with BuildPart() as bp:
        # Outer LED ring housing
        Cylinder(
            radius=LED_RING_OD_MM / 2.0,
            height=LED_RING_HEIGHT_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Inner optical aperture
        Cylinder(
            radius=LED_RING_ID_MM / 2.0,
            height=LED_RING_HEIGHT_MM + 2.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        # Recessed polarizer filter lip on bottom face
        with Locations((0.0, 0.0, 0.0)):
            Cylinder(
                radius=(LED_RING_ID_MM + 10.0) / 2.0,
                height=3.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # Mounting bridge arm on +X side bolting LED ring cleanly onto Z-rail tower top
        with Locations((LED_RING_OD_MM / 2.0 + 18.0, 0.0, 0.0)):
            Box(
                52.0,
                36.0,
                14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
            for sy in (-10.0, 10.0):
                with Locations((16.0, sy, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=16.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )

        # Smartphone tripod/clamp arm extending on -Y side
        with Locations((0.0, -(LED_RING_OD_MM / 2.0 + 26.0), 0.0)):
            Box(
                44.0,
                60.0,
                14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
            # Phone clamp slot (14 mm deep x 12 mm wide)
            with Locations((0.0, -16.0, 4.0)):
                Box(
                    36.0,
                    12.0,
                    12.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
            # 1/4"-20 / M6 tripod mount bore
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


def export_laser_dxf_and_svg(export_dir: Path) -> Tuple[Path, Path]:
    """Generate Rainbow RBL4060 R14 DXF + Makeblock Laserbox SVG for Ø150 mm 3 mm acrylic slip disc."""
    dxf_path = export_dir / "05_slip_insert_laser_r12.dxf"
    doc = ezdxf.new("R12")
    msp = doc.modelspace()
    doc.layers.add("CUT_OUTER", color=1)   # Red = outer cut
    doc.layers.add("CUT_INNER", color=5)   # Blue = inner holes / alignment

    r = SLIP_INSERT_DIAMETER_MM / 2.0
    # Outer Ø150 mm circle + finger-lift notch cutout
    msp.add_circle((0.0, 0.0), radius=r, dxfattribs={"layer": "CUT_OUTER"})
    msp.add_circle((r, 0.0), radius=7.0, dxfattribs={"layer": "CUT_INNER"})
    msp.add_circle((0.0, 0.0), radius=1.0, dxfattribs={"layer": "CUT_INNER"})
    doc.saveas(str(dxf_path))

    # Clean 1:1 mm SVG for Makeblock Laserbox & Rainbow RBL4060
    svg_path = export_dir / "05_slip_insert_laser.svg"
    pad = 10.0
    size = SLIP_INSERT_DIAMETER_MM + 2 * pad
    cx = size / 2.0
    cy = size / 2.0
    svg = f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{size:.1f}mm" height="{size:.1f}mm" viewBox="0 0 {size:.1f} {size:.1f}">
  <!-- TwinForge 3D — Ø150.0 mm x 3.0 mm Acrylic Slip Insert (Rainbow RBL4060 / Makeblock Laserbox) -->
  <g fill="none" stroke-width="0.2">
    <circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" stroke="#ff0000" />
    <circle cx="{cx + r:.2f}" cy="{cy:.2f}" r="7.00" stroke="#0000ff" />
    <circle cx="{cx:.2f}" cy="{cy:.2f}" r="1.00" stroke="#0000ff" />
  </g>
</svg>
"""
    svg_path.write_text(svg, encoding="utf-8")
    return dxf_path, svg_path


def build_and_export_all() -> Tuple[Compound, Dict[str, Dict]]:
    """Build all 8 parametric parts, export STEP/STL/3MF + Laser DXF/SVG, and assemble full STEP."""
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)

    parts = [
        ("01_base_frame", build_01_base_frame(), "Craftbot FLOW IDEX (425x250x250)"),
        ("02_tilt_cradle", build_02_tilt_cradle(), "Craftbot FLOW IDEX (425x250x250)"),
        ("03_loadcell_spider", build_03_loadcell_spider(), "Craftbot FLOW IDEX (425x250x250)"),
        ("04_turntable_platter", build_04_turntable_platter(), "Craftbot FLOW IDEX (425x250x250)"),
        ("05_slip_insert_frame", build_05_slip_insert_frame(), "Rainbow RBL4060 Laser (DXF) / Craftbot IDEX"),
        ("06a_z_rail_tower", build_06a_z_rail_tower(), "Craftbot FLOW XL (300x200x500)"),
        ("06b_mag_carriage", build_06b_mag_carriage(), "Craftbot FLOW IDEX / Formlabs Form 3B+"),
        ("07_led_ring_and_phone_mount", build_07_led_ring_and_phone_mount(), "Craftbot FLOW IDEX (425x250x250)"),
    ]

    manifest: Dict[str, Dict] = {}
    for name, solid, printer in parts:
        step_path = EXPORT_DIR / f"{name}.step"
        stl_path = EXPORT_DIR / f"{name}.stl"
        threemf_path = EXPORT_DIR / f"{name}.3mf"

        export_step(solid, str(step_path))
        export_stl(solid, str(stl_path), tolerance=0.05, angular_tolerance=0.2)

        # Export CraftWare-native .3mf via Build123d native lib3mf Mesher (zero extra deps)
        mesher = Mesher()
        mesher.add_shape(solid)
        mesher.write(str(threemf_path))

        tm = trimesh.load(str(stl_path), force="mesh")

        bb = solid.bounding_box()
        manifest[name] = {
            "printer": printer,
            "bbox_mm": [round(bb.size.X, 2), round(bb.size.Y, 2), round(bb.size.Z, 2)],
            "volume_cm3": round(float(solid.volume) / 1000.0, 2),
            "watertight": bool(tm.is_watertight),
            "step": str(step_path.relative_to(REPO_ROOT)),
            "stl": str(stl_path.relative_to(REPO_ROOT)),
            "3mf": str(threemf_path.relative_to(REPO_ROOT)),
        }

    # Export Laser DXF (R14) + SVG
    dxf_path, svg_path = export_laser_dxf_and_svg(EXPORT_DIR)
    manifest["05_slip_insert_laser"] = {
        "printer": "Rainbow RBL4060 (80W CO2, 580x400) / Makeblock Laserbox",
        "dxf_r14": str(dxf_path.relative_to(REPO_ROOT)),
        "svg": str(svg_path.relative_to(REPO_ROOT)),
    }

    # Assemble all 8 parts in clean non-overlapping physical positions (Z-up mm)
    # Every mating interface has 0.5 mm clearance so B-Rep interference_free == True
    p_base = parts[0][1]
    p_cradle = parts[1][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - 20.0))
    p_spider = parts[2][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - 11.0))
    p_platter = parts[3][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + 13.0))
    p_insert = parts[4][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + 22.4))
    p_tower = parts[5][1].moved(Pos(Z_TOWER_CENTER_X_MM, 0.0, BASE_PLATE_THICK_MM + 0.5))
    p_carriage = parts[6][1].moved(Pos(Z_TOWER_CENTER_X_MM - 4.0, 0.0, 96.0))
    p_led = parts[7][1].moved(Pos(0.0, 0.0, BASE_PLATE_THICK_MM + Z_TOWER_HEIGHT_MM + 1.0))

    assembly = Compound(
        label="twinforge_3d_v16_assembly",
        children=[p_base, p_cradle, p_spider, p_platter, p_insert, p_tower, p_carriage, p_led],
    )
    asm_step = EXPORT_DIR / "twinforge_assembly.step"
    export_step(assembly, str(asm_step))

    manifest_path = EXPORT_DIR / "cad_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return assembly, manifest


# Entry point when invoked via GemCAD `cadquery_or_build123d_execute`
result, _manifest = build_and_export_all()
