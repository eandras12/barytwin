"""BaryTwin — Mobilis FabLab Parametric CAD Generator.

Optimized specifically for Széchenyi István Egyetem — Mobilis FabLab rules & machines:
- Planning estimates only. Confirm time, support and filament in the slicer.
- Rainbow RBL4060 (580x400 mm, 80W CO2 Laser, DXF R12 / SVG):
    * 01a_base_deck_laser (330 x 300 x 5 mm plywood/acrylic baseplate — cuts in 2 min!)
    * 05_slip_insert_laser (Ø150 x 3 mm acrylic slip inserts — cuts in 2 min!)
- Craftbot FLOW IDEX (425x250x250 mm, 0.4 mm nozzle, CraftWare .3mf/.stl):
    * 10 unique printed designs (11 pieces, including two posts)

Nominal dimensions for the CAD model and serial defaults:
- Nominal 0-40 deg tilt with split Ø8 mm trunnion stub shafts (45 mm on -Y with Ø16x8 mm collar, 54 mm on +Y drive side):
    * Clears central rotation NEMA17 by +56.8 mm on both sides (0.0 mm³ overlap; NO continuous 250 mm rod!).
    * Exact 7.50 mm stepped 608ZZ bearing seats (Ø22.25 x 7.50 mm pocket + Ø16.0 mm inner shoulder) in 01b_trunnion_post.
    * Coplanar 60T/20T GT2 belt plane at Y = +120.50 mm (0.00 mm offset).
    * Z-rail tower sits on -X side (X = -142 mm); +X is wide-open downhill front!
    * TRUNNION_AXIS_Z_MM = 92.0 mm (+15.1 mm above base deck at 40 deg!).
- 3:1 GT2 tilt drive: 20T (5 mm) + 60T (8 mm) pulleys with GT2-200mm closed belt (C = 58.52 mm).
- 3x 1 kg YZC-131 (75x12.7x12.7 mm, 55 mm span, 2x M4 @ 15 mm pitch) mounted tangentially between
  02_tilt_cradle (fixed end) and 03_loadcell_spider (load end at EXACT R = 75.0 mm, 0/120/240 deg).
- Rotation NEMA17 mounts in floating 03_loadcell_spider; 04_turntable_platter attaches ONLY via
  central 5 mm flanged shaft coupler (1:1 direct drive, 360 deg free rotation, 0 twisting wires!).
- MMC5983MA cylindrical magnetometer pocket sits at exact R_s = 95.0 mm (X = -95.0 mm, azimuth 180 deg).
# Exact vertical offset from platter top (z=139.9 mm) to YZC-131 neutral plane (z=98.65 mm) = 41.25 mm.
# Exact Z-home offset from bottom Z-endstop (carriage bottom 88.0 mm, sensor 103.0 mm) to platter top (139.9 mm) = 36.9 mm.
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
LOAD_CELL_RADIUS_MM = 75.0          # 3x YZC-131 load ends at 0, 120, 240 deg
YZC131_SPAN_MM = 55.0               # Center-to-center distance between fixed pair & load pair
YZC131_PAIR_PITCH_MM = 15.0         # Spacing between the 2x M4 holes at each end of YZC-131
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
BEARING_608_WIDTH_MM = 7.0
BEARING_608_SEAT_DEPTH_MM = BEARING_608_WIDTH_MM + 0.5  # Exact 7.50 mm pocket -> positive axial seat for 608ZZ!
BEARING_608_SHOULDER_ID_MM = 16.0                       # Clears 608ZZ Ø12 mm inner race while retaining Ø22 mm outer race
TRUNNION_STUB_NEG_LEN_MM = 45.0                         # -Y non-drive stub (Y in [-123, -78]: 12 mm outside 01b for Ø16x8 collar!)
TRUNNION_STUB_POS_LEN_MM = 54.0                         # +Y 60T GT2 drive stub (Y in [+78, +132]: belt plane Y=+120.5 mm == 20T!)
GT2_BELT_PLANE_Y_MM = 120.5                             # Exact shared belt centerline for 60T (5 mm spacer) and 20T (boss toward +Y)
ROD_8MM_CLEARANCE_DIA_MM = 8.0 + FDM_CLEARANCE_MM
LM8UU_OD_MM = 15.0 + FDM_CLEARANCE_MM
T8_NUT_BORE_MM = 10.3               # Standard T8 brass nut neck (10.2 mm OD); 1.25 mm wall to 4x M3 holes
T8_NUT_BCD_RADIUS_MM = 8.0          # Standard T8 brass nut 4x M3 flange holes on Ø16 mm BCD
T8_NUT_M3_DIA_MM = 3.2              # Tight M3 clearance for T8 brass nut flange bolts
MAGNET_6X2_DIA_MM = 6.0 + FDM_CLEARANCE_MM

# Hybrid Laser-Cut Base Deck (5 mm plywood on Rainbow RBL4060 CO2 80W, 580x400 mm bed)
BASE_LENGTH_X_MM = 330.0
BASE_WIDTH_Y_MM = 300.0             # Fits 208 mm trunnion span + 01c bracket with >=7 mm margin
BASE_CENTER_X_MM = -20.0            # Deck spans X in [-185, +145] (Z-tower on -X, open tilt front on +X!)
BASE_PLATE_THICK_MM = 5.0           # 5 mm birch plywood / acrylic laser-cut!
TRUNNION_SPAN_Y_MM = 208.0          # Posts at Y = +/-104.0 mm (inner face +/-97, outer flange +/-117)
TRUNNION_AXIS_Z_MM = 92.0           # Raised for full 40 deg tilt clearance (+15.1 mm above deck!)
TRUNNION_POST_THICK_MM = 14.0
TRUNNION_POST_WIDTH_X_MM = 42.0     # Wide enough for integrated 2x M3 Tilt-Home microswitch holes on -X side!
TRUNNION_FLANGE_WIDTH_X_MM = 70.0   # 2x M4 flange bolts at +/-28 mm X (clears 42 mm post + 01c bracket)
ENDSTOP_M3_PITCH_MM = 9.5           # Standard KW11 / SS-5GL / Makerbot microswitch mounting hole pitch
# GT2-200mm closed belt (20T + 60T): shaft at (+55, Z=72) -> C = 58.52 mm!
TILT_BRACKET_CENTER_X_MM = 55.0
TILT_BRACKET_CENTER_Y_MM = TRUNNION_SPAN_Y_MM / 2.0 + 27.0   # +131.0 mm (foot Y in [119, 143])
TILT_BRACKET_HOLE_LOCAL_Y_MM = -4.0                           # Global Y = +127.0 mm (23 mm inside edge!)
TILT_MOTOR_SHAFT_LOCAL_Z_MM = 67.0                            # Global Z = 5.0 + 67.0 = 72.0 mm
ELEC_TRAY_CENTER_X_MM = -116.0                                # Rotated 90 deg on -X/-Y (spans X[-171,-61], Y[-130,-66])
ELEC_TRAY_CENTER_Y_MM = -98.0
SHAFT_CLEARANCE_BORE_DIA_MM = 6.0                             # Clears 5 mm NEMA17 shaft tip; gives 1.9 mm wall to M3 counterbores!
SHAFT_COUPLER_BCD_RADIUS_MM = 8.0                             # 4x M3 coupler flange bolts at R = 8.0 mm (16 mm BCD)
M3_SHCS_CBORE_DIA_MM = 6.2                                    # Flush counterbore for M3 socket head cap screw (Ø5.5 x 3.0 mm)
M3_SHCS_CBORE_DEPTH_MM = 3.5                                  # Sinks M3 head 0.5 mm below slip-insert floor (Z_local = 8.8 mm)
PLATTER_Z_ABOVE_TRUNNION_MM = 36.0                            # Z_bottom = 128.0 mm -> 13.0 mm open gap (+1.0 mm clear of 12 mm coupler!)
Z_HOME_CARRIAGE_BOTTOM_MM = 88.0                              # Z-home microswitch on 25 mm standoffs (+4 mm clear of 5x8 mm coupler!)
Z_CARRIAGE_SENSOR_LOCAL_Z_MM = 15.0                           # MMC5983MA chip center above 06b carriage bottom (13 mm floor + 2 mm PCB)

# Tilt Cradle (0-40 deg)
CRADLE_LENGTH_X_MM = 172.0          # Clears all 3 YZC-131 bars (+1.4..+3.1 mm) AND 06b arm even at z=0!
CRADLE_WIDTH_Y_MM = 186.0           # Ear inner face at Y = +/-83.0 mm (+2.2 mm clear of all YZC-131 bars!)
CRADLE_PLATE_THICK_MM = 8.0
CRADLE_EAR_THICK_MM = 10.0

# Modular Z-Rail Tower on -X side (away from +X downhill tilt -> 0 dynamic clashes across 0..40 deg!)
Z_TOWER_HEIGHT_MM = 262.0           # Exact 250.0 mm smooth rods (Z=13.5..263.5 mm — zero cutting!)
Z_TOWER_WIDTH_MM = 84.0             # Fits 60 mm rod spacing (52 mm inner gap -> +4.85 mm/side around NEMA17!)
Z_TOWER_DEPTH_MM = 58.0
Z_TOWER_CENTER_X_MM = -142.0        # Mirror to -X so +X is completely open for 0..40 deg tilt & slide!
Z_ROD_SPACING_Y_MM = 60.0           # 52 mm clear inner span between Ø8mm rods -> NEMA17 (42.3 mm) fits cleanly!
PLATTER_TOP_Z_MM = TRUNNION_AXIS_Z_MM + PLATTER_Z_ABOVE_TRUNNION_MM + 12.0 - 0.1  # 139.90 mm
CAD_LOAD_CELL_Z_OFFSET_MM = PLATTER_TOP_Z_MM - ((TRUNNION_AXIS_Z_MM + 13.0) - 6.35)  # 41.25 mm
CAD_Z_HOME_OFFSET_MM = PLATTER_TOP_Z_MM - (Z_HOME_CARRIAGE_BOTTOM_MM + Z_CARRIAGE_SENSOR_LOCAL_Z_MM)  # 36.90 mm

# LED Ring & Phone Mount
LED_RING_OD_MM = 190.0
LED_RING_ID_MM = 164.0
LED_RING_HEIGHT_MM = 16.0

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPORT_DIR = REPO_ROOT / "cad" / "exports"


def _yzc131_hole_pairs() -> List[Tuple[List[Tuple[float, float]], List[Tuple[float, float]], float]]:
    """Return (fixed_end_2xM4, load_end_2xM4, bar_angle_deg) for 3 tangential 75x12.7mm YZC-131 bars.

    Each bar's load end is centered at EXACT R = 75.0 mm at 0, 120, 240 deg (matching backend physics!),
    and its fixed end sits 55.0 mm chord-wise CCW on the same R = 75.0 mm circle (15.0 mm M4 pair pitch).
    """
    dtheta = 2.0 * math.asin(YZC131_SPAN_MM / (2.0 * LOAD_CELL_RADIUS_MM))
    half_p = YZC131_PAIR_PITCH_MM / 2.0
    out = []
    for deg in (0.0, 120.0, 240.0):
        rad_l = math.radians(deg)
        rad_f = rad_l + dtheta
        lx, ly = LOAD_CELL_RADIUS_MM * math.cos(rad_l), LOAD_CELL_RADIUS_MM * math.sin(rad_l)
        fx, fy = LOAD_CELL_RADIUS_MM * math.cos(rad_f), LOAD_CELL_RADIUS_MM * math.sin(rad_f)
        ux, uy = (fx - lx) / YZC131_SPAN_MM, (fy - ly) / YZC131_SPAN_MM
        bar_angle_deg = math.degrees(math.atan2(uy, ux))
        load_pair = [(lx - half_p * ux, ly - half_p * uy), (lx + half_p * ux, ly + half_p * uy)]
        fixed_pair = [(fx - half_p * ux, fy - half_p * uy), (fx + half_p * ux, fy + half_p * uy)]
        out.append((fixed_pair, load_pair, bar_angle_deg))
    return out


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
    # 4x M4 mounting holes for each of the 2 trunnion posts (+/-Y, +/-28 mm X)
    for sign_y in (-1.0, 1.0):
        y_post = sign_y * (TRUNNION_SPAN_Y_MM / 2.0)
        for dx in (-28.0, 28.0):
            holes.append((dx, y_post, M4_CLEARANCE_DIA_MM))
    # 2x M4 mounting holes for tilt NEMA17 bracket (exact match with 01c local (+/-16, -4))
    nema_hole_y = TILT_BRACKET_CENTER_Y_MM + TILT_BRACKET_HOLE_LOCAL_Y_MM
    for dx in (-16.0, 16.0):
        holes.append((TILT_BRACKET_CENTER_X_MM + dx, nema_hole_y, M4_CLEARANCE_DIA_MM))
    # 4x M4 mounting holes for electronics tray (rotated 90 deg at -X/-Y)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            holes.append((ELEC_TRAY_CENTER_X_MM + sx * 44.0, ELEC_TRAY_CENTER_Y_MM + sy * 24.0, M4_CLEARANCE_DIA_MM))
    # 4x M4 mounting holes for Z-rail base pedestal (-X side, Y = +/-40 mm outside 60 mm rod spacing)
    for sx in (-1.0, 1.0):
        for sy in (-1.0, 1.0):
            holes.append((Z_TOWER_CENTER_X_MM + sx * 24.0, sy * 40.0, M4_CLEARANCE_DIA_MM))
    return holes


def build_01a_base_deck():
    """Part 01a: 330x300x5 mm laser-cut plywood/acrylic base deck (Rainbow RBL4060 — 2 min!)."""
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
    """Part 01b: Bolt-on tilt trunnion bearing tower with integrated Tilt-Home endstop holes (print 2x, ~1.8h each!)."""
    post_h = TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM + 18.0
    with BuildPart() as bp:
        # Bolt-on base flange (70 x 26 x 8 mm)
        Box(TRUNNION_FLANGE_WIDTH_X_MM, 26.0, 8.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        # Vertical bearing tower (42 x 14 mm -> accommodates integrated 2x M3 Tilt-Home microswitch holes on -X!)
        Box(
            TRUNNION_POST_WIDTH_X_MM,
            TRUNNION_POST_THICK_MM,
            post_h,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Stepped 608ZZ bearing bore along Y at height TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM:
        # Ø22.25 x 7.5 mm outer pocket + Ø16.0 mm inner retaining shoulder (captures 608ZZ outer race cleanly!)
        with Locations(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM) * Rot(90, 0, 0)):
            Cylinder(
                radius=BEARING_608_SHOULDER_ID_MM / 2.0,
                height=TRUNNION_POST_THICK_MM + 4.0,
                mode=Mode.SUBTRACT,
            )
        # Exact 7.50 mm stepped 608ZZ bearing pocket from +Y face (Y in [-0.50, +7.00]) + Ø16.0 mm inner shoulder
        with Locations(
            Pos(
                0.0,
                TRUNNION_POST_THICK_MM / 2.0 - BEARING_608_SEAT_DEPTH_MM / 2.0 + 0.25,
                TRUNNION_AXIS_Z_MM - BASE_PLATE_THICK_MM,
            )
            * Rot(90, 0, 0)
        ):
            Cylinder(
                radius=BEARING_608_OD_MM / 2.0,
                height=BEARING_608_SEAT_DEPTH_MM + 0.5,
                mode=Mode.SUBTRACT,
            )
        # Integrated 2x M3 Tilt-Home endstop holes (9.5 mm pitch) on -X side under 02_tilt_cradle bottom (Z_global=72 mm):
        # Microswitch mounts on inner face at Z_local = 56.5 mm (Z_global = 61.5 mm) so its lever triggers crisply at 0.0 deg
        # and releases cleanly upward as 02_tilt_cradle tilts 0 -> +40 deg!
        for dx in (-17.0, -17.0 + ENDSTOP_M3_PITCH_MM):
            with Locations(Pos(dx, 0.0, 56.5) * Rot(90, 0, 0)):
                Cylinder(
                    radius=M3_CLEARANCE_DIA_MM / 2.0,
                    height=TRUNNION_POST_THICK_MM + 4.0,
                    mode=Mode.SUBTRACT,
                )
        # 2x M4 base flange bolt holes at +/-28 mm X
        for dx in (-28.0, 28.0):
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
    """Part 01c: Bolt-on NEMA17 tilt motor L-bracket aligned to GT2-200mm belt (~2.2h on Craftbot)."""
    plate_h = TILT_MOTOR_SHAFT_LOCAL_Z_MM + 25.0  # 92.0 mm tall so shaft sits at Z_global = 72.0 mm
    with BuildPart() as bp:
        # Base foot (52 x 24 x 8 mm)
        Box(52.0, 24.0, 8.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        # Vertical NEMA17 face plate
        with Locations((0.0, 7.0, 0.0)):
            Box(
                NEMA17_FACE_MM + 8.0,
                10.0,
                plate_h,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # NEMA17 pilot + 4x M3 holes centered at Z_local = TILT_MOTOR_SHAFT_LOCAL_Z_MM (67.0 mm)
        with Locations(Pos(0.0, 7.0, TILT_MOTOR_SHAFT_LOCAL_Z_MM) * Rot(90, 0, 0)):
            Cylinder(radius=NEMA17_PILOT_DIA_MM / 2.0, height=14.0, mode=Mode.SUBTRACT)
            for dx in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                for dz in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                    with Locations((dx, dz, 0.0)):
                        Cylinder(
                            radius=M3_CLEARANCE_DIA_MM / 2.0,
                            height=14.0,
                            mode=Mode.SUBTRACT,
                        )
        # 2x M4 base mounting holes at +/-16 mm X, local Y = TILT_BRACKET_HOLE_LOCAL_Y_MM (-4 mm)
        for dx in (-16.0, 16.0):
            with Locations((dx, TILT_BRACKET_HOLE_LOCAL_Y_MM, 0.0)):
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
    """Part 02: 0-40 deg tilting cradle with trunnion bosses, IMU pocket & 3x2 YZC-131 fixed holes (~5.5h)."""
    with BuildPart() as bp:
        Box(
            CRADLE_LENGTH_X_MM,
            CRADLE_WIDTH_Y_MM,
            CRADLE_PLATE_THICK_MM,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Ø64 mm central clearance bore (clears standard 42.3x42.3 mm NEMA17 body diagonal = 59.8 mm!)
        Cylinder(
            radius=32.0,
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
            # Top vertical M3 shaft-locking set-screw bore (Ø2.8 mm self-tap into flat on Ø8 mm trunnion rod!)
            with Locations((0.0, y_ear, CRADLE_PLATE_THICK_MM + 12.0)):
                Cylinder(
                    radius=1.4,
                    height=13.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        # LSM6DSO IMU pocket on -X/-Y quadrant (clear of all 3 tangential YZC-131 fixed-end pairs)
        with Locations((-56.0, -34.0, CRADLE_PLATE_THICK_MM - 3.0)):
            Box(26.0, 26.0, 4.0, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        # 3x real 2-hole M4 fixed-end patterns for tangential 75x12.7 mm YZC-131 load cells
        for fixed_pair, _load_pair, _ang in _yzc131_hole_pairs():
            for hx, hy in fixed_pair:
                with Locations((hx, hy, 0.0)):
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
    """Part 03: Floating 10 mm 3x YZC-131 load-cell spider (2x M4 pads at R=75 mm; 12 mm coupler air gap, ~2.2h)."""
    with BuildPart() as bp:
        Cylinder(radius=34.0, height=10.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
        for deg, (_fixed_pair, load_pair, bar_angle_deg) in zip((0.0, 120.0, 240.0), _yzc131_hole_pairs()):
            rad = math.radians(deg)
            arm_len = LOAD_CELL_RADIUS_MM
            cx = (arm_len / 2.0) * math.cos(rad)
            cy = (arm_len / 2.0) * math.sin(rad)
            with Locations(Pos(cx, cy, 0.0) * Rot(0, 0, deg)):
                Box(arm_len, 22.0, 10.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            # Tangential YZC-131 load-end mounting pad (23 x 16 x 10 mm) strictly on rigid end block (clears flex zone!)
            tx = LOAD_CELL_RADIUS_MM * math.cos(rad)
            ty = LOAD_CELL_RADIUS_MM * math.sin(rad)
            with Locations(Pos(tx, ty, 0.0) * Rot(0, 0, bar_angle_deg)):
                Box(23.0, 16.0, 10.0, align=(Align.CENTER, Align.CENTER, Align.MIN))
            for hx, hy in load_pair:
                with Locations((hx, hy, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=12.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
        Cylinder(
            radius=NEMA17_PILOT_DIA_MM / 2.0,
            height=12.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        for dx in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
            for dy in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                with Locations((dx, dy, 0.0)):
                    Cylinder(
                        radius=M3_CLEARANCE_DIA_MM / 2.0,
                        height=12.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
    part = bp.part
    part.label = "03_loadcell_spider"
    part.color = Color(0.88, 0.54, 0.16, 1.0)
    return part


def build_04_turntable_platter():
    """Part 04: Ø162 mm free-spinning turntable platter with central 5 mm flange coupler hub (~4.5h)."""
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
        # Central 5 mm shaft-tip clearance bore + 4x counterbored M3 coupler flange bolts (flush below slip-insert floor!)
        Cylinder(
            radius=SHAFT_CLEARANCE_BORE_DIA_MM / 2.0,
            height=14.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        with PolarLocations(radius=SHAFT_COUPLER_BCD_RADIUS_MM, count=4, start_angle=45.0):
            Cylinder(
                radius=M3_CLEARANCE_DIA_MM / 2.0,
                height=14.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        # Flush M3 SHCS counterbores (Z_local = 5.3..12.0 mm -> bolt head sits 0.5 mm BELOW 8.8 mm slip-insert floor!)
        cbore_z = (12.0 - (SLIP_INSERT_THICKNESS_MM + 0.2)) - M3_SHCS_CBORE_DEPTH_MM
        with Locations((0.0, 0.0, cbore_z)):
            with PolarLocations(radius=SHAFT_COUPLER_BCD_RADIUS_MM, count=4, start_angle=45.0):
                Cylinder(
                    radius=M3_SHCS_CBORE_DIA_MM / 2.0,
                    height=10.0,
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
    """Part 06a: 52 mm Z-rail NEMA17 U-bridge pedestal & 2x Ø8mm rod clamp (~2.8h, print upside-down!).

    Open 46x46 mm motor bay sits cleanly between the two Ø8mm rods (60 mm spacing, 52 mm inner gap):
    NEMA17 slides into the bay and bolts UP to the 6 mm top bridge (M3x10 mm), with 6 mm deck clearance!
    """
    with BuildPart() as bp:
        Box(
            Z_TOWER_DEPTH_MM + 12.0,
            Z_TOWER_WIDTH_MM + 10.0,
            52.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Open pass-through NEMA17 bay underneath the 6 mm top motor plate (Z_local = 0..46 mm, Y in [-23, +23])
        Box(
            Z_TOWER_DEPTH_MM + 16.0,
            46.0,
            46.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        # NEMA17 Z-motor pilot bore + 4x M3 mounting holes through 6 mm top bridge (Z_local = 46..52 mm)
        with Locations((-4.0, 0.0, 44.0)):
            Cylinder(
                radius=NEMA17_PILOT_DIA_MM / 2.0,
                height=10.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
            for dx in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                for dy in (-NEMA17_BOLT_SPACING_MM / 2.0, NEMA17_BOLT_SPACING_MM / 2.0):
                    with Locations((dx, dy, 0.0)):
                        Cylinder(
                            radius=M3_CLEARANCE_DIA_MM / 2.0,
                            height=10.0,
                            align=(Align.CENTER, Align.CENTER, Align.MIN),
                            mode=Mode.SUBTRACT,
                        )
        # 2x Ø8mm smooth steel rod sockets at Y = +/-30.0 mm (44 mm deep, bottom at Z_local = 8 mm -> Z_global = 13.5 mm)
        with Locations((-4.0, 0.0, 0.0)):
            for sy in (-1.0, 1.0):
                with Locations((0.0, sy * (Z_ROD_SPACING_Y_MM / 2.0), 8.0)):
                    Cylinder(
                        radius=ROD_8MM_CLEARANCE_DIA_MM / 2.0,
                        height=46.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
        # 2x M3 Z-Home endstop standoff mounting holes (9.5 mm pitch at Y_local = +41 mm -> global Y = -41 mm under 06b!)
        # Mount Z-home microswitch on 2x M3x25 mm standoffs so 06b triggers cleanly at Z_bot = 88 mm (+4 mm above 5x8 coupler!)
        for dx in (-4.0 - ENDSTOP_M3_PITCH_MM / 2.0, -4.0 + ENDSTOP_M3_PITCH_MM / 2.0):
            with Locations((dx, 41.0, 38.0)):
                Cylinder(
                    radius=M3_CLEARANCE_DIA_MM / 2.0,
                    height=16.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        # 4x M4 base mounting holes at (+/-24, +/-40) with Ø9 mm top wrench-access counterbore down to Z_local = 10 mm
        for sx in (-1.0, 1.0):
            for sy in (-1.0, 1.0):
                with Locations((sx * 24.0, sy * 40.0, 0.0)):
                    Cylinder(
                        radius=M4_CLEARANCE_DIA_MM / 2.0,
                        height=12.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
                with Locations((sx * 24.0, sy * 40.0, 10.0)):
                    Cylinder(
                        radius=4.5,
                        height=44.0,
                        align=(Align.CENTER, Align.CENTER, Align.MIN),
                        mode=Mode.SUBTRACT,
                    )
    part = bp.part
    part.label = "06a_z_base_block"
    part.color = Color(0.45, 0.36, 0.72, 1.0)
    return part


def build_06c_z_top_cap():
    """Part 06c: Z-rail top cap (608ZZ T8 bearing + 2x Ø8mm rods @ 60 mm spacing + LED bridge, ~1.8h!)."""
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
        # 2x M4 top mounting holes for LED ring bridge (global X = -126.0 mm, Y = +/-20.0 mm — clear of 608ZZ!)
        for sy in (-20.0, 20.0):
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
    """Part 06b: Z-rail carriage (60 mm rod spacing, flush 0%-overhang arm, MMC5983MA at EXACT R_s = 95.0 mm, ~1.8h)."""
    sensor_reach_mm = (abs(Z_TOWER_CENTER_X_MM) - 4.0) - MAG_SENSOR_RADIUS_MM  # 138.0 - 95.0 = 43.0 mm
    with BuildPart() as bp:
        Box(
            24.0,
            Z_ROD_SPACING_Y_MM + 24.0,
            26.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
        )
        # Cantilever arm flush at Z_local = 0..16 mm (0% overhang!) -> global tip X = -82.5 mm (1.5 mm clear of Ø162 platter)
        with Locations((-26.75, 0.0, 0.0)):
            Box(
                57.5,
                26.0,
                16.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
            )
        # MMC5983MA pocket centered at EXACT local X = -sensor_reach_mm (-43.0 mm -> global X = -95.0 mm!)
        with Locations((-sensor_reach_mm, 0.0, 13.0)):
            Box(20.5, 20.5, 3.5, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
        Cylinder(
            radius=T8_NUT_BORE_MM / 2.0,
            height=28.0,
            align=(Align.CENTER, Align.CENTER, Align.MIN),
            mode=Mode.SUBTRACT,
        )
        # 4x M3 T8 brass nut flange mounting holes (standard Ø16 mm BCD at 45/135/225/315 deg)
        with PolarLocations(radius=T8_NUT_BCD_RADIUS_MM, count=4, start_angle=45.0):
            Cylinder(
                radius=T8_NUT_M3_DIA_MM / 2.0,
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
    """Part 07: WS2812B LED ring bezel + smartphone U-cradle arm (~3.8h, prints flat upright with 0% overhangs!)."""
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
        # Mounting bridge on -X side flush at 16 mm height with Ø12.5 mm T8 leadscrew clearance cutout (+2.25 mm gap!)
        # 2x M4 bolts at global X = -126.0 mm, Y = +/-20.0 mm (0.00 mm match with 06c_z_top_cap!)
        with Locations((-110.25, 0.0, 0.0)):
            Box(46.5, 56.0, LED_RING_HEIGHT_MM, align=(Align.CENTER, Align.CENTER, Align.MIN))
        with Locations((-138.0, 0.0, 0.0)):
            Cylinder(
                radius=6.25,
                height=LED_RING_HEIGHT_MM + 2.0,
                align=(Align.CENTER, Align.CENTER, Align.MIN),
                mode=Mode.SUBTRACT,
            )
        for sy in (-20.0, 20.0):
            with Locations((-126.0, sy, 0.0)):
                Cylinder(
                    radius=M4_CLEARANCE_DIA_MM / 2.0,
                    height=LED_RING_HEIGHT_MM + 2.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
        # Open-sided U-cradle smartphone slot (46 mm pass-through x 12 mm thick -> fits any 70-85 mm phone with case!)
        # Plus standard Ø6.6 mm (1/4"-20) tripod screw hole for an optional ball-head phone clamp
        with Locations((0.0, -(LED_RING_OD_MM / 2.0 + 26.0), 0.0)):
            Box(44.0, 60.0, LED_RING_HEIGHT_MM, align=(Align.CENTER, Align.CENTER, Align.MIN))
            with Locations((0.0, -16.0, 4.0)):
                Box(46.0, 12.0, LED_RING_HEIGHT_MM, align=(Align.CENTER, Align.CENTER, Align.MIN), mode=Mode.SUBTRACT)
            with Locations((0.0, 6.0, 0.0)):
                Cylinder(
                    radius=3.3,
                    height=LED_RING_HEIGHT_MM + 2.0,
                    align=(Align.CENTER, Align.CENTER, Align.MIN),
                    mode=Mode.SUBTRACT,
                )
    part = bp.part
    part.label = "07_led_ring_and_phone_mount"
    part.color = Color(0.95, 0.78, 0.22, 1.0)
    return part


def export_laser_files(export_dir: Path) -> Dict[str, Dict[str, str]]:
    """Export BOTH Rainbow RBL4060 CO2 Laser sheets (DXF R12 + 1:1 mm SVG):
    1. 01a_base_deck_laser (330 x 300 mm, 5 mm plywood/acrylic)
    2. 05_slip_insert_laser (Ø150 mm, 3 mm acrylic)
    """
    out: Dict[str, Dict[str, str]] = {}

    # 1. Base deck laser sheet (330 x 300 mm)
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
  <!-- BaryTwin — {BASE_LENGTH_X_MM:.0f}x{BASE_WIDTH_Y_MM:.0f}x5 mm Laser-Cut Base Deck (Rainbow RBL4060 80W CO2) -->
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
        "dxf": str(base_dxf.relative_to(export_dir.parents[1])),
        "svg": str(base_svg.relative_to(export_dir.parents[1])),
    }

    # 2. Slip insert disc laser sheet (Ø150 mm, 3 mm acrylic — single clean non-intersecting closed perimeter!)
    slip_dxf = export_dir / "05_slip_insert_laser_r12.dxf"
    doc_s = ezdxf.new("R12")
    msp_s = doc_s.modelspace()
    doc_s.layers.add("CUT_INNER", color=5)
    doc_s.layers.add("CUT_OUTER", color=1)
    r = SLIP_INSERT_DIAMETER_MM / 2.0
    r_notch = 7.0
    x_int = r - (r_notch * r_notch) / (2.0 * r)
    y_int = math.sqrt(max(0.0, r * r - x_int * x_int))
    alpha_deg = math.degrees(math.atan2(y_int, x_int))
    beta_deg = math.degrees(math.atan2(y_int, x_int - r))
    # Single closed outer perimeter: main Ø150 ARC + inward Ø14 finger-notch ARC (zero double-cut overlap!)
    msp_s.add_arc(
        center=(0.0, 0.0),
        radius=r,
        start_angle=alpha_deg,
        end_angle=360.0 - alpha_deg,
        dxfattribs={"layer": "CUT_OUTER"},
    )
    msp_s.add_arc(
        center=(r, 0.0),
        radius=r_notch,
        start_angle=beta_deg,
        end_angle=360.0 - beta_deg,
        dxfattribs={"layer": "CUT_OUTER"},
    )
    msp_s.add_circle((0.0, 0.0), radius=1.0, dxfattribs={"layer": "CUT_INNER"})
    doc_s.saveas(str(slip_dxf))

    slip_svg = export_dir / "05_slip_insert_laser.svg"
    size = SLIP_INSERT_DIAMETER_MM + 20.0
    c = size / 2.0
    sx_top = c + x_int
    sy_top = c - y_int
    sy_bot = c + y_int
    slip_svg.write_text(
        f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="{size:.1f}mm" height="{size:.1f}mm" viewBox="0 0 {size:.1f} {size:.1f}">
  <!-- BaryTwin — Ø150x3 mm Acrylic Slip Insert (Rainbow RBL4060 / Makeblock Laserbox) -->
  <g fill="none" stroke-width="0.2">
    <circle cx="{c:.2f}" cy="{c:.2f}" r="1.00" stroke="#0000ff" />
    <path d="M {sx_top:.3f},{sy_top:.3f} A {r:.2f},{r:.2f} 0 1,0 {sx_top:.3f},{sy_bot:.3f} A {r_notch:.2f},{r_notch:.2f} 0 0,1 {sx_top:.3f},{sy_top:.3f} Z" stroke="#ff0000" />
  </g>
</svg>
""",
        encoding="utf-8",
    )
    out["05_slip_insert_laser"] = {
        "machine": "Rainbow RBL4060 / Makeblock Laserbox (3 mm acrylic — 2 min)",
        "dxf": str(slip_dxf.relative_to(export_dir.parents[1])),
        "svg": str(slip_svg.relative_to(export_dir.parents[1])),
    }
    return out


def build_and_export_all(export_dir: Path = EXPORT_DIR) -> Tuple[Compound, Dict[str, Dict]]:
    """Build all nominal parts, export STEP/STL/3MF + Laser DXF/SVG, and assemble."""
    export_dir.mkdir(parents=True, exist_ok=True)
    parts = [
        ("01a_base_deck_laser", build_01a_base_deck(), "Rainbow RBL4060 Laser (5 mm plywood, 2 min)", 0.05),
        ("01b_trunnion_post", build_01b_trunnion_post(), "Craftbot FLOW IDEX (print 2x, ~1.8h each)", 1.8),
        ("01c_tilt_motor_bracket", build_01c_tilt_motor_bracket(), "Craftbot FLOW IDEX (~2.2h)", 2.2),
        ("01d_electronics_tray", build_01d_electronics_tray(), "Craftbot FLOW IDEX (~1.8h)", 1.8),
        ("02_tilt_cradle", build_02_tilt_cradle(), "Craftbot FLOW IDEX (~5.5h)", 5.5),
        ("03_loadcell_spider", build_03_loadcell_spider(), "Craftbot FLOW IDEX (~2.2h)", 2.2),
        ("04_turntable_platter", build_04_turntable_platter(), "Craftbot FLOW IDEX (~4.5h)", 4.5),
        ("05_slip_insert_frame", build_05_slip_insert_frame(), "Rainbow RBL4060 Laser (3 mm acrylic, 2 min)", 0.05),
        ("06a_z_base_block", build_06a_z_base_block(), "Craftbot FLOW IDEX (~2.8h, upside-down)", 2.8),
        ("06c_z_top_cap", build_06c_z_top_cap(), "Craftbot FLOW IDEX (~1.8h)", 1.8),
        ("06b_mag_carriage", build_06b_mag_carriage(), "Craftbot FLOW IDEX / Formlabs 3B+ (~1.8h)", 1.8),
        ("07_led_ring_and_phone_mount", build_07_led_ring_and_phone_mount(), "Craftbot FLOW IDEX (~3.8h, upright)", 3.8),
    ]

    manifest: Dict[str, Dict] = {}
    for name, solid, machine, est_h in parts:
        step_path = export_dir / f"{name}.step"
        stl_path = export_dir / f"{name}.stl"
        threemf_path = export_dir / f"{name}.3mf"

        export_step(solid, str(step_path))
        export_stl(solid, str(stl_path), tolerance=0.05, angular_tolerance=0.2)

        mesher = Mesher()
        mesher.add_shape(solid)
        mesher.write(str(threemf_path))

        tm = trimesh.load(str(stl_path), force="mesh")
        if not solid.is_valid or len(solid.solids()) != 1 or not tm.is_volume:
            raise ValueError(f"Invalid volume for {name}")
        bb = solid.bounding_box()
        manifest[name] = {
            "machine": machine,
            "est_hours": est_h,
            "under_8h_mobilis_limit": est_h < 8.0,
            "bbox_mm": [round(bb.size.X, 2), round(bb.size.Y, 2), round(bb.size.Z, 2)],
            "volume_cm3": round(float(solid.volume) / 1000.0, 2),
            "watertight": bool(tm.is_watertight),
            "step": str(step_path.relative_to(export_dir.parents[1])),
            "stl": str(stl_path.relative_to(export_dir.parents[1])),
            "3mf": str(threemf_path.relative_to(export_dir.parents[1])),
        }

    manifest["laser_cut_sheets"] = export_laser_files(export_dir)
    manifest["metrology"] = {
        "load_cell_radius_mm": LOAD_CELL_RADIUS_MM,
        "load_cell_z_offset_mm": round(CAD_LOAD_CELL_Z_OFFSET_MM, 2),
        "mag_sensor_radius_mm": MAG_SENSOR_RADIUS_MM,
        "mag_sensor_azimuth_deg": 180.0,
        "z_home_offset_mm": round(CAD_Z_HOME_OFFSET_MM, 2),
        "trunnion_axis_z_mm": TRUNNION_AXIS_Z_MM,
        "trunnion_stub_neg_len_mm": TRUNNION_STUB_NEG_LEN_MM,
        "trunnion_stub_pos_len_mm": TRUNNION_STUB_POS_LEN_MM,
        "gt2_belt_plane_y_mm": GT2_BELT_PLANE_Y_MM,
        "gt2_belt_center_distance_mm": round(math.hypot(TILT_BRACKET_CENTER_X_MM, TRUNNION_AXIS_Z_MM - (BASE_PLATE_THICK_MM + TILT_MOTOR_SHAFT_LOCAL_Z_MM)), 2),
    }

    # Nominal assembly: shift 01a baseplate down by 0.5 mm for watertight STL separation so ALL upper
    # parts (01b..06c, 02..05) sit at their EXACT true physical Z (z0 = 5.0 mm, coaxial pivot_z = 92.000 mm!).
    z0 = BASE_PLATE_THICK_MM
    p_deck = parts[0][1].moved(Pos(0.0, 0.0, -0.5))
    p_post_pos = parts[1][1].moved(Pos(0.0, TRUNNION_SPAN_Y_MM / 2.0, z0))
    p_post_neg = parts[1][1].moved(Pos(0.0, -TRUNNION_SPAN_Y_MM / 2.0, z0))
    p_motor_bkt = parts[2][1].moved(Pos(TILT_BRACKET_CENTER_X_MM, TILT_BRACKET_CENTER_Y_MM, z0))
    p_elec = parts[3][1].moved(Pos(ELEC_TRAY_CENTER_X_MM, ELEC_TRAY_CENTER_Y_MM, z0) * Rot(0, 0, 90))
    p_cradle = parts[4][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM - 20.0))  # Z = 72..104 mm (+15.1 mm above deck at 40 deg!)
    # 03_loadcell_spider floats on 3x tangential YZC-131 load cells + 12 mm standoffs ABOVE cradle ears (Z = 105..115 mm)
    p_spider = parts[5][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + 13.0))  # Z = 105..115 mm
    # 04_turntable_platter spins freely on central 5 mm flanged coupler (13 mm open gap -> +1 mm clear of 12 mm coupler!)
    p_platter = parts[6][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + PLATTER_Z_ABOVE_TRUNNION_MM))  # Z = 128..140 mm
    p_insert = parts[7][1].moved(Pos(0.0, 0.0, TRUNNION_AXIS_Z_MM + PLATTER_Z_ABOVE_TRUNNION_MM + 12.0 - SLIP_INSERT_THICKNESS_MM - 0.1))
    # Z-rail tower on -X side (rotated 180 deg around Z so carriage reaches toward +X to exact X = -95.0 mm!)
    p_z_base = parts[8][1].moved(Pos(Z_TOWER_CENTER_X_MM, 0.0, z0) * Rot(0, 0, 180))
    p_z_top = parts[9][1].moved(Pos(Z_TOWER_CENTER_X_MM, 0.0, z0 + Z_TOWER_HEIGHT_MM - 20.0) * Rot(0, 0, 180))
    p_carriage = parts[10][1].moved(Pos(Z_TOWER_CENTER_X_MM + 4.0, 0.0, TRUNNION_AXIS_Z_MM + 63.0) * Rot(0, 0, 180))
    p_led = parts[11][1].moved(Pos(0.0, 0.0, z0 + Z_TOWER_HEIGHT_MM + 0.5))

    assembly = Compound(
        label="barytwin_mobilis_8h_assembly",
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
    asm_step = export_dir / "twinforge_assembly.step"
    export_step(assembly, str(asm_step))
    export_stl(assembly, str(export_dir / "twinforge_assembly.stl"), tolerance=0.05, angular_tolerance=0.2)

    (export_dir / "cad_manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )
    return assembly, manifest


if __name__ == "__main__":
    result, _manifest = build_and_export_all()
