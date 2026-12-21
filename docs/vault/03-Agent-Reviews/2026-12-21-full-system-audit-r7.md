---
title: "Full-System Hardening Audit Report (Rounds 1–7, 47 Fixes)"
status: active
last_updated: 2026-12-21
tags: [barytwin, review, audit, verifier, critic, cad, firmware, backend, frontend]
---

# Teljes Rendszer-Audit & Verifikációs Riport (1–7. kör, 47 javított hiba)

Vissza: [[00-MOC-Project-Hub]] | Dev-Log: [[2026-12-21-devlog]] | Részletes Kézikönyv: [[barytwin-deep-dive-master-guide]]

> **Cél (második AI / független auditor számára):** Ez a riport egyetlen tömör helyen foglalja össze a 7. audit-körben javított 13 kritikus/magas hibát, az összes reprodukálható ellenőrző parancsot és friss eredményt, valamint a tudatosan V1.7-re (fizikai összeszerelés utánra) halasztott bench-elemeket.

---

## 1. 7. Audit-kör Összefoglalója (13 valós hiba — összesen 47 javítva)

| # | Réteg | Fájl(ok) | Gyökérok & Javítás |
| :-: | :--- | :--- | :--- |
| **35** | CAD | `cad/build_twinforge_cad.py` | **Tilt-Home endstop a levegőben volt** (`30 mm`-rel a `02` bölcső alatt) → alaplapi furatok törölve, `-Y` `01b_trunnion_post` `42 mm`-re bővítve integrált `2× M3` (`9.5 mm`) furatokkal (`Z = 61.5 mm`, közvetlenül a bölcső `-X` éle alatt). |
| **36** | CAD / Backend | `cad/build_twinforge_cad.py`, `orchestrator.py`, `main.py` | **Z-Home endstop + auto-offset:** `06a_z_base_block` `+Y` tetején integrált `2× M3` furat `2× M3×25 mm` távtartóhoz (`Z_alj = 88.0 mm`, `+4 mm` a kuplung felett) → `z_home_offset_mm: 36.9` exportálva `cad_manifest.json`-ba és automatikusan alkalmazva valódi USB `PySerialTransport`-on. |
| **37** | CAD / Backend | `cad/build_twinforge_cad.py`, `orchestrator.py`, `main.py` | **`04_turntable_platter` csavarfej-ütközés & kuplung-rés:** `Ø6.0 mm` tengelyvég-furat + `Ø6.2 × 3.5 mm` süllyesztett M3 fészkek (`0.5 mm`-rel a csúszólap zsebe alatt, `min_wall = 3.28 mm`) + `13.0 mm` kuplung-légrés (`load_cell_z_offset_mm: 41.25` szinkronizálva minden rétegen). |
| **38** | CAD | `cad/build_twinforge_cad.py` | **`03` spider pad & `05` DXF CO2 dupla-égés:** `23 × 16 mm` tangenciális pad (`min_wall = 1.755 mm`, nem ér az `YZC-131` nyúlásmérő zónájához); `05_slip_insert_laser_r12.dxf` két metsző köre egyetlen zárt 2-ARC külső kontúrra javítva (`0.000000 mm` rés). |
| **39** | CAD | `cad/build_twinforge_cad.py` | **`07_led_ring_and_phone_mount` `10.2%` lebegő túlnyúlás → `0.0%` állva:** Egységes `16.0 mm` magasság, `Ø12.5 mm` T8 orsó-kivágás (`+2.25 mm` rés), alsó peremlépcső elhagyva → állva (`print_up=[0,0,1]`) `0.0%` túlnyúlással, támasz nélkül nyomtatható. |
| **40** | Firmware / Serial | `firmware/src/motion.cpp`, `motion.h`, `serial_bridge.py` | **`72 s`-os Z-`HOME` timeout:** Rámpás Z-homing (`2.08 → 10.0 mm/s`, ~`18.5 s` teljes `180 mm`-en), külön tengely-limitek (`2000` / `80000` lépés), `COMMAND_TIMEOUTS_S["HOME"] = 35.0 s`. |
| **41** | Firmware | `firmware/src/motion.cpp`, `motion.h` | **Kumulatív léptető kerekítési drift:** Egész-lépés akkumulátorok (`tilt_steps_`, `rotate_steps_`, `z_steps_`) → `72 × 5°` után pontosan `3200` lépés (`0.000°` drift a korábbi `-3.6°` helyett). |
| **42** | Firmware | `firmware/src/{sensors,main}.cpp`, `protocol_contract.h` | **I2C EMI & wire hardening:** `100 kHz` I2C + `Wire.setTimeOut(50)` 40 cm-es mozgó kábelekre; `MOVE_Z` `speed_mm_per_s` drótozás, `\r` szűrés, `seq` `UINT32_MAX` clamping, `hx711_ok()` timeout-követés. |
| **43** | Backend Physics | `backend/pipeline/sim2real_cal.py` | **`trick_cube × fabric` `4.35 mm` MuJoCo RMSE kiugrás:** `solref="0.005 1"` + `cone="elliptic"` → RMSE **`4.35 mm → 0.56 mm`**, mind a 9/9 profil×felület `≤ 0.88 mm`. |
| **44** | Backend Serial | `backend/{main.py,hardware/serial_bridge.py,pipeline/orchestrator.py}` | **Konkurencia, boot-banner & szerpentin:** `POST /api/hardware/mode` HTTP `409` védelem `_scan_lock` alatt; USB-CDC boot-banner `INVALID_JSON` 1× retry + `reset_input_buffer()`; szerpentin mágneses pásztázás (~130 s gyorsulás) + `0°` parkolás `finally`-ban + `BARYTWIN_HARDWARE_MODE=serial` startup támogatás + szigorú snapshot/env validáció. |
| **45** | Backend Geometry | `backend/pipeline/{grasp_synthesis,vision_mesh}.py` | **Konkáv grasp & üres CoACD védelem:** `grasp_synthesis` üres-levegő fallback eltávolítva (`abs(winding) > 0.5`, üres lista hamis `force_closure=True` helyett); `vision_mesh` convex-hull védőháló. |
| **46** | Frontend UX/Safety | `frontend/src/{App.tsx,hooks/useTwinBackend.ts,components/{TelemetryPanel,FrictionLab}.tsx}` | **Serial motor-védelem:** Profil-dropdown csak `mock` módban indít automatikus szkennelést (soha nem rántja meg a fizikai motorokat `serial` módban); minden vezérlő zárolva Fázis 0 kalibrálás alatt; HTTP 409/503 `detail` hibaüzenetek; `FrictionLab` numerikus `mm` Y-tengely (`150mm` / dinamikus max). |
| **47** | Config & Docs | `.env.example`, `scripts/dev.sh`, `SPEC.md`, `README.md`, `firmware/README.md`, `PRINT_AND_ASSEMBLY_GUIDE.md`, `wiring-diagram.md`, `procurement-bom-guide.md` | **Teljes szinkron:** Egységes `BARYTWIN_*` env-változók (`dev.sh` `.env` betöltéssel + `BARYTWIN_BACKEND_HOST/PORT`), `41.25 mm` / `36.9 mm` metrológia, 5 nyomtatási kör, állva nyomtatható `07`, `~58–60k Ft` BOM, `50–1500 g`, `3:1 GT2`. |

---

## 2. Reprodukálható Verifikációs Parancsok & Friss Eredmények (2026-12-21)

1. **Firmware C++20 natív host tesztek (`216/216 PASS`, 0 warning):**
   ```bash
   clang++ -std=c++20 -Wall -Wextra -Werror -DTWINFORGE_HOST_TEST \
     -Ifirmware/include firmware/src/motion.cpp firmware/src/sensors.cpp \
     firmware/src/main.cpp firmware/test/test_firmware_host.cpp \
     -o /tmp/barytwin_fw_test && /tmp/barytwin_fw_test && rm -f /tmp/barytwin_fw_test
   ```
2. **`#ifdef ARDUINO` 3× fordítási cél (`3/3 PASS`, 0 warning):** Core 2 + FastLED, Core 2 + RMT, Core 3 + RMT.
3. **Élő folyamatközi Python ↔ C++20 NDJSON drót-teszt (`84/84 keret PASS`):** mind a 8 parancs + `72 × 5°` zéró-drift + `MOVE_Z` `speed_mm_per_s` + `SET_LED` OOB + `STOP` → `FAULT` + `INVALID_COMMAND`.
4. **Backend `pytest` (`44/44 PASS`, `5.81 s`):**
   ```bash
   backend/.venv/bin/python -m pytest backend/tests -v
   ```
5. **9× `(profil × felület)` teljes export + 100-lépéses élő MuJoCo szimuláció (`9/9 PASS`):** max Sim2Real RMSE **`0.88 mm`**, tehetetlenségi háromszög-egyenlőtlenség ($I_1 + I_2 \ge I_3$) minden modellnél teljesül.
6. **Frontend teszt & build (`3/3 vitest PASS`, `tsc --noEmit && vite build` PASS):**
   ```bash
   cd frontend && npm test && npx tsc --noEmit && npm run build
   ```
7. **Élő Böngésző QA (`6/6 PASS`, `0` konzol- és `0` oldalhiba):** 3 fül (`3D Inspector`, `Friction Lab`, `Diagnostics`), 5 réteg, `l_bracket` 2h CoACD, Rapier `0→40°`, dinamikus `150mm`/`336mm` SVG Y-tengely, `ESP32 SERIAL` fallback.
8. **CAD B-Rep / FDM DFM / Dinamikus ütközés (`PASS`):** `gemcad_check_step(process="fdm")` — 13/13 valid solid, `interference_free: true`, `0` `blatant_defect`, `0` `heuristic_violation`, `07` `0.0%` túlnyúlás állva, `0` SAT ütközés `0..40°` között, `05` DXF `0.000000 mm` zárási rés.
9. **Vault, Script & Biztonság (`PASS`):** `bash -n scripts/dev.sh` OK, 24/24 Vault fájl valid frontmatter + `0` hibás `[[wikilink]]`, `0` secret találat, `private/` és `.env` Gitből kizárva.

---

## 3. Tudatosan Fizikai Összeszerelésre / V1.7-re Halasztott Elemek (Ne jelöld hamis hibának)
1. **Valódi ESP32-S3 PlatformIO flashelés & `HX711` `counts_per_gram` kalibráció:** fizikai kalibrációs súllyal (`100 g` / `500 g`) és PETG `03_loadcell_spider` valós hajlásméréssel.
2. **Valódi okostelefonos fotó/videó bemenet (V1.7):** `serial` módban a motorok, mérőcellák, IMU és magnetométer 100%-ban az ESP32-S3-on futnak; a 3D mesh (`SyntheticWatertightAdapter`) és a 120 fps kamera (`SyntheticSlideCameraClient`) az okostelefon fizikai felvételeinek bekötésére vár.
