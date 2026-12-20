# TwinForge 3D — FabLab Print, Laser & Assembly Guide (V1.6)

All CAD exports live in `cad/exports/` and are generated parametrically from `cad/build_twinforge_cad.py` (Build123d + OpenCASCADE + ezdxf). Every 3D solid is **100% watertight**, **B-Rep valid (8/8)**, and **interference-free (0 collisions)**.

---

## 1. FabLab Machine Assignment & Print Table

| Part File (`.3mf` / `.stl` / `.step`) | Dimensions (mm) | Vol (cm³) | Target FabLab Machine | Material & Orientation | Supports |
| :--- | :---: | :---: | :--- | :--- | :---: |
| `01_base_frame` | `330 × 236 × 70` | `780` | **Craftbot FLOW IDEX** (`425×250×250`) | PETG, flat on bottom deck | None (or tree under trunnion bore) |
| `02_tilt_cradle` | `176 × 166 × 32` | `226` | **Craftbot FLOW IDEX** (`425×250×250`) | PETG, flat on bottom face | None |
| `03_loadcell_spider` | `140 × 162 × 18` | `104` | **Craftbot FLOW IDEX** (`425×250×250`) | PETG (4 walls, 35% gyroid for stiffness!) | None |
| `04_turntable_platter` | `162 × 162 × 12` | `189` | **Craftbot FLOW IDEX** (`425×250×250`) | PETG/PLA, top face up | None |
| `05_slip_insert_frame` | `150 × 150 × 3` | `53` | **Rainbow RBL4060 CO2 80W** (`05_slip_insert_laser_r12.dxf`) | **3 mm clear/matte Acrylic** (or print `.3mf` on Craftbot) | N/A (laser cut!) |
| `06a_z_rail_tower` | `66 × 80 × 220` | `343` | **Craftbot FLOW XL** (`300×200×500`) | PETG, upright (prints in **ONE piece**!) | Tree/PVA under top cap |
| `06b_mag_carriage` | `71 × 58 × 26` | `41` | **Craftbot FLOW IDEX** (or **Formlabs Form 3B+** SLA) | PETG (with PVA support under cantilever) or Tough Resin | Yes (cantilever arm) |
| `07_led_ring_and_phone_mount` | `190 × 246 × 16` | `146` | **Craftbot FLOW IDEX** (`425×250×250`) | PETG/PLA, **flip upside-down** (top face on bed) | Minimal / None when flipped |

---

## 2. CraftWare Slicing Settings (Craftbot FLOW IDEX & FLOW XL)
- **Nozzle:** `0.4 mm`
- **Filament:** `1.75 mm` **PETG** (recommended for thermal stability near NEMA17 steppers and structural rigidity of the load-cell spider)
- **Layer Height:** `0.20 mm` (`0.15 mm` for `06b_mag_carriage`)
- **Walls / Perimeters:** `3` (`4` for `03_loadcell_spider` and `01_base_frame`)
- **Top / Bottom Layers:** `5`
- **Infill:** `25%` Gyroid (`35%` for `03_loadcell_spider` and `02_tilt_cradle`)
- **Clearance Built-In:** `0.25 mm` radial clearance on all M3/M4 holes, `608ZZ` bearings, `8 mm` rods, `LM8UU` bearings, and slip-insert pocket.
- **Input Format:** Load the `.3mf` (or `.stl`) files directly into **CraftWare**.

---

## 3. Rainbow RBL4060 / Makeblock Laserbox Guide (Slip Inserts)
- **File:** `cad/exports/05_slip_insert_laser_r12.dxf` (or `05_slip_insert_laser.svg`)
- **Layers:**
  - `CUT_INNER` (Blue): Center registration pinhole (`Ø2 mm`) + perimeter finger-lift notch (`R7 mm`) — cut **first**.
  - `CUT_OUTER` (Red): Outer `Ø150.0 mm` disc — cut **second**.
- **Recommended Surfaces (cut 3 discs):**
  1. `3 mm` Cast Acrylic (low friction baseline)
  2. `3 mm` Acrylic/Plywood backing + glued `1 mm` Silicone Robot-Finger sheet
  3. `3 mm` Acrylic/Plywood backing + Fabric sheet (hemmed neatly with the FabLab **Brother BQ25**!)

---

## 4. Mechanical Fasteners & Bearings BOM
- `3×` **608ZZ** ball bearings (2× tilt trunnion posts + 1× Z-tower top T8 bearing)
- `2×` **LM8UU** linear bearings (`Ø15 mm` OD, press-fit into `06b_mag_carriage`)
- `2×` `Ø8 mm × 210 mm` smooth steel linear rods + `1×` `T8 × 210 mm` leadscrew & brass nut
- `1×` `Ø8 mm × 200 mm` tilt trunnion shaft
- `6×` `Ø6 × 2 mm` neodymium disc magnets (glue into `04_turntable_platter` pockets using Bosch PKP18E hot glue / CA glue — note: keep magnets > 50 mm away from MMC5983MA or run magnetic `TARE` after installation)
- `12×` M3×10 mm bolts (NEMA17 steppers + IMU + endstops)
- `16×` M4×16 mm bolts + nuts (load cells, Z-tower base, LED ring bridge, rubber feet)

---

## 5. Step-by-Step Assembly
1. **Base & Tilt Axis:** Press `2× 608ZZ` bearings into `01_base_frame` trunnion posts. Mount the tilt NEMA17 stepper on the outer `+Y` bracket, seat the ESP32-S3-DevKitC + 3× TMC2209 drivers into the `-X` bay, and bolt the Tilt Home endstop onto the `-X` boss.
2. **Tilt Cradle & IMU:** Insert `02_tilt_cradle` between the trunnion posts and slide the `Ø8 mm` shaft through both bearings. Mount the **LSM6DSO** IMU flat inside the `+X` pocket (align X/Y axes with the cradle!).
3. **3× Load Cells & Turntable:** Bolt `03_loadcell_spider` to `02_tilt_cradle`, mount the 3× 1 kg HX711 load cells at `0°, 120°, 240°` (`R = 75.0 mm`), mount the central NEMA17 turntable motor, and fasten `04_turntable_platter` on top. Drop the laser-cut `05_slip_insert_frame` into the recessed pocket.
4. **Z-Rail Magnetic X-Ray Tower:** Press `2× LM8UU` bearings and the T8 brass nut into `06b_mag_carriage`, mount the **MMC5983MA** magnetometer in the cantilever tip pocket (verifying `R_s = 95.0 mm` from turntable center using **non-magnetic nylon M2.5/M3 screws**!), assemble onto `06a_z_rail_tower` with the T8 leadscrew & 8 mm rods, and bolt the tower onto the `+X` deck of `01_base_frame`.
5. **LED Ring & Smartphone Arm:** Bolt `07_led_ring_and_phone_mount` onto the top cap of `06a_z_rail_tower`, snap in the WS2812B LED ring + linear polarizing film, and mount your smartphone in the `-Y` clamp.
