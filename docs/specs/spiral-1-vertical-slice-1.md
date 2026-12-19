# Spiral 1 — Vertical Slice 1 (Mock-First End-to-End Physical Twin)

## 1. Élesített Cél
Felépíteni a **TwinForge 3D** első teljes, végponttól-végpontig futó, fizikailag hiteles szoftveres vertikális szeletét (Mock-first, 100% szintetikus adatokkal):
1. **Minimális Firmware Interface Szerződés (`firmware/`):** ESP32-S3 GPIO-kiosztás + USB-CDC JSON RPC parancs- és telemetria-szerződés (`protocol_contract.h`, `platformio.ini`, `src/main.cpp` stub).
2. **Backend Fizikai & Mágneses Pipeline + FastAPI WS (`backend/`):**
   - `mock_hardware.py`: **Trükk-kocka rejtett fémcsavarral (`trick_cube`)** és **Gamer egér (`gaming_mouse`)** valósághű, determinisztikusan seedelhető szenzor-szimulációval (3× HX711 szögfüggő normálerővel $Mg\cos\theta$, IMU, MMC5983MA hengerpalást-mintavételezés tára-kivonással és $R_z(-\phi)$ keretforgatással).
   - `physics_com.py`: 3D tömegközéppont-számítás ($\theta$-függő regresszióval) + Flip-and-Stitch kereszt-validáció ($\le 2\text{ mm}$ pontosság).
   - `magnetic_xray.py`: Hengeres mágneses anomália-hőtérkép + SciPy `least_squares` (`trf`, `x_scale='jac'`, szingularitás-védett `bounds`) dipólus-lokalizáció ($\le 3\text{ mm}$ pozícióhiba zajos mock adaton).
   - `grasp_synthesis.py`: Force-Closure 2-ujjas robot-fogáspont szintézis szilikon $\mu_s$ súrlódási kúppal és CoM nyomatékkar-minimalizálással.
   - `orchestrator.py` & `main.py`: FastAPI REST + élő WebSocket (`/ws/telemetry`) szerver.
3. **Frontend 3D & Rapier.js Szimulátor (`frontend/`):**
   - React + TypeScript + Vite + Tailwind + Three.js + `@dimforge/rapier3d-compat` (WASM).
   - `TwinViewport.tsx` + `LayerSwitcher.tsx`: **Mesh | CoM | Mágneses Hotspot & Dipólus | Robot Grasp** rétegek élő ki/be kapcsolása.
   - `FrictionLab.tsx`: Interaktív **0°–40°-os lejtő-csúszásteszt** élő Rapier.js WASM fizikával (felületválasztó: akril/szilikon/szövet, szögcsúszka, valós idejű elmozdulás-grafikon, kritikus csúszási szög jelzés).
   - `TelemetryPanel.tsx`: Élő szenzoradatok, fázis-státusz, tárgyprofil-váltó és élő szkennelés indítása WS-en.

## 2. Explicit Out-of-Scope (Vertical Slice 1)
- Nincs valódi ESP32-S3 soros porti kommunikáció (`serial_bridge.py`) vagy PlatformIO hardveres flashelés.
- Nincs Apple Object Capture CLI / Visual Hull / Poisson / `CoACD` bináris futtatás — a Spiral 1 determinisztikus, vízzáró szintetikus 3D mesheket ad vissza a szerződésben.
- Nincs 120 fps okostelefon-kamera streaming vagy Optical Flow.
- Nincs backend MuJoCo Sim2Real optimalizáló hurok, URDF/MJCF export vagy Gemini Vision API hívás.

## 3. Shared Contract, Units & Coordinate System Freeze
### 3.1 Koordinátarendszer & Mértékegységek
- **Backend / API (Z-up, SI):** Jobbsodrású **Z-up** koordinátarendszer, az asztallap $z = 0$ síkján nyugvó tárggyal.
  - Hossz: méter (`*_m`), megjelenítési hiba: milliméter (`*_mm`)
  - Tömeg: kilogramm (`*_kg`), telemetria cellák: gramm (`*_g`)
  - Szög: fok (`*_deg`) vagy radián (`*_rad`) — kulcsnévben mindig jelölve
  - Mágneses tér: belsőleg Tesla (`T`), API-ban mikrotesla (`*_uT`)
  - Dipólusmomentum: $\text{A}\cdot\text{m}^2$ (`*_Am2`)
- **Frontend (Three.js / Rapier.js — Y-up, méter):**
  - Kötelező transzformáció az API-határon (`frontend/src/utils/coords.ts`):
    $$\text{backendToThree}(x, y, z) = (x,\; z,\; -y)$$
    *(Jobbsodrású marad, $\det = +1$.)*

### 3.2 REST & WebSocket Végpontok (`http://127.0.0.1:8000`)
- `GET /api/health` → `{"status": "ok", "mode": "mock", "version": "1.6.0-vs1"}`
- `GET /api/profiles` → `[{"id": "trick_cube", ...}, {"id": "gaming_mouse", ...}]`
- `POST /api/scan/run` → body `{"profile_id": "trick_cube" | "gaming_mouse", "surface": "acrylic" | "silicone" | "fabric", "seed": 42}` → `DigitalTwinResult`
- `GET /api/twin/latest` → legutóbbi `DigitalTwinResult` (üres állapotban automatikusan lefuttatja a `trick_cube` + `acrylic` profilt)
- `WS /ws/telemetry`:
  - Szerver → Kliens: `{"type": "telemetry", "phase": str, "progress": float, "tilt_deg": float, "rotation_deg": float, "z_mm": float, "load_cells_g": [f1, f2, f3], "mag_uT": [bx, by, bz], "timestamp": float}` és befejezéskor `{"type": "scan_complete", "result": DigitalTwinResult}`.
  - Kliens → Szerver: `{"action": "start_scan", "profile_id": str, "surface": str, "seed": int}`

### 3.3 `DigitalTwinResult` JSON Szerződés
```json
{
  "profile_id": "trick_cube",
  "name": "Trick Cube (Hidden Steel Bolt)",
  "surface": "acrylic",
  "coordinate_frame": "z_up_meters",
  "geometry": {
    "kind": "box",
    "dimensions_m": [0.06, 0.06, 0.06],
    "vertices": [[0.0, 0.0, 0.0]],
    "faces": [[0, 1, 2]]
  },
  "physics_com": {
    "mass_kg": 0.245,
    "com_m": [0.012, 0.008, 0.039],
    "com_flipped_m": [0.012, 0.008, 0.039],
    "cross_validation_error_mm": 0.45,
    "passed_validation": true,
    "tilt_regression_r2": 0.999,
    "surface_friction": {
      "acrylic": {"mu_s": 0.28, "mu_k": 0.22},
      "silicone": {"mu_s": 0.72, "mu_k": 0.61},
      "fabric": {"mu_s": 0.48, "mu_k": 0.40}
    },
    "active_friction": {
      "surface": "acrylic",
      "mu_s": 0.28,
      "mu_k": 0.22,
      "critical_angle_deg": 15.64,
      "exceeds_40deg_ceiling": false
    }
  },
  "magnetic_xray": {
    "sensor_radius_m": 0.095,
    "samples": [
      {"phi_deg": 0.0, "z_m": 0.01, "pos_m": [0.095, 0.0, 0.01], "delta_b_uT": [1.2, -0.4, 3.1], "magnitude_uT": 3.35}
    ],
    "dipole": {
      "position_m": [0.018, 0.014, 0.044],
      "moment_Am2": [0.004, -0.002, 0.018],
      "r2": 0.995,
      "rmse_uT": 0.42,
      "position_error_mm": 0.8
    },
    "max_anomaly_uT": 24.5
  },
  "grasp_synthesis": {
    "gripper_surface": "silicone",
    "mu_s": 0.72,
    "friction_cone_half_angle_deg": 35.75,
    "candidates": [
      {
        "rank": 1,
        "p1_m": [-0.03, 0.008, 0.039],
        "p2_m": [0.03, 0.008, 0.039],
        "n1": [-1.0, 0.0, 0.0],
        "n2": [1.0, 0.0, 0.0],
        "width_m": 0.06,
        "com_moment_arm_m": 0.001,
        "force_closure": true,
        "quality_score": 0.96
      }
    ],
    "best_grasp": {}
  }
}
```

## 4. Acceptance Criteria (AC)
- **AC-1 (Firmware Contract):** `firmware/platformio.ini`, `firmware/include/protocol_contract.h`, `firmware/src/main.cpp` és `firmware/README.md` létezik, tartalmazza a biztonságos ESP32-S3 GPIO-kiosztást és a JSON RPC kereteket.
- **AC-2 (Mock Hardware):** `backend/hardware/mock_hardware.py` támogatja a `trick_cube` és `gaming_mouse` profilokat, szögfüggő normálerővel ($\sum F_{n,i} = Mg\cos\theta$), Flip-and-Stitch méréssel és hengerpalástos mágneses mintavételezéssel.
- **AC-3 (3D CoM):** `physics_com.py` mindkét profilra $< 2.0\text{ mm}$ hibával becsüli meg a 3D CoM-ot és a Flip-and-Stitch kereszt-validáció `passed_validation == true`.
- **AC-4 (Magnetic Dipole):** `magnetic_xray.py` SciPy `least_squares`-szel mindkét profilra $< 3.0\text{ mm}$ pozícióhibával és $R^2 > 0.95$ illesztéssel lokalizálja a rejtett dipólust.
- **AC-5 (Grasp Synthesis):** `grasp_synthesis.py` legalább 1 valid `force_closure == true` 2-ujjas fogáspont-párt ad vissza mindkét profilra szilikon $\mu_s$-sel, rangsorolva.
- **AC-6 (Backend API & Tests):** `pytest` 100% zöld (beleértve a FastAPI REST + WebSocket teszteket), és a szerver élőben elindul a `127.0.0.1:8000` porton.
- **AC-7 (Frontend Build & 3D Layers):** A React + TypeScript + Vite + Three.js + Rapier.js projekt hiba nélkül buildel (`tsc --noEmit` + `npm run build`), és a `LayerSwitcher` mind a 4 réteget (Mesh | CoM | Mágneses Hotspot & Dipólus | Robot Grasp) élőben kapcsolja.
- **AC-8 (Interactive 40° Rapier.js Incline):** A `FrictionLab` 0°–40° között állítható dőlésszöggel, élő Rapier.js WASM szimulációval futtatja a csúszástesztet, és összehasonlítja a kritikus szöggel ($\arctan\mu_s$).
- **AC-9 (Live QA & Critic):** Stage C Verifier (PASS, élő böngésző QA desktop + mobil, 0 konzolhiba, 0 törött wikilink) + Stage D Critic minden `CRITICAL` és elfogadott `HIGH` találata javítva.

## 5. Risk Brief
- **Kockázat 1:** Node/npm hiánya vagy sandboxed elérése macOS-en -> **Mitigáció:** Előre ellenőrizzük a lokális `node`/`npm` elérést; ha nincs telepítve, `brew install node` vagy tiszta jelzés.
- **Kockázat 2:** Rapier.js WASM inicializáció Vite alatt -> **Mitigáció:** `@dimforge/rapier3d-compat` használata (`await RAPIER.init()`), így nincs szükség külön Vite WASM pluginra.
- **Kockázat 3:** Backend Z-up vs. Three.js/Rapier Y-up tengelycsere -> **Mitigáció:** Egyetlen centralizált `backendToThree()` konverter a `frontend/src/utils/coords.ts`-ben, unit teszttel.

## 6. Disjoint File Ownership
| Szerepkör | Kizárólagos fájlok / mappák | Tiltott területek |
| :--- | :--- | :--- |
| **Builder 1 (Firmware Contract)** | `firmware/**` | `backend/**`, `frontend/**`, `docs/**` |
| **Builder 2 (Backend Core & API)** | `backend/**` | `firmware/**`, `frontend/**`, `docs/**` |
| **Builder 3 (Frontend 3D & Rapier)** | `frontend/**` | `firmware/**`, `backend/**`, `docs/**` |
| **Stage C Verifier** | `docs/vault/03-Agent-Reviews/2026-12-19-spiral-1-verifier.md` | Minden kód- és egyéb doksifájl |
| **Stage D Critic** | `docs/vault/03-Agent-Reviews/2026-12-19-spiral-1-critic.md` | Minden kód- és egyéb doksifájl |
| **Coordinator** | `docs/specs/spiral-1-vertical-slice-1.md`, `00-MOC-Project-Hub.md`, `2026-12-19-devlog.md` | Builder-fájlok Stage B közben |
