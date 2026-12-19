---
title: "Spiral 1 (Vertical Slice 1) — Stage D Adversarial Critic Audit"
status: active
last_updated: 2026-12-19
tags: [twinforge, review, critic, stage-d, spiral-1]
---

# Spiral 1 (Vertical Slice 1) — Stage D Adversarial Critic Riport

Vissza: [[00-MOC-Project-Hub]] | Dev-Log: [[2026-12-19-devlog]] | Hardver jegyzetek: [[hardware-and-sensor-notes]]

## Vezetői Összegzés

A Spiral 1 (Vertical Slice 1) teljes firmware-, backend- és frontend-kódbázisának független kritikai auditja **17 konkrét hibát és kockázatot** tárt fel:

| Súlyosság | Darabszám | Státusz (Closeout előtt) |
| :--- | :---: | :--- |
| **CRITICAL** | 2 | **Kötelező javítani** |
| **HIGH** | 6 | **Javítás erősen ajánlott / kötelező döntés** |
| **MEDIUM** | 6 | Ütemezendő / javítandó |
| **LOW** | 3 | Higiénia / robusztusság |

**Általános ítélet:** A Vertical Slice 1 jelenlegi formájában **NEM zárható le javítás nélkül**. A két `CRITICAL` hiba közül az egyik közvetlenül elrontja a Rapier.js `0°→40°` auto-ramp súrlódási kísérlet fizikáját (a statikus súrlódás $\mu_s$ sosem érvényesül, ~0.1°-nál azonnal $\mu_k$-ra vált), a másik pedig elnyeli a WebSocket hibaüzeneteket a frontend–backend szerződéseltérés miatt.

---

## CRITICAL Találatok (Kötelező Javítás)

### `CRIT-01` — `FrictionLab.tsx`: `0°→40°` Auto-Ramp fizika hibás (világ-koordinátás sebesség-küszöb azonnal `SLIPPING (μk)` állapotba kapcsol)
- **Érintett fájl:** `frontend/src/components/FrictionLab.tsx` (`L319–342`, `L353–356`)
- **Probléma:** Auto-ramp módban a lejtő $\dot{\theta} = 4.0^\circ/\text{s}$ ($\omega = 0.06981\text{ rad/s}$) szögsebességgel forog az origó körül, míg a tárgy `START_ALONG_RAMP = -0.12 m` távolságra van a forgásponttól. Egy **teljesen tapadó, nulla relatív csúszású** tárgy világ-koordinátás tangenciális sebessége:
  $$v_{\text{tang}} = \omega \cdot r = 0.06981 \times 0.12 = 0.00838\text{ m/s} > 0.006\text{ m/s}$$
  A `L335–341` ellenőrzés (`const speed = Math.hypot(vel.x, vel.y, vel.z); if (!st.slipping && speed > 0.006)`) a nyers világ-sebességet vizsgálja. Ennek következménye:
  1. Már az első animációs frame-en ($\theta \approx 0.1^\circ$) `st.slipping = true` lesz — akár szilikonon is.
  2. A rendszer azonnal $\mu_s$-ről $\mu_k$-ra váltja mindkét collider súrlódását, így a test $\arctan(\mu_k)$-nál csúszik meg $\arctan(\mu_s)$ helyett.
  3. Mivel `st.slipping` azonnal `true`, `st.startX` és `st.startY` befagy (L325), így a `downDistM` a lejtő forgási ívét méri hamis csúszási elmozdulásként (`Δs`).
- **Kötelező javítás:** Számoljuk ki a tárgy lejtőfelszínhez viszonyított **relatív sebességét**:
  - Auto-ramp közben a lejtő szögsebessége $\omega_z = -\dot{\theta}_{\text{rad}}$ (egyébként `0`), a lejtő felszíni sebessége a tárgy `(oPos.x, oPos.y)` pontjában $\mathbf{v}_{\text{ramp}} = (-\omega_z y,\; \omega_z x,\; 0)$.
  - Relatív sebesség: $\mathbf{v}_{\text{rel}} = \mathbf{v}_{\text{obj}} - \mathbf{v}_{\text{ramp}}$.
  - A lejtőirányú lefelé mutató egységvektor $\mathbf{t} = (\cos\theta, -\sin\theta, 0)$; csúszás akkor indul, ha $v_{\text{rel}} \cdot \mathbf{t} > 0.006\text{ m/s}$.

### `CRIT-02` — WebSocket hibaüzenet szerződés-eltérés (`detail` vs `message`)
- **Érintett fájlok:** `backend/main.py` (`L126`, `L148`) ↔ `frontend/src/types/twin.ts` (`L121–124`), `frontend/src/hooks/useTwinBackend.ts` (`L159–162`)
- **Probléma:** A backend hiba esetén `{"type": "error", "detail": str(exc)}` JSON-t küld, míg a frontend `WsErrorMessage` interfésze `message: string` mezőt vár és `setError(msg.message)`-t hív. Emiatt `msg.message` értéke `undefined`, a piros hibasáv sosem jelenik meg a UI-on, a hiba csendben elvész.
- **Kötelező javítás:** A backend küldje a `"message"` kulcsot (vagy mindkettőt: `{"type": "error", "message": ..., "detail": ...}`), a frontend pedig védje ki `msg.message ?? msg.detail ?? 'WebSocket error'` olvasással. Adjuk hozzá a `test_vertical_slice_1.py`-hoz a WS error frame szerződéstesztjét is.

---

## HIGH Találatok (Javítás Erősen Ajánlott)

### `HIGH-01` — `magnetic_xray.py`: négyzet alakú `xy_bound` átmetszi a szenzorhengert (szingularitás-kockázat)
- **Érintett fájl:** `backend/pipeline/magnetic_xray.py` (`L71–75`)
- **Probléma:** A `xy_bound = 0.85 * sensor_radius_m` doboz-korlát (`[-xy_bound, +xy_bound]^2`) sarkai $\sqrt{2} \times 0.85 R_s \approx 1.202 R_s > R_s$ sugárig nyúlnak ki. Így pl. a $(0.707 R_s, 0.707 R_s, z)$ pont megengedett a korláton belül, miközben **pontosan a szenzorhenger palástján fekszik** ($|\mathbf{r}| = 0$), ami $1/|\mathbf{r}|^5$ szingularitást és instabil Jacobian-t okozhat.
- **Javítás:** Doboz-korlátnál `xy_bound = (0.85 / math.sqrt(2.0)) * sensor_radius_m`, vagy még tisztábban: az optimalizáló használjon hengeres $(\rho, \phi, z)$ változókat szigorú $0 \le \rho \le 0.85 R_s$ korláttal.

### `HIGH-02` — `FrictionLab.tsx`: felesleges teljes WebGL + Rapier World rebuild felületváltáskor és beragadó `slipping` állapot
- **Érintett fájl:** `frontend/src/components/FrictionLab.tsx` (`L100`, `L428`, `L431–435`, `L545–549`)
- **Probléma:**
  1. A fő Rapier + Three.js inicializáló `useEffect` függőségi listájában (L428) szerepel a `selectedSurface` és `friction.mu_s`. Minden felületváltásnál megsemmisül és újraépül a teljes `RAPIER.World` és a `THREE.WebGLRenderer` (a L431–435 színfrissítő `useEffect` gyakorlatilag holt kód). Ez felesleges WebGL kontextus-fogyasztást és villogást okoz.
  2. A felületváltó gombok `onClick` kezelője (L545–549) nem hív `resetPhysicsPose`-t és nem nullázza a `stateRef.current.slipping`, `slipping`, `displacementMm`, `simTimeS`, `history` értékeket. Ha Acrylic-on lecsúszott a tárgy, Silicone-ra váltva a 3D test visszaugrik a rajthelyre, de a badge `SLIPPING (μk ACTIVE)` marad, `stateRef.current.slipping` `true` marad, és a következő Play-nél sosem vált át statikusról dinamikusra.
- **Javítás:** `selectedSurface` és `friction.mu_s` eltávolítása a `setup` `useEffect` függőségeiből; külön `useEffect`-ben frissíteni a collider súrlódást, a lejtő színét, és meghívni a `resetPhysicsPose(stateRef.current.tiltDeg)` függvényt.

### `HIGH-03` — `backend/main.py` & `orchestrator.py`: nincs scan-lock (WS broadcast keveredés / race condition) + blokkolt asyncio event loop
- **Érintett fájlok:** `backend/main.py` (`L69`, `L82–93`, `L110–145`), `backend/pipeline/orchestrator.py` (`L132`, `L156`, `L164`)
- **Probléma:**
  1. Két párhuzamos WS kliens (vagy REST `POST /api/scan/run` + WS `start_scan`) egyszerre indíthat szkennelést. Mivel `ws_manager.broadcast_json()` minden csatlakozott kliensnek szórja a kereteket, két különböző tárgy telemetriája összekeveredik, és race condition alakul ki a globális `_latest_twin` írásánál.
  2. A `localize_magnetic_dipole` (SciPy `least_squares`) és a `synthesize_grasps` ($O(N^2)$ NumPy) közvetlenül az `async` event loop szálát blokkolja.
- **Javítás:** Globális `_scan_lock = asyncio.Lock()` bevezetése (vagy `busy` hiba visszaadása futó scan esetén), valamint a CPU-intenzív pipeline lépések kiszervezése `await asyncio.to_thread(...)` hívásba.

### `HIGH-04` — `TelemetryPanel.tsx` runtime crash kockázat `position_error_mm === null` esetén + `ProfileInfo` mezőnév-eltérés
- **Érintett fájlok:** `frontend/src/components/TelemetryPanel.tsx` (`L249`), `frontend/src/types/twin.ts` (`L9`, `L63`), `backend/models.py` (`L34`, `L82`)
- **Probléma:** A backend szerződésben `DipoleEstimate.position_error_mm: Optional[float] = None` (valódi hardveres mérésnél nincs ismert ground truth). A frontend viszont `number`-ként tipizálja és védelem nélkül `.toFixed(2)`-t hív rajta (`TelemetryPanel.tsx:249`), ami `null` esetén kezeletlen `TypeError`-ral összeomlasztja az egész UI-t. Emellett `ProfileInfo` a backendben `nominal_mass_kg`, a frontendben `mass_kg` néven szerepel.
- **Javítás:** `position_error_mm: number | null` típus + `!= null ? ... : 'N/A'` renderelés, valamint `nominal_mass_kg?: number` javítása `twin.ts`-ben.

### `HIGH-05` — `firmware/src/main.cpp`: `STOP` nem törli `is_homed`-ot, `kStepperEnable` boot-glitch és hiányzó HX711 `INPUT` konfig
- **Érintett fájl:** `firmware/src/main.cpp` (`L50–51`, `L55`, `L66–73`, `L122–133`)
- **Probléma:**
  1. `STOP` parancsra a `disable_steppers_safe()` áramtalanítja a TMC2209 motorokat, így a mechanikai pozíció elvész, mégis `g_ctx.is_homed` `true` marad! Utána `MOVE_TILT` és `MOVE_Z` homing (és `enable_steppers()`) nélkül futhatna.
  2. `MOVE_ROTATE` (L122–133) nem ellenőrzi a `g_ctx.is_homed` flaget.
  3. `configure_gpio()` (L50–51) előbb állítja `OUTPUT`-ra a `kStepperEnable` lábat és csak utána ír `HIGH`-ot, ami rövid `LOW` (motor-engedélyező) tüskét okozhat bootoláskor. A `kHx711Dout1..3` lábak `pinMode(..., INPUT)` beállítása hiányzik.
- **Javítás:** `STOP`-ban `g_ctx.is_homed = false; g_ctx.is_tared = false;`; `MOVE_ROTATE`-ban `is_homed` ellenőrzés; `digitalWrite(Pinout::kStepperEnable, HIGH)` a `pinMode(..., OUTPUT)` elé helyezve; `pinMode` a 3 db HX711 `DOUT` lábra.

### `HIGH-06` — `FrictionLab.tsx`: a mért 3D CoM eltolás nincs bekötve a Rapier fizikába és a vizuális CoM markerbe
- **Érintett fájl:** `frontend/src/components/FrictionLab.tsx` (`L210–224`, `L289–294`)
- **Probléma:** A csúszó test Rapier collidere szimmetrikus, középpontos tömegeloszlású téglatest, és a sárga `comDot` is fixen `(0, 0, 0)`-ra (a geometriai középpontra) kerül, figyelmen kívül hagyva a `twin.physics_com.com_m` aszimmetrikus súlypontját (pl. Trükk-kocka rejtett csavarral).
- **Javítás:** A `comDot` pozícióját a mért CoM eltolásra (`backendToThree(com_m)` mínusz `[0, boxHalfY, 0]`) állítani, a Rapier testben pedig `setAdditionalMassProperties` vagy collider-eltolás segítségével alkalmazni a valódi CoM-ot (így a borulási kritérium is fizikailag hiteles lesz).

---

## MEDIUM Találatok

### `MED-01` — `TelemetryPanel.tsx`: aktív felület (`selectedSurface`) és `Twin Verification` (`Active μs/μk`) szétcsúszása
- **Érintett fájlok:** `frontend/src/App.tsx` (`L54–56`), `frontend/src/components/TelemetryPanel.tsx` (`L256–259`)
- **Probléma:** Felületváltáskor (pl. Acrylic → Silicone) a `FrictionLab` azonnal az új felület $\mu_s/\mu_k$ értékeit használja, de a `TelemetryPanel` alján lévő `Active μs/μk` sor továbbra is a régi scan `twin.physics_com.active_friction` értékét mutatja.
- **Javítás:** `TelemetryPanel` a `twin.physics_com.surface_friction[selectedSurface] ?? twin.physics_com.active_friction` értéket jelenítse meg.

### `MED-02` — `FrictionLab.tsx`: Auto-Ramp nem áll le 40°-nál, ha a tárgy nem csúszik meg
- **Érintett fájl:** `frontend/src/components/FrictionLab.tsx` (`L321`, `L358–364`)
- **Probléma:** A komment említi a 40°-os leállást, de a feltétel csak `downDistM` és `oPos.y` határértéket vizsgál. Ha a tárgy nem csúszik le (pl. $\mu_s > \tan 40^\circ$), az auto-ramp és a React state frissítés végtelenül fut tovább.
- **Javítás:** 40° elérése után (pl. rövid 0.4s stabilitási ablakkal) automatikusan állítsa le az auto-rampot (`isAutoRamping = false`, `isRunning = false`).

### `MED-03` — `useTwinBackend.ts`: WS szakadás scan közben véglegesen `isScanning = true` állapotban hagyja a UI-t
- **Érintett fájl:** `frontend/src/hooks/useTwinBackend.ts` (`L172–180`, `L200–214`)
- **Probléma:** Ha a WebSocket bont egy aktív scan közben, `socket.onclose` nem reseteli `isScanning`-et, így a `Run Live Scan` gomb újratöltésig letiltva marad.
- **Javítás:** `isScanningRef` követése és `onclose`-ban `setIsScanning(false)` + hibaüzenet beállítása.

### `MED-04` — `grasp_synthesis.py` & `TwinViewport.tsx`: belső szakasz-ellenőrzés hiánya + nem párhuzamos pofa-orientáció
- **Érintett fájlok:** `backend/pipeline/grasp_synthesis.py` (`L130–146`), `frontend/src/components/TwinViewport.tsx` (`L425–429`)
- **Probléma:** Konkáv mesheken (V1.2+) két ellentétes normálú pont közötti szakasz a testen kívül is haladhat. A `TwinViewport.tsx` pedig a két robotujj-pofát egymástól függetlenül `n1`-hez és `n2`-höz forgatja, holott a párhuzamos pofájú fogó két pofája egymással párhuzamos (normáljuk $\pm\mathbf{u}$).
- **Javítás:** `TwinViewport.tsx`-ben a pofák orientálása a grasp tengely ($\pm\mathbf{u}$) mentén; V1.2+ konkáv meshekhez belső felezőpont / ray-intersection ellenőrzés hozzáadása `grasp_synthesis.py`-hoz.

### `MED-05` — `mock_hardware.py` & `physics_com.py`: 32°-os CoM billentés túllépi a csúszási határszöget + degenerált szög-bemenet
- **Érintett fájlok:** `backend/hardware/mock_hardware.py` (`L32`, `L81–83`), `backend/pipeline/physics_com.py` (`L50–89`)
- **Probléma:** A `DEFAULT_TILT_ANGLES_DEG` maximuma $32^\circ$, ami meghaladja a `gaming_mouse` csúszási határszögét akrilon ($7.97^\circ$), szöveten ($13.5^\circ$), sőt szilikonon ($30.1^\circ$) is. Emellett `physics_com.py` nem dob hibát `tilt_deg >= 90` (`cos_t <= 0`) vagy azonos szögek (`ss_tot == 0` -> hamis `r2 = 1.0`) esetén.
- **Javítás:** `physics_com.py`-ban bemeneti validáció (`0 <= tilt_deg < 85`, legalább 2 különböző szög); hardver/spec szinten a CoM méréshez használt szögkorlát vagy ütköző rögzítése.

### `MED-06` — `TwinViewport.tsx`: `GridHelper` és `AxesHelper` nem kerül `dispose()`-olásra unmountkor
- **Érintett fájl:** `frontend/src/components/TwinViewport.tsx` (`L122–128`, `L164–184`)
- **Probléma:** A `grid` és `axes` helper objektumok GPU geometriái/anyagai nem szabadulnak fel komponens-eltávolításkor.
- **Javítás:** `grid.dispose(); axes.dispose();` hozzáadása a cleanup blokkhoz.

---

## LOW Találatok

### `LOW-01` — `firmware/include/protocol_contract.h`: `is_valid_esp32s3_gpio` megengedi a nem létező GPIO 22–25 lábakat
- **Érintett fájl:** `firmware/include/protocol_contract.h` (`L120–122`)
- **Javítás:** `return pin <= 48 && !(pin >= 22 && pin <= 25);`.

### `LOW-02` — `backend/main.py`: néma `except Exception` WebSocket lezáráskor
- **Érintett fájl:** `backend/main.py` (`L116`, `L152–153`)
- **Javítás:** Érvénytelen JSON keretnél hibaüzenet visszaküldése bontás helyett, váratlan kivételek naplózása `logging.exception`-nel.

### `LOW-03` — `useTwinBackend.ts`: offline fallback profilnév eltérés
- **Érintett fájl:** `frontend/src/hooks/useTwinBackend.ts` (`L35`) ↔ `backend/hardware/mock_hardware.py` (`L72`)
- **Javítás:** Fallback profilnév egységesítése (`Ergonomic Gaming Mouse`).
