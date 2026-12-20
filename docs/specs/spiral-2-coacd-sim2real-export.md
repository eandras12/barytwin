# Spiral 2 — CoACD Convex Decomposition, MuJoCo Sim2Real & URDF/MJCF/GLB Export

## 1. Élesített Cél
A **TwinForge 3D** V1.6 pipeline kiterjesztése valódi lokális macOS-natív 3D ütközési dekompozícióval, zárt hurkú MuJoCo Sim2Real kalibrációval, exportálható robotikai fájlformátumokkal és teljes 5-rétegű Frontend vizualizációval:
1. **3D Geometria & `CoACD` Konvex Dekompozíció (`backend/pipeline/vision_mesh.py`):**
   - Tiszta `MeshReconstructionAdapter` interfész: `SyntheticWatertightAdapter` (aktív alapértelmezett), `VisualHullAdapter` (szintetikus sziluett-rekonstrukció) és `AppleObjectCaptureAdapter` (előkészített macOS CLI wrapper).
   - Új konkáv tesztprofil a `mock_hardware.py`-ban: **`l_bracket`** (**CNC L-Bracket / Konkáv konzol rejtett acélcsappal**), amelynél a valódi `coacd` (`coacd.run_coacd`) garantáltan $\ge 2$ konvex burokra bontja a nem-konvex testet.
   - Valódi `trimesh` + `coacd` futtatás mindhárom profilra (`trick_cube`, `gaming_mouse`, `l_bracket`), konvex burkok, térfogatarány és tehetetlenségi tenzor számításával.
2. **Valódi MuJoCo Zárt Hurkú Sim2Real Kalibráció (`backend/pipeline/sim2real_cal.py`):**
   - A `mock_hardware.py` 120 fps-es zajos lejtő-csúszási görbét ($s_{\text{measured}}(t)$) generál a kiválasztott felülethez (vagy ha $\mu_s$ meghaladja a $40^\circ$ plafont, biztonságosan jelzi a no-slip állapotot).
   - Natív macOS **`mujoco`** (`MjModel` / `MjData`) lejtő-szimuláció + `scipy.optimize.minimize_scalar` optimalizálja a szimulátor dinamikus súrlódási paraméterét ($\mu_{k,\text{sim}}$) úgy, hogy a szimulált csúszási görbe minimális RMSE-vel ($< 5.0\text{ mm}$) illeszkedjen a mért görbére.
3. **Exportálható Digitális Iker (`backend/pipeline/exporter.py` + REST végpontok):**
   - **`.urdf`:** Teljes URDF XML valódi tömeggel, 3D CoM `<origin>`, `trimesh` alapú tehetetlenségi tenzorral (`ixx..izz`), vizuális és `CoACD` ütközőháló-hivatkozásokkal.
   - **`.mjcf`:** Teljes MuJoCo XML (`<mujoco>`) CoACD konvex `<mesh>` elemekkel, valódi `inertial` blokkal és kalibrált `friction` paraméterrel — **élőben validálva `mujoco.MjModel.from_xml_string()` hívással!**
   - **`.glb`:** Valódi bináris glTF 2.0 (`glTF` magic headerrel) a `trimesh` segítségével.
   - REST végpont: `GET /api/twin/export/{fmt}` (`fmt` $\in$ `{"urdf", "mjcf", "glb"}`) letölthető `Content-Disposition: attachment` fejléccel.
4. **Frontend 5. Réteg, Sim2Real Görbe, Eltolt CoM & Export UI (`frontend/`):**
   - `LayerSwitcher` + `TwinViewport`: **5. réteg: `CoACD Collision`** (színezett, félig átlátszó konvex burkok a 3D nézetben, burkok számával).
   - `FrictionLab`: Valós mért vs. kalibrált MuJoCo Sim2Real csúszási görbe összehasonlítás (RMSE mm + kalibrált $\mu_k$ jelvény) + a Spiral 1 Stage D nyitott kockázatának lezárása: **eltolt 3D CoM tehetetlenség (`setAdditionalMassProperties`)** a Rapier.js merev testben.
   - `TelemetryPanel`: 3. profil (`l_bracket`) kiválasztása + 1-kattintásos **URDF / MJCF / GLB** letöltő gombok.

## 2. Explicit Out-of-Scope (Spiral 2)
- Nincs valódi Swift/RealityKit Apple Object Capture CLI fordítás vagy külső fotósorozat feldolgozás (csak a CLI wrapper interfész).
- Nincs 3D Gaussian Splatting (`OpenSplat`/`Brush` — opcionális V2).
- Nincs valódi ESP32-S3 soros porti kommunikáció (`serial_bridge.py`) vagy Gemini Vision API hívás.

## 3. Shared Contract Extensions (Z-up SI meters)
A meglévő `DigitalTwinResult` séma **visszafelé kompatibilisen** bővül két új mezővel (`coacd_collision` és `sim2real`), valamint a `ProfileId` kiegészül `"l_bracket"` értékkel:

```json
{
  "coacd_collision": {
    "adapter_used": "synthetic_watertight",
    "hull_count": 2,
    "total_volume_cm3": 112.5,
    "concave_input": true,
    "hulls": [
      {
        "index": 0,
        "vertices": [[0.0, 0.0, 0.0]],
        "faces": [[0, 1, 2]],
        "volume_cm3": 64.0
      }
    ]
  },
  "sim2real": {
    "engine": "mujoco",
    "mujoco_version": "4.2.0",
    "surface": "acrylic",
    "test_angle_deg": 24.0,
    "slipped": true,
    "mu_k_measured_est": 0.22,
    "mu_k_calibrated": 0.221,
    "rmse_mm": 0.85,
    "measured_curve": [{"t_s": 0.0, "displacement_mm": 0.0}],
    "simulated_curve": [{"t_s": 0.0, "displacement_mm": 0.0}]
  }
}
```
- **Export REST végpont:** `GET /api/twin/export/{fmt}` (`fmt` = `urdf` | `mjcf` | `glb`), válasz: fájl bináris/XML `Content-Disposition: attachment; filename="<profile_id>.<fmt>"`.

## 4. Acceptance Criteria (AC)
- **AC-1 (Konkáv Profil & Adapters):** `mock_hardware.py` támogatja a 3 profilt (`trick_cube`, `gaming_mouse`, `l_bracket`), és `vision_mesh.py` megvalósítja a `MeshReconstructionAdapter` interfészt (`SyntheticWatertightAdapter`, `VisualHullAdapter`, `AppleObjectCaptureAdapter`).
- **AC-2 (Valódi CoACD):** `coacd` + `trimesh` lefut mindhárom profilra, és a konkáv `l_bracket` esetén `hull_count >= 2`, minden burok érvényes 3D mesh (`vertices`, `faces`, `volume_cm3 > 0`).
- **AC-3 (Valódi MuJoCo Sim2Real):** `sim2real_cal.py` valódi `mujoco` szimulátorral kalibrál, csúszó felületeken `rmse_mm < 5.0` és `|mu_k_calibrated - mu_k_true| < 0.03`.
- **AC-4 (URDF/MJCF/GLB Export):** `exporter.py` érvényes URDF XML-t, **élő `mujoco.MjModel.from_xml_string()` által betölthető** MJCF XML-t, és valid `glTF` magic headerű bináris `.glb`-t állít elő; `GET /api/twin/export/{urdf|mjcf|glb}` 200 OK-t ad.
- **AC-5 (Backend Tesztek):** A meglévő `test_vertical_slice_1.py` (13 teszt) + az új `test_spiral_2.py` 100% PASS.
- **AC-6 (Frontend 5. Réteg — CoACD):** `LayerSwitcher` + `TwinViewport` támogatja a `CoACD Collision` réteget (színezett konvex burkok, hibamentes WebGL dispose).
- **AC-7 (Frontend Sim2Real + Eltolt CoM + Export):** `FrictionLab` megjeleníti a Valós vs. MuJoCo Sim2Real görbét + beköti a mért 3D CoM eltolást a Rapier testbe (`setAdditionalMassProperties`); `TelemetryPanel` kínálja a 3 profilt és az URDF/MJCF/GLB letöltő gombokat.
- **AC-8 (Frontend Build & Tests):** `vitest`, `tsc --noEmit` és `vite build` 0 hibával lefut.
- **AC-9 (Stage C Live QA & Stage D Critic):** Hideg indítású élő böngésző QA (desktop + mobil, 0 konzolhiba, 5 réteg, `l_bracket` CoACD, Sim2Real görbe, export gombok) + Stage C PASS + Stage D `CRITICAL`/elfogadott `HIGH` találatok javítva.

## 5. Risk Brief
- **Kockázat 1:** MuJoCo XML mesh-exportnál a `<mesh vertex="...">` nem-konvex vagy hibás sorrendű csúcsoknál `MjModel.from_xml_string()` hibát dobhat -> **Mitigáció:** Csak a `CoACD` konvex burkait írjuk `<mesh>` assetként az MJCF-be, és minden exportnál unit teszt validálja az élő betöltést!
- **Kockázat 2:** `coacd.run_coacd` futási ideje nagy felbontású mesh-en -> **Mitigáció:** `threshold=0.05`, `max_convex_hull=12`, `mcts_iterations=80` paraméterek + `asyncio.to_thread()` + profil-szintű in-memory cache (`lru_cache`) a gyors WS válaszidőért.
- **Kockázat 3:** Rapier `setAdditionalMassProperties` nem megfelelő tömegeloszlásnál NaN-t adhat -> **Mitigáció:** Pozitív tömeg és szigorúan pozitív főtehetetlenségi nyomatékok ($I = \frac{1}{12}m(a^2+b^2)$) + biztonságos `try/catch` őr.

## 6. Disjoint File Ownership
| Szerepkör | Kizárólagos fájlok / mappák | Tiltott területek |
| :--- | :--- | :--- |
| **Builder 1 (Backend CoACD, MuJoCo & Export)** | `backend/**` | `frontend/**`, `firmware/**`, `docs/**` |
| **Builder 2 (Frontend 5th Layer, Sim2Real & Export UI)** | `frontend/**` | `backend/**`, `firmware/**`, `docs/**` |
| **Stage C Verifier** | `docs/vault/03-Agent-Reviews/2026-12-20-spiral-2-verifier.md` | Minden kód- és egyéb doksifájl |
| **Stage D Critic** | `docs/vault/03-Agent-Reviews/2026-12-20-spiral-2-critic.md` | Minden kód- és egyéb doksifájl |
| **Coordinator** | `docs/specs/spiral-2-coacd-sim2real-export.md`, `00-MOC-Project-Hub.md`, `docs/vault/02-Dev-Log/2026-12-20-devlog.md` | Builder-fájlok Stage B közben |
