---
title: "Spiral 2 Stage D — Adversarial Critic Audit"
status: active
last_updated: 2026-12-20
tags: [twinforge, review, stage-d, critic, spiral-2]
---

# Spiral 2 — Stage D Adversarial Critic Audit

Vissza: [[00-MOC-Project-Hub]] | Kapcsolódó spec: `docs/specs/spiral-2-coacd-sim2real-export.md`

## Összefoglaló (Executive Verdict)

A Spiral 2 implementáció valódi `coacd`, natív macOS `mujoco`, `trimesh` GLB/URDF/MJCF export és 5-rétegű React/Three.js/Rapier.js funkcionalitást szállít, és a boldog ágon (9 alap `(profile, surface)` pár) numerikusan lefut. **Azonban a kíméletlen mérnöki audit 2 `CRITICAL`, 4 `HIGH`, 5 `MEDIUM` és 3 `LOW` hibát tárt fel**, amelyeket a Spiral 2 lezárása előtt kezelni kell:

| Súlyosság | Darabszám | Rövid összefoglaló |
| :--- | :---: | :--- |
| **CRITICAL** | **2** | MuJoCo `minimize_scalar` flat-plateau csapda kis dőlésszögnél (`116 mm` RMSE); fizikailag hibás tehetetlenségi tenzor export (eldobott `I_xz` = 26.6% `l_bracket`-nél + CoM keret-eltérés) |
| **HIGH** | **4** | URDF nem létező `*_hull_i.stl` fájlokra hivatkozik; konkáv `l_bracket` légüres téren átmenő fogáspontok (`68%` levegő); Frontend felületváltás vs. Sim2Real/MJCF export deszinkronizáció; nem szálbiztos globális `_COACD_CACHE` |
| **MEDIUM** | **5** | `AppleObjectCaptureAdapter` argument injection + timeout hiány + `.usdz` inkompatibilitás; `TwinViewport` opacity deszinkronizáció `twin` váltáskor + z-fighting; szinkron `URL.revokeObjectURL()` (Safari/macOS bug); no-slip `rmse_mm` fix `0.0`; `Content-Disposition` szanitizálás hiánya |
| **LOW** | **3** | Nem-monoton progress sáv (`orchestrator.py`); `VisualHullAdapter` `bounds_m <= 0` validáció hiánya; elavult `1.6.0-vs1` verzióstring |

*(Pozitív ellenőrzési tény: a `@dimforge/rapier3d-compat` 0.14 Node-os tesztje megerősítette, hogy a `FrictionLab.tsx` `setDensity(0.0)` + `setAdditionalMassProperties(...)` hívása WASM panic és NaN nélkül, egzakt eltolt `worldCom`-mal működik az első `world.step()` után; továbbá a `sim2real` SVG grafikon `maxD = Math.max(10, ...)` és `maxT = Math.max(0.5, ...)` korlátozása védett `slipped=false` esetén.)*

---

## CRITICAL Találatok

### CRIT-01: `sim2real_cal.py` — `minimize_scalar` flat-plateau csapda kis dőlésszögű / kis súrlódású felületeken
- **Fájl:** `backend/pipeline/sim2real_cal.py:179-185`
- **Probléma:** A `scipy.optimize.minimize_scalar` keresési tartománya fixen `bounds=(0.02, 1.20)`. Fizikailag egy $\theta$ dőlésszögű lejtőn a test kizárólag $\mu_k < \tan(\theta)$ esetén mozdul meg; minden $\mu_k \ge \tan(\theta)$ jelöltnél a MuJoCo szimuláció `sim_mm = 0` konstans görbét ad, így a célfüggvény egy teljesen lapos fennsíkra esik.
- **Reprodukált bizonyíték (élő Python futtatás):**
  - `test_angle_deg = 10.0°`, `mu_k_true = 0.05` ($\tan(10^\circ) = 0.1763$ → a `[0.02, 1.20]` intervallum 87%-a lapos fennsík): az optimalizáló **`mu_k_calibrated = 1.2000`** értékkel és **`rmse_mm = 116.3254 mm`** hibával tér vissza!
  - `test_angle_deg = 5.0°`, `mu_k_true = 0.03`: **`mu_k_calibrated = 1.2000`**, **`rmse_mm = 53.5476 mm`**!
- **Kötelező javítás:**
  Szűkítsük a keresési felső korlátot a fizikailag aktív csúszási tartományra:
  ```python
  upper_mu = min(1.20, math.tan(theta) * 0.999)
  lower_mu = min(0.005, upper_mu * 0.25)
  ```
  Ha `upper_mu <= lower_mu`, térjünk vissza biztonságos no-slip eredménnyel. Így a célfüggvény szigorúan unimodális a teljes keresési tartományban.

### CRIT-02: `exporter.py` — Fizikailag hibás tehetetlenségi tenzor export (eldobott off-diagonális tagok + CoM keret-eltérés)
- **Fájl:** `backend/pipeline/exporter.py:24-50`, `88-98`, `152-160`
- **Probléma:**
  1. `_compute_trimesh_and_diag_inertia()` kizárólag a `tm.moment_inertia` mátrix főátlóját (`[0,0], [1,1], [2,2]`) őrzi meg, és az **összes off-diagonális tehetetlenségi szorzatot eldobja** (`ixy="0.0" ixz="0.0" iyz="0.0"` az URDF-ben; `diaginertia` `quat` nélkül az MJCF-ben).
  2. **Reprodukált bizonyíték:** Az aszimmetrikus `l_bracket` profilnál `tm.moment_inertia[0, 2]` (`I_xz`) = **`9.2607e-05 kg·m²`**, ami a főátlós `I_yy` (`3.482e-04`) **26.6%-a**! Ennek eldobása hamis főtengelyeket és hibás forgási dinamikát eredményez MuJoCo-ban és ROS/Isaac-ben.
  3. Továbbá `tm.moment_inertia` a homogén sűrűségű geometriai súlypontra (`tm.center_mass`) vonatkozik, nem a mért nem-homogén `twin.physics_com.com_m`-re (`trick_cube` esetén **16.99 mm**, `gaming_mouse` esetén **8.58 mm** eltérés).
- **Kötelező javítás:**
  1. Adjunk vissza teljes $3 \times 3$ szimmetrikus tenzort `_compute_trimesh_and_inertia()`-ból.
  2. **URDF (`export_urdf`):** Írjuk ki mind a 6 komponenst (`ixx, ixy, ixz, iyy, iyz, izz`).
  3. **MJCF (`export_mjcf`):** Használjuk a MuJoCo natív `fullinertia="ixx iyy izz ixy ixz iyz"` attribútumát a `<inertial>` elemen (amit a `MjModel.from_xml_string()` automatikusan és egzaktul diagonalizál `diaginertia` + `quat` párra), és ellenőrizzük a pozitív definitséget (`np.linalg.eigvalsh(I) > 0`).
  4. Dokumentáljuk (XML kommentben), hogy a tenzor a homogén-alak közelítése a mért össztömeggel skálázva (vagy Steiner-tétellel korrigáljuk a mért CoM eltolásra).

---

## HIGH Találatok

### HIGH-01: `exporter.py` & `main.py` — Az exportált URDF nem létező `*_hull_i.stl` fájlokra hivatkozik
- **Fájl:** `backend/pipeline/exporter.py:103-113`, `backend/main.py:118-131`
- **Probléma:** `export_urdf()` minden CoACD burokhoz `<mesh filename="{pid}_hull_{hull.index}.stl" scale="1 1 1"/>` elemet ír ki, de a backend egyetlen végponton sem szolgálja ki a `*_hull_*.stl` fájlokat (csak `urdf`, `mjcf`, `glb` létezik). Így a letöltött `.urdf` külső robotikai szimulátorban (`PyBullet`, `Isaac Sim`, `ROS2`) azonnal `FileNotFoundError`-ral elbukik.
- **Javítás:** Adjunk hozzá vagy `GET /api/twin/export/hull/{index}.stl` végpontot, vagy (még tisztább) egy `urdf` ZIP csomagot (vagy `GET /api/twin/export/urdf-bundle`), amely az `.urdf`-fel együtt tartalmazza a vizuális és az összes `*_hull_i.stl` fájlt.

### HIGH-02: `grasp_synthesis.py` — Konkáv `l_bracket` esetén üres téren átmenő fogáspont-jelöltek
- **Fájl:** `backend/pipeline/grasp_synthesis.py:130-185`
- **Probléma:** A Force-Closure szűrés kizárólag a felszíni pontok normális-kúpját (`cos_a1`, `cos_a2`) és a távolságot ellenőrzi, de nem vizsgálja, hogy a `p1 -> p2` fogásszakasz a test anyagán belül halad-e. Konkáv testnél (`l_bracket`) a fogástengely áthaladhat a belső üres kivágáson!
- **Reprodukált bizonyíték:**
  - `rank=2`: `p1=[0.045, -0.0033, 0.016]` → `p2=[-0.045, -0.002, 0.0192]` — a fogásszakasz **16%-a levegőben** halad (`seg_inside_frac = 0.84`).
  - `rank=4`: `p1=[0.045, 0.0167, 0.016]` → `p2=[-0.045, -0.002, 0.0336]` — a fogásszakasz **68%-a üres levegőben** halad (`seg_inside_frac = 0.32`), átlósan átívelve az L-alak belső sarkán!
- **Javítás:** Használjuk fel a már kiszámított CoACD konvex burkokat (vagy `trimesh` belső-pont / sík-egyenlőtlenség tesztet): minden jelölt `(p1, p2)` párnál ellenőrizzük, hogy a belső mintapontok (pl. $t \in \{0.2, 0.4, 0.5, 0.6, 0.8\}$) legalább egy konvex burok belsejébe essen; az üres téren átívelő jelölteket dobjuk el.

### HIGH-03: `App.tsx`, `TelemetryPanel.tsx` & `main.py` — Felületváltás (Surface) vs. Sim2Real RMSE & MJCF Export deszinkronizáció
- **Fájl:** `frontend/src/App.tsx:56-58`, `frontend/src/components/TelemetryPanel.tsx:335-340, 345-389`, `backend/main.py:118-131`
- **Probléma:** Ha a felhasználó felületet vált (`Acrylic` → `Silicone`), a `handleSurfaceChange` nem futtat új szkennelést. Emiatt:
  1. A `TelemetryPanel` a `Sim2Real RMSE` sorban (`338. sor`) továbbra is a régi (`acrylic`) felület RMSE-jét mutatja közvetlenül az új (`silicone`) `μs / μk` érték alatt, jelzés nélkül.
  2. Az **MJCF** export gomb (`GET /api/twin/export/mjcf`) a szerveren tárolt `_latest_twin`-t tölti le a régi felület kalibrált `mu_k` értékével (`0.19` a kiválasztott `0.57` helyett).
- **Javítás:** Vagy (a) indítsunk gyors háttér-szkennelést felületváltáskor is (mivel a CoACD cache-elt, `< 150 ms`), vagy (b) jelezzük egyértelműen a `TelemetryPanel`-ben a `Sim2Real RMSE ({twin.sim2real.surface})` és Export fejlécben a `{twin.profile_id} ({twin.surface})` állapotot, plusz adjunk figyelmeztetést/gombot, ha `selectedSurface !== twin.surface`.

### HIGH-04: `vision_mesh.py` — Nem szálbiztos globális `_COACD_CACHE` és teljes törlés LRU helyett
- **Fájl:** `backend/pipeline/vision_mesh.py:32-33`, `241-276`, `333-336`
- **Probléma:** Az `orchestrator.py:90` szálpoolban (`asyncio.to_thread`) hívja a `run_coacd_decomposition()` függvényt, de a globális `_COACD_CACHE` dict olvasása/írása/törlése nincs `threading.Lock`-kal védve. Emellett a 64-es limitnél `_COACD_CACHE.clear()` minden elemet töröl LRU helyett, és `_geometry_cache_key()` nem hasheli bele a `verts.shape` / `faces.shape` dimenziókat.
- **Javítás:** Cseréljük `OrderedDict` + `threading.Lock()` alapú LRU cache-re, és a SHA-256 hash-be írjuk bele `verts.shape` és `faces.shape` értékét is.

---

## MEDIUM Találatok

### MED-01: `vision_mesh.py` — `AppleObjectCaptureAdapter` CLI biztonsági és `.usdz` kompatibilitási hiányosságok
- **Fájl:** `backend/pipeline/vision_mesh.py:198-226`
- **Probléma:**
  - `detail` paraméter nincs allowlistre validálva (`{"preview", "reduced", "medium", "full", "raw"}`), és `-`-szel kezdődő `photo_dir` / `output_usdz` argument injectiont okozhat.
  - `subprocess.run(cmd, ...)` (`219. sor`) nem tartalmaz `timeout` paramétert.
  - A paraméter neve `output_usdz`, miközben a `225. sor` `trimesh.load(str(out_path), force="mesh")` hívása natívan nem képes `.usdz` fájlt betölteni.
- **Javítás:** Allowlist-validáció `detail`-re, `Path.resolve()` + `-` prefix elutasítása, `timeout=600` a `subprocess.run`-nál, és a paraméter pontosítása `output_mesh` (`.obj`/`.glb`) névre.

### MED-02: `TwinViewport.tsx` — `meshSurfaceMatRef` opacity deszinkronizáció `twin` váltáskor + `mesh`/`coacd` z-fighting
- **Fájl:** `frontend/src/components/TwinViewport.tsx:205-260`, `496-515`, `527-541`
- **Probléma:**
  1. `useEffect(..., [twin])` új `surfaceMat`-ot hoz létre `opacity: 0.68`-cal, de a `useEffect(..., [layers])` nem fut le `twin` változásakor. Így kezdeti betöltéskor és profilváltáskor az opacitás beragad `0.68`-on a szabály szerinti `0.52` / `0.90` helyett.
  2. A `coacd` konvex burkok lapjai és élei koplanárisak a `mesh` külső felszínével (`polygonOffset` nélkül), ami z-fightingot okoz, amikor mindkét réteg aktív.
- **Javítás:** A második `useEffect` dependency tömbje legyen `[layers, twin]`; a `hullMat`-ra kerüljön `polygonOffset: true, polygonOffsetFactor: -1, polygonOffsetUnits: -1`.

### MED-03: `TelemetryPanel.tsx` — Szinkron `URL.revokeObjectURL()` azonnal `link.click()` után
- **Fájl:** `frontend/src/components/TelemetryPanel.tsx:76-84`
- **Probléma:** `window.URL.revokeObjectURL(objectUrl)` szinkron módon, azonnal a `link.click()` után fut le. macOS Safari / WebKit alatt (amely a projekt elsődleges platformja) ez megszakíthatja vagy 0 bájtosra csonkíthatja az aszinkron Blob letöltést.
- **Javítás:** `window.setTimeout(() => window.URL.revokeObjectURL(objectUrl), 5000);`.

### MED-04: `sim2real_cal.py` — No-slip ágban fix `rmse_mm = 0.0` zajos mérésnél is
- **Fájl:** `backend/pipeline/sim2real_cal.py:137-150`
- **Probléma:** Ha `slipped=False` vagy `meas_mm.max() < 0.5`, a visszatérési érték vakon `rmse_mm=0.0` még akkor is, ha `meas_mm` nem-nulla szenzorzajt tartalmaz (pl. `0.3 mm`).
- **Javítás:** Számítsuk ki ténylegesen: `rmse_no_slip = float(np.sqrt(np.mean(meas_mm ** 2))) if len(meas_mm) else 0.0`.

### MED-05: `main.py` — `Content-Disposition` fájlnév szanitizálás hiánya (defense-in-depth)
- **Fájl:** `backend/main.py:121-122`
- **Probléma:** `filename = f"{twin.profile_id}.{fmt}"` szanitizálás nélkül kerül a HTTP fejlécbe. Jelenleg a `Literal` típus védi, de egyedi szkennelt profilneveknél header injection / karakter-probléma lenne.
- **Javítás:** `safe_pid = re.sub(r"[^A-Za-z0-9_-]+", "_", twin.profile_id)` használata.

---

## LOW Találatok

### LOW-01: `orchestrator.py` — Átfedő / nem-monoton progress számítás
- **Fájl:** `backend/pipeline/orchestrator.py:113, 190`
- **Probléma:** `coacd_decomposition` (`0.26`) után `com_tilt_scan` `0.25`-ről indul; `sim2real_calibration` (`0.62`) után `magnetic_xray` `0.60`-ról indul (`>= 13` mintánál `0.6192 < 0.62` visszaugrás).
- **Javítás:** `com_tilt_scan` induljon `0.28`-ról, `magnetic_xray` pedig `0.64`-ről.

### LOW-02: `vision_mesh.py` — `VisualHullAdapter.reconstruct()` `bounds_m` validáció hiánya
- **Fájl:** `backend/pipeline/vision_mesh.py:119-125`
- **Probléma:** `bounds_m` bármely `<= 0` komponense `ZeroDivisionError` vagy érvénytelen rácsot okoz.
- **Javítás:** `if any(b <= 0 for b in bounds_m): raise ValueError("bounds_m dimensions must be strictly positive.")`.

### LOW-03: `main.py` & `models.py` — Elavult verzióstring (`1.6.0-vs1`)
- **Fájl:** `backend/main.py:34-35`, `backend/models.py:20`
- **Probléma:** A FastAPI app és `HealthResponse` még `1.6.0-vs1` / `Vertical Slice 1` szöveget ad vissza Spiral 2-ben.
- **Javítás:** Frissítés `1.6.0-s2`-re (vagy `1.6.0`).
