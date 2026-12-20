# Spiral 5 — FabLab-Optimalizált Paraméteres 3D CAD, STL/3MF & Lézer DXF Gyártási Csomag

## 1. Élesített Cél
Elkészíteni a **TwinForge 3D** teljes, valódi OpenCASCADE B-Rep (`Build123d`) alapú, **FabLab gépparkra optimalizált** gyártási csomagját (`cad/`):
- **3D nyomtatás (Craftbot FLOW IDEX `425×250×250 mm` + Craftbot FLOW XL `300×200×500 mm`, `0.4 mm` fúvóka, PETG/PLA, `0.25 mm` illesztési hézag):**
  1. `01_base_frame` (`260 × 210 × 44 mm`) — Alapváz NEMA17 billentő motor-tartóval (`31 mm` furatkör, `Ø22.5 mm` központosító), két billentő csapágytoronnyal (`608ZZ` csapágyfészek `Ø22.3 mm`), ESP32-S3-DevKitC + 3× TMC2209 elektronika-fészekkel, billentés Home endstop füllel és 4× M4 gumiláb-furattal. *(Craftbot FLOW IDEX-en egyben nyomtatható!)*
  2. `02_tilt_cradle` (`188 × 176 × 38 mm`) — 0°–40°-os billentő bölcső `Ø8.25 mm` tengelyfészkekkel, fogasszíj/csigahajtás meghajtó karimával, **LSM6DSO IMU** lapos rögzítőzsebbel és 3× M3 rögzítéssel a mérőcella-csillaghoz.
  3. `03_loadcell_spider` (`Ø174 mm × 22 mm`) — 3× 1 kg mérőcella-tartó csillag pontosan **$120^\circ$-onként, $R = 75.0\text{ mm}$ sugáron** (1:1 egyezés a `backend/hardware/mock_hardware.py` és `physics_com.py` fizikai modelljével!), középen NEMA17 forgatómotor-rögzítéssel.
  4. `04_turntable_platter` (`Ø162 mm × 14 mm`) — Forgóasztal `Ø150.6 mm × 3.2 mm` süllyesztett cserélhető csúszólap-fészekkel, 6× `Ø6.2×2.2 mm` mágnes-fészekkel és 3× M4 süllyesztett furattal ($R = 75.0\text{ mm}$).
  5. `05_slip_insert_frame` (`Ø150.0 mm × 3.0 mm`) — Cserélhető csúszólap-betét (`.stl` / `.3mf` 3D nyomtatáshoz ÉS **`.dxf` R14 + `.svg` a Rainbow RBL4060 80W CO2 lézervágóhoz** `3 mm`-es akril lapból való azonnali kivágáshoz!).
  6. `06_z_rail_tower` (`64 × 64 × 220 mm`) + `06b_mag_carriage` (`56 × 52 × 28 mm`) — Függőleges T8 menetes orsó + 2× `Ø8.25 mm` lineáris vezetőrúd torony **(Craftbot FLOW XL `300×200×500 mm`-en egyben nyomtatható!)** + **MMC5983MA magnetométer-kocsi**, amely a szenzort pontosan **$R_s = 95.0\text{ mm}$ sugárra** pozicionálja a forgástengelytől (`backend` 1:1 egyezés!), Z-endstop rögzítéssel.
  7. `07_led_ring_and_phone_mount` (`190 × 190 × 26 mm`) — WS2812B LED-gyűrű tartó + lineáris polarizációs fólia keret + állítható okostelefon-tartó konzol.
- **Teljes összeállítás (`cad/exports/twinforge_assembly.step`)** élőben megnyitva az interaktív **3D CAD Viewportban** (`gemcad_viewer_open`).
- **Gyártási & Összeszerelési Útmutató (`cad/PRINT_AND_ASSEMBLY_GUIDE.md`):** gép-hozzárendelés (Craftbot FLOW IDEX / FLOW XL / Formlabs Form 3B+ / Rainbow RBL4060), CraftWare szeletelési profil, csavar/csapágy BOM és lépésről-lépésre összeszerelés.

## 2. Explicit Out-of-Scope (Spiral 5)
- Nincs végeselemes (FEA) szilárdságtani szimuláció vagy fotorealisztikus Blender render (opcionális V2).
- Nincs nyomtatott áramkör (KiCad PCB) tervezés.

## 3. Acceptance Criteria (AC)
- **AC-1 (FabLab Inventory):** `docs/vault/04-Research-and-Discovery/fablab-equipment-inventory.md` rögzíti az összes feltöltött FabLab eszközt (Craftbot FLOW IDEX/XL, Formlabs Form 3B+, Rainbow RBL4060, Makeblock Laserbox, Brother BQ25/M280D, kéziszerszámok).
- **AC-2 (Paraméteres Build123d Forrás):** `cad/build_twinforge_cad.py` tiszta, paraméteres (elnevezett konstansokkal: `LOAD_CELL_RADIUS_MM = 75.0`, `MAG_SENSOR_RADIUS_MM = 95.0`, `FDM_CLEARANCE_MM = 0.25`, stb.) Build123d generátor-script.
- **AC-3 (7+1 Valódi B-Rep `.STEP` + `.STL` + `.3MF` Export):** Mind a 7 (8) nyomtatható alkatrész + a teljes `twinforge_assembly.step` legenerálva a `cad/exports/` mappába, vízzáró (`boundary_half_edges == 0`) és érvényes B-Rep (`BRepCheck_Analyzer` PASS).
- **AC-4 (Rainbow RBL4060 Lézer `.DXF` R14):** `cad/exports/05_slip_insert_laser_r14.dxf` érvényes R14 DXF (`ezdxf` validálva) a `Ø150 mm` akril csúszólaphoz.
- **AC-5 (DFM & Méret Ellenőrzés):** `gemcad_check_step(process="fdm")` futtatva a fő alkatrészekre/összeállításra, 0 `blatant_defect` (nincs korrupt B-Rep, minden alkatrész befér a cél Craftbot nyomtató térfogatába!).
- **AC-6 (Élő 3D CAD Viewport):** `twinforge_assembly.step` megnyitva a `gemcad_viewer_open` interaktív 3D nézegetőben.
- **AC-7 (Print Guide & Stage C/D):** `cad/PRINT_AND_ASSEMBLY_GUIDE.md` elkészült, Vault + Dev-Log frissítve, tiszta Conventional Commit.

## 4. Risk Brief
- **Kockázat 1:** Nagy `.stl`/`.step` fájlok túl nagyra hizlalják a Git repót -> **Mitigáció:** Megfelelő STL tesszellációs tolerancia (`0.05 mm` lineáris, `0.2 rad` szög), így az alkatrészek kompaktak (< 1–2 MB), és a paraméteres `.py` forrás bármikor újraexportálja őket.
- **Kockázat 2:** B-Rep fillet/chamfer hibák Build123d-ben -> **Mitigáció:** Konzervatív chamfer/fillet sugarak (`< 0.5 * min_edge_length_mm`), külön-külön validált alkatrészek, majd összeállítás `Compound`-ként.
