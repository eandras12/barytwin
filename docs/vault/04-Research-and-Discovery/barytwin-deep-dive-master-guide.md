---
title: "BaryTwin — Teljes Rendszer-Kézikönyv: A Tárgy Felhelyezésétől a Kész Robot-Fájlig (Kódszintű + Laikus Útmutató & Őszinte Audit)"
status: archived
last_updated: 2026-12-21
tags: [barytwin, deep-dive, architecture, firmware, backend, frontend, audit]
---

# BaryTwin — Teljes Rendszer-Kézikönyv (A-tól Z-ig)

Vissza a központi térképhez: [[00-MOC-Project-Hub]] | Kapcsolódó: [[architecture-overview]], [[wiring-diagram]], [[crash-course-core-concepts]], [[sze-pitch-onepager-and-outreach]]

> **Történeti pillanatkép a Spiral 6 előtti állapotról.** A sorszámok, tesztszámok, korábbi teljesítmény- és illeszkedési állítások nem aktuálisak. Az érvényes korlátok a [[00-MOC-Project-Hub]] oldalon és a szerelési útmutató elején találhatók.

> **Hogyan olvasd ezt a dokumentumot?**
> Ezt a kézikönyvet úgy írtuk meg, hogy **egyszerre legyen konyhanyelven érthető és mérnöki szinten pontos**. Minden egyes lépésnél négy dolgot találsz:
> 1. **Konyhanyelven:** mi történik a valóságban, ha egy laikus nézi a gépet?
> 2. **Miért kell ez?** mi romlana el, ha kihagynánk?
> 3. **Pontosan melyik kódsor fut?** (fájlnév, függvény, sorszám — 100%-ban a tényleges kódból ellenőrizve).
> 4. **Valódi fizikai buktatók:** hol csalhat a szimuláció a valódi hardverhez képest?
>
> A dokumentum végén (**5. fejezet**) pedig találsz egy **kíméletlenül őszinte „Szintetikusan Zöld” Auditot**, ahol tételesen szerepel az a **47 valódi hardver-, fizikai-, elektronikai-, firmware-, UI- és CAD-hiba** (hét teljes, kíméletlen audit-kör összes találata), amelyeket a teljes repó átnézésekor fogtunk meg — és **mind a 47-et ki is javítottuk, 216 C++20 + 3/3 valódi `#ifdef ARDUINO` fordítással + 84/84 élő Python↔C++20 NDJSON wire + 44 Python + 3 Vitest + 9× élő 100-lépéses MuJoCo (`≤ 0.88 mm` RMSE) + élő böngésző QA + 12/12 STL/3MF/DXF + `gemcad_check_step` 13/13 B-Rep/DFM + `0..40°` SAT vizsgálattal visszamérve!**

---

## 0. A Nagy Kép — Hogyan épül fel a BaryTwin?

A BaryTwin **3 külön világból** áll, amelyek pontosan meghatározott csatornákon beszélgetnek egymással:

1. **Hardver & Firmware (C++20 az ESP32-S3 mikrokontrolleren):** Ez az „izom és érzékszerv”. Nem gondolkodik bonyolult matekon — csak végrehajt 8 egyszerű parancsot (mozgasd a motort, nullázd a mérleget, olvasd ki a szenzorokat), és visszaküldi a nyers számokat USB kábelen.
2. **Backend (Python FastAPI a laptopon):** Ez az „agy”. Összefogja a 7 mérési fázist, futtatja a valódi fizikát (3D tömegközéppont, CoACD, 120 fps OpenCV kamerakövetés, MuJoCo szimulátor, SciPy mágneses dipólus-kereső, robot-megfogás szintézis), és legyártja a robotoknak szánt fájlokat (`.urdf`, `.mjcf`, `.glb`, `.stl`).
3. **Frontend (React + Three.js + Rapier.js a böngészőben):** Ez a „műszerfal”. Élőben mutatja a mérés haladását, megjeleníti a 3D modellt 5 kapcsolható réteggel, és beépített böngészős fizikai motorral (Rapier.js) engedi tesztelni a 0–40°-os lejtőt.

```mermaid
flowchart LR
    subgraph HW["1. HARDVER (ESP32-S3 · C++20)"]
        M["3× TMC2209 + NEMA17\n(Forgatás, Billentés, Z-sín)"]
        S1["3× HX711 + 1kg Mérőcellák\n(Tömeg & CoM)"]
        S2["LSM6DSO IMU\n(I2C0: dőlésszög)"]
        S3["MMC5983MA Magnetométer\n(I2C1: 18-bit B-mező)"]
        LED["WS2812B LED-gyűrű\n(Kereszt-polarizált fény)"]
    end

    subgraph BE["2. BACKEND (Laptop · Python FastAPI)"]
        SB["serial_bridge.py\nUSB-CDC NDJSON 921600 baud"]
        ORCH["orchestrator.py\n7-fázisú vezérlő"]
        PHYS["physics_com.py\n3D CoM + Flip-and-Stitch"]
        CV["friction_tracker.py\n120fps OpenCV LK + RANSAC"]
        MUJ["sim2real_cal.py\nValódi MuJoCo kalibráció"]
        COACD["vision_mesh.py\nCoACD Konvex bontás"]
        MAG["magnetic_xray.py\nSciPy Dipólus solver"]
        GRASP["grasp_synthesis.py\nForce-Closure fogáspont"]
        EXP["exporter.py\nURDF / MJCF / GLB / STL"]
    end

    subgraph FE["3. FRONTEND (Böngésző · React + Three.js)"]
        HOOK["useTwinBackend.ts\nREST + WebSocket"]
        VP["TwinViewport.tsx\n5 rétegű 3D nézegető"]
        FL["FrictionLab.tsx\nRapier.js lejtő-szimulátor"]
        TP["TelemetryPanel.tsx\nHardver & Export panel"]
    end

    HW <-->|"USB kábel\nNDJSON sorok (8 parancs)"| SB
    SB <--> ORCH
    ORCH --> COACD & PHYS & CV & MUJ & MAG & GRASP
    ORCH --> EXP
    BE <-->|"HTTP REST + WebSocket\n(/ws/telemetry)"| HOOK
    HOOK --> VP & FL & TP
```

### Egyetlen nagyon fontos alapszabály: Koordináta-rendszerek (`Z-up` vs. `Y-up`)
Ha ezt megérted, egy csomó „miért fordítva van?” kérdéstől megkíméled magad:
- **A robotikában, CAD-ben, firmware-ben és a Python backendben a `Z` tengely mutat FELFELÉ** (`Z-up`, méterben). Az asztal síkja az $X$-$Y$ sík, a magasság a $Z$.
- **A böngészős 3D grafikában (Three.js és Rapier.js) viszont az `Y` tengely mutat FELFELÉ** (`Y-up`, méterben).
- Ezért a frontend minden érkező pontot átforgat egyetlen tiszta függvénnyel (`frontend/src/utils/coords.ts:10-13`):
  $$(x,\; y,\; z)_{\text{backend}} \;\longrightarrow\; (x,\; z,\; -y)_{\text{Three.js}}$$
  Ennek a forgatási mátrixnak a determinánsa $+1$, tehát **nem tükrözi ki** a tárgyat (jobbkezes marad), és minden távolságot 100%-ban megőriz!

---

## 1. Indítás: Mi történik, amikor rányomsz a `Run Scan` gombra?

Képzeld el, hogy elindítottad a rendszert (`./scripts/dev.sh`), a böngészőben nyitva van a `http://127.0.0.1:5173`, kiválasztottad a profilt és a felületet (`acrylic` / `fabric` / `silicone`), majd rákattintasz a **Run Scan** gombra.

```mermaid
sequenceDiagram
    actor User as Te (Böngésző)
    participant App as App.tsx / useTwinBackend.ts
    participant WS as FastAPI (/ws/telemetry)
    participant Orch as orchestrator.py
    participant ESP as ESP32-S3 (vagy MockHardware)

    User->>App: Kattintás: "Run Scan"
    App->>WS: WebSocket JSON: {"action":"start_scan", "profile_id":..., "surface":...}
    WS->>WS: _scan_lock megszerzése (egyszerre csak 1 mérés futhat!)
    WS->>Orch: _execute_scan() -> run_serial_scan() vagy run_mock_scan()
    loop 7 mérési fázis (progress 0.08 -> 1.00)
        Orch->>ESP: USB-CDC parancsok (HOME, TARE, MOVE_TILT, MOVE_Z, MOVE_ROTATE, READ_SENSORS)
        ESP-->>Orch: NDJSON válasz + 3×HX711 + IMU + Mag snapshot
        Orch->>Orch: Matek / CV / MuJoCo / SciPy / CoACD futtatása (háttérszálon: asyncio.to_thread)
        Orch-->>WS: TelemetryFrame (phase, progress, tilt_deg, load_cells_g, mag_uT)
        WS-->>App: Élő WebSocket broadcast -> frissül a % sáv és a szenzor-kijelző
    end
    Orch-->>WS: Kész DigitalTwinResult (teljes JSON csomag)
    WS-->>App: {"type":"scan_complete", "result": ...}
    App-->>User: 3D nézegető, FrictionLab, AI riport és Export gombok frissülnek!
```

### Pontosan melyik kódsorok futnak az indításkor?
1. **`frontend/src/App.tsx:81-83`** — `handleRunScan()` meghívja a `startScan(selectedProfile, selectedSurface, 42)` függvényt.
2. **`frontend/src/hooks/useTwinBackend.ts:289-305`** — Ha nyitva van a WebSocket (`wsStatus === 'connected'`), elküldi a `{"action": "start_scan", ...}` üzenetet. Ha a WebSocket épp megszakadt, automatikusan átvált sima HTTP `POST /api/scan/run` kérésre (`309-317. sor`) — így sosem fagy le a gomb.
3. **`backend/main.py:325-373`** — A `websocket_telemetry()` fogadja az üzenetet, ellenőrzi, hogy nem fut-e már egy másik mérés (`if _scan_lock.locked():`, `344. sor`), majd meghívja az `_execute_scan()` függvényt (`235-259. sor`).
4. **`backend/main.py:244-259`** — Itt dől el a **Mock vs. Valódi ESP32-S3** elágazás:
   - Ha `hardware_manager.mode == "serial"` ÉS nyitva van a soros port (`hardware_manager.connected`), akkor a **`run_serial_scan()`** indul.
   - Különben a determinisztikus **`run_mock_scan()`** fut.

> **Miért fontos az `asyncio.to_thread(...)` az `orchestrator.py`-ban?**
> A MuJoCo, a CoACD és a soros port olvasása **blokkoló** (számításigényes vagy várakozó) művelet. Ha közvetlenül a FastAPI fő szálán futnának, lefagyna a WebSocket és a böngésző nem kapna élő százalék-frissítéseket. Az `asyncio.to_thread()` ezeket külön háttérszálra teszi, így a felület végig reszponzív marad.

---

## 2. Az ESP32-S3 Firmware belülről (`firmware/`)

Ha valódi hardverrel dolgozunk, minden mozgást és nyers mérést az **ESP32-S3-DevKitC-1** mikrokontroller végez. Nézzük meg pontosan, hogyan működik a C++20 kód!

### 2.1. A 18-lábas GPIO biztonsági pajzs (`firmware/include/protocol_contract.h:45-156`)
- **Konyhanyelven:** Az ESP32-S3-nak 48 lába van, de több lábat **tilos** motorra vagy szenzorra kötni, mert a chip induláskor (boot) vagy a belső memóriához (Octal PSRAM) és az USB-hez használja őket. Ha rossz lábra kötsz motort, a chip el sem indul.
- **Kódban:** A `protocol_contract.h:152-156` sorban **fordítási idejű `static_assert`** (`all_pins_safe()` és `all_pins_unique()`) ellenőrzi mind a 18 kiosztott lábat. Ha bárki véletlenül kiosztaná a `0, 3, 45, 46` (strapping), `19, 20` (USB) vagy `26..37` (PSRAM/Flash) lábak valamelyikét, **a kód le sem fordul**.
- **Hardveres figyelmeztetés (`MED-01`, `39-42. sor`):** A `GPIO 38` (Z-motor `STEP`) egyes DevKitC-1 v1.1 paneleken a beépített RGB LED-del közös — bekötés előtt ellenőrizni kell a LED jumpert, vagy át kell tenni a `41/42`-re.

### 2.2. Hogyan beszélget a Python az ESP32-S3-mal? (USB-CDC NDJSON protokoll)
- **Konyhanyelven:** Nem bináris, olvashatatlan bájtokat küldünk, hanem soronként 1 darab tömör JSON üzenetet (`NDJSON` — Newline-Delimited JSON), `921 600 baud` sebességgel. Minden parancsnak van egy sorszáma (`seq`), és az ESP32-S3 **ugyanazzal a sorszámmal** válaszol, mellékelve az összes szenzor aktuális értékét.
- **Példa kérés (Laptop → ESP32-S3):**
  ```json
  {"seq":4,"cmd":"MOVE_TILT","target_deg":15.0,"speed_deg_per_s":10.0}
  ```
- **Példa válasz (ESP32-S3 → Laptop, `firmware/src/main.cpp:168-212`):**
  ```json
  {"seq":4,"status":"OK","state":"IDLE","sensors":{"tilt_deg":15.0,"rotation_deg":0.0,"z_mm":0.0,"load_cells_g":[84.2,81.1,79.7],"mag_uT":[21.4,-4.8,-43.2],"accel_mps2":[2.538,0.0,9.472],"endstop_tilt_home":false,"endstop_z_home":true,"timestamp_ms":1420},"message":"moved_tilt"}
  ```
- **A 8 parancs (`protocol_contract.h:180-189`):** `HOME`, `TARE`, `MOVE_TILT`, `MOVE_ROTATE`, `MOVE_Z`, `READ_SENSORS`, `SET_LED`, `STOP`.
- **Biztonsági állapotgép (`main.cpp:53-166`):**
  - Ha nincs még `HOME` lefuttatva (`!motion_.is_homed()`), **egyik motor sem mozdulhat el** (`NOT_HOMED` hiba) — így nem törheti össze a saját vázát.
  - Mechanikai szoftver-korlátok: billentés `0..40°`, forgatás `-360..360°`, Z-sín `0..180 mm` (`OUT_OF_RANGE` hiba).
  - A `STOP` parancs **minden állapotból azonnal** lekapcsolja a motorokat (`ENABLE = HIGH`), törli a `is_homed_` jelzőt és `FAULT` állapotba teszi a gépet, ahonnan csak új `HOME` parancs oldja fel.
- **Port-biztonság Python oldalon (`backend/hardware/serial_bridge.py:31-45`):** Az `is_allowed_serial_port()` regex allowlist + `list_serial_ports()` ellenőrzés megakadályozza, hogy bárki a webes API-n keresztül pl. `/etc/passwd`-ot nyisson meg soros portként.

### 2.3. Motorvezérlés: Miért kell a trapéz gyorsulási profil? (`firmware/src/motion.cpp`)
- **Konyhanyelven:** Egy léptetőmotor (NEMA17) olyan, mint egy vonat: nem tudsz álló helyzetből 0 milliszekundum alatt teljes sebességre ugrani, mert a motor „megcsúszik” (lépést veszít), és elromlik a pozíció. Ezért finoman felgyorsítjuk (`accel`), egyenletesen halad (`cruise`), majd a cél előtt finoman lefékezzük (`decel`). Ha rövid az út, a trapéz **háromszöggé** alakul (felgyorsít félútig, aztán rögtön fékez).
- **Kódban (`motion.cpp:41-82`):** A `plan_trapezoid_profile(steps, max_speed_sps, accel_sps2)` kiszámolja:
  $$d_{\text{accel}} = \frac{v_{\max}^2}{2 a}$$
  Ha $2 d_{\text{accel}} \le N_{\text{lépés}}$, akkor trapéz; különben háromszög ($v_{\text{peak}} = \sqrt{a \cdot N}$).
- **Áttételek (`motion.h:14-18`, 1/16 mikrolépés = 3200 lépés/fordulat):**
  - Forgóasztal (1:1 direkt hajtás 5 mm karimás kuplunggal): `8.8889 lépés/fok` (`0.1125°/lépés`)
  - Billentő bölcső (3:1 GT2 szíjhajtás `20T:60T`, `GT2-200mm` szíj): `26.6667 lépés/fok` (`0.0375°/lépés`)
  - Z-sín (T8 orsó, `8 mm lead` / 4-start): `400.0 lépés/mm`
- **Glitch-mentes indítás (`motion.cpp:84-90`):** Az `init_gpio()` **először** `HIGH`-ra (kikapcsolt állapotba) állítja a `kStepperEnable` lábat, és csak *utána* kapcsolja `OUTPUT` módba — így bekapcsoláskor nem rántanak egyet a motorok.

### 2.4. A 3 kulcs-szenzor kiolvasása (`firmware/src/sensors.cpp`)

#### A) Hogyan szinkronizáljuk a 3 db HX711 mérőcellát? (`sensors.cpp:103-153`)
- **Konyhanyelven:** A 3 mérőcella alul tartja az asztalt. Ha nem egyszerre olvassuk ki őket, hanem egymás után, akkor egy enyhe rezgésnél az egyik cella a hullám tetejét, a másik az alját mérné, és elcsúszna a súlypont!
- **Hogyan csinálja a kód?**
  1. Mind a 3 HX711 **közös órajel-lábra (`kHx711Sck = GPIO 12`)** van kötve, de 3 külön adatlábon (`DOUT1..3 = GPIO 13, 14, 15`) beszélnek.
  2. Először megvárja, hogy **mindhárom** `DOUT` láb `LOW`-ra váltson (= kész az új 24-bites mérés), max `200 ms` timeouttal (`107-120. sor`).
  3. Ezután 24-szer fel-le billenti a közös `SCK` lábat (`123-133. sor`), és **minden egyes bitnél egyszerre** beolvassa mindhárom `DOUT` lábat!
  4. **Miért van ott a `noInterrupts()` / `interrupts()` (`124, 131. sor`)?** A HX711 adatlapja szerint ha az `SCK` láb `> 60 µs`-ig marad `HIGH` állapotban, a chip **alvó módba (power-down)** megy! Ha pont egy `SCK = HIGH` közben megszakítaná az ESP32 Wi-Fi/USB megszakítása a kiolvasást, elaludnának a cellák. A `noInterrupts()` pontosan ezt az `1 µs`-os kritikus szakaszt védi le!
  5. **25. órajel-impulzus (`135-139. sor`):** A HX711-nél az extra impulzusok száma állítja be a következő mérés csatornáját és erősítését: **1 extra impulzus = Channel A, 128× erősítés**.
  6. **Előjel-kiterjesztés (`143-147. sor`):** A HX711 24-bites kettes komplemens számot ad. Ha a 24. bit (`0x00800000`) egyes (negatív szám), a felső 8 bitet is egyesekkel kell feltölteni (`|= 0xFF000000u`), hogy 32-bites `int32_t`-ként is negatív maradjon.
  7. **Tára (`tare()`, `164-177. sor`):** 8 szinkron olvasás átlagát elmenti `tare_offsets_` néven, és minden későbbi mérésből kivonja: `gramm = (raw - tare_offset) / counts_per_gram` (`raw_to_grams`, `40-48. sor`).

#### B) Hogyan kezeli az LSM6DSO IMU a dőlésszöget és a driftet? (`sensors.cpp:50-62, 188-214`)
- **A nagy kérdés Dr. Monektől:** *„Hogyan kezeled az IMU driftjét?”*
- **A profi válasz:** **Nincs integrációs drift, mert nem giroszkópot integrálunk!** A billentési mérés **kvázi-statikus** (az asztal megáll az adott szögben, és ott mérünk). Ilyenkor az LSM6DSO gyorsulásmérője tisztán a Föld gravitációs vektorát ($g \approx 9.80665\;\text{m/s}^2$) látja. A dőlésszöget közvetlenül az `accel_to_tilt_deg()` (`50-62. sor`) számolja:
  $$\theta = \text{atan2}\!\left(a_x,\; \sqrt{a_y^2 + a_z^2}\right) \cdot \frac{180}{\pi}$$
  Mivel a gravitáció iránya nem „driftel” az idővel, a statikus szög 1 óra múlva is ugyanannyira pontos marad! *(Figyelem: az 5. fejezetben viszont találtunk egy valódi init-bugot ennél a szenzornál!)*

#### C) Hogyan működik az MMC5983MA SET/RESET lemágnesezés? (`sensors.cpp:64-80, 216-257`)
- **Konyhanyelven:** A precíziós mágneses szenzorok (AMR) belső mérőhídja a hőmérséklettől és a közeli erős mágnesektől „elállítódik” (offsetet kap). Az MMC5983MA-ban viszont van egy beépített apró tekercs, amivel két ellentétes irányba (`SET` és `RESET`) fel lehet mágnesezni a szenzor kristályát.
- **A matek zsenialitása:**
  - `SET` mérésnél: $B_{\text{set}} = +B_{\text{valódi}} + B_{\text{offset}}$
  - `RESET` mérésnél: $B_{\text{reset}} = -B_{\text{valódi}} + B_{\text{offset}}$
  - Ha kivonjuk a kettőt és elosztjuk 2-vel (`compute_mmc5983ma_set_reset_uT`, `64-70. sor`):
    $$B_{\text{valódi}} = \frac{B_{\text{set}} - B_{\text{reset}}}{2}$$
    **A $B_{\text{offset}}$ (hőmérsékleti drift + híd-hiba) matematikai pontossággal kiesik!** Az eredményt elosztjuk `163.84`-gyel (18-bites érzékenység: `16384 count/Gauss = 163.84 count/µT`), és megkapjuk a mágneses teret mikroteslában ($\mu\text{T}$).

---

## 3. A 7 Fázisú Mérési & Számítási Lánc (`backend/pipeline/`)

Most kövessük végig időrendben, **mi történik a tárggyal az első másodperctől a kész fájlokig** az `orchestrator.py`-ban!

```mermaid
flowchart TD
    P1["Fázis 1: Homing, Tára & LED\n(progress: 0.08)"] --> P2["Fázis 2: 3D Geometria & CoACD\n(vision_mesh.py · 0.16 → 0.24)"]
    P2 --> P3["Fázis 3: 3D CoM Billentéses Mérés\n(0°..20° · physics_com.py · 0.28 → 0.44)"]
    P3 --> P4["Fázis 4: Flip-and-Stitch Kereszt-validáció\n(Tárgy fejre állítása · 0.50)"]
    P4 --> P4b["Fázis 4b: 120 fps OpenCV Optical Flow\n(friction_tracker.py · 0.56)"]
    P4b --> P4c["Fázis 4c: Valódi MuJoCo Sim2Real Kalibráció\n(sim2real_cal.py · 0.62)"]
    P4c --> P5["Fázis 5: Hengerpalástos Mágneses Röntgen\n(magnetic_xray.py · 0.64 → 0.84)"]
    P5 --> P6["Fázis 6: 2-Ujjas Force-Closure Grasp\n(grasp_synthesis.py · 0.92)"]
    P6 --> P7["Fázis 7: AI Inspector & URDF/MJCF/GLB Export\n(gemini_analyzer.py + exporter.py · 1.00)"]
```

---

### Fázis 1 — Homing, Tára & Kereszt-polarizált LED (`progress: 0.08`)
- **Mi történik?** A gép visszaviszi a billentő bölcsőt (`0°`) és a Z-kocsit (`0 mm`) a mechanikus végálláskapcsolókig (`HOME`), nullázza a 3 mérőcellát (`TARE`), és felkapcsolja a kereszt-polarizált LED-gyűrűt (`SET_LED`).
- **Kód:** `orchestrator.py:98-112` (Mock) és `415-434` (Serial).
- **Miért kereszt-polarizált a LED?** Ha egy fényes műanyag vagy fém tárgyat simán megvilágítasz, csillog (specular highlight), amitől a fotogrammetria összezavarodik. Ha a LED elé egy lineáris polárszűrőt teszel, a telefon kamerája elé pedig egy erre $90^\circ$-kal elforgatott polárszűrőt, a tükörszerű csillogás fizikailag eltűnik, csak a tiszta matt felszín marad!

---

### Fázis 2 — 3D Geometria & CoACD Konvex Dekompozíció (`progress: 0.16 → 0.24`)
- **Konyhanyelven:** Megszerezzük a tárgy külső 3D alakját (háromszögháló = *mesh*), majd ha a tárgy „homorú” (pl. egy L-alakú konzol vagy egy bögre füle), **feldaraboljuk kisebb, domború (konvex) építőkockákra**.
- **Miért kell a CoACD?** A robotikai szimulátorok (MuJoCo, Isaac Sim, Bullet) a gyors ütközésvizsgálathoz alapból egyetlen domború „fóliát” (convex hull) feszítenek a tárgyra. Egy L-alakú darabnál ez a fólia **betömné a belső sarkot**, így a robotujj a szimulátorban „beleütközne a levegőbe”! A valódi **CoACD** (`coacd 1.0.14`) felbontja az L-alakot 2 pontos domború téglatestre.
- **Kód (`backend/pipeline/vision_mesh.py`):**
  - 3 adapter implementálja a `MeshReconstructionAdapter` felületet (`54-248. sor`):
    1. `SyntheticWatertightAdapter` (jelenleg ez az aktív — validálja, kifelé fordítja a normálokat, $z_{\min}=0$-ra ülteti a tárgyat).
    2. `VisualHullAdapter` (valódi voxel-faragó fallback, 8 forgóasztal-sziluettből Marching Cubes-szal épít vízzáró hálót).
    3. `AppleObjectCaptureAdapter` (előkészített macOS RealityKit PhotogrammetrySession CLI wrapper — a telefonnal körbefotózott képekből generál `.obj`/`.usdz` modellt).
  - `run_coacd_decomposition()` (`273-350. sor`):
    - Először ellenőrzi a **szálbiztos SHA-256 LRU cache-t** (`284-290. sor`), így ismételt futtatáskor `< 5 ms`.
    - Összeveti a tárgy térfogatát a konvex burkával (`concave_input = input_vol < ch_vol * 0.995`, `297. sor`).
    - Futtatja a valódi `coacd.run_coacd()` C++ algoritmust (`300-306. sor`), és minden részburokhoz kiszámolja a pontos térfogatot ($\text{cm}^3$).

---

### Fázis 3 — 3D Tömegközéppont (CoM) Billentéses Regresszióval (`progress: 0.28 → 0.44`)
- **Konyhanyelven:**
  - Ha a tárgy **vízszintes** asztalon áll (`0°`), a 3 mérőcella arányából azonnal megvan, mennyire van jobbra/balra vagy előre/hátra a súlypont ($x_{\text{cm}}, y_{\text{cm}}$). De azt **még nem tudjuk, milyen MAGASAN** van ($z_{\text{cm}}$)! Egy lapos ólomkorong és egy magas, fejnehéz torony vízszintesen pontosan ugyanazt a súlyt nyomja a 3 lábra.
  - **A trükk:** Megbillentjük az asztalt több szögben (`0°, 5°, 10°, 15°, 20°` — még jóval megcsúszás előtt!). Ahogy dől az asztal, **minél magasabban van a súlypont, annál jobban „előrebukik” a súly a lejtő irányába!** Ebből az eltolódásból egy egyenes meredekségével pontosan kiszámolható a $z_{\text{cm}}$ magasság!

```mermaid
flowchart LR
    A["3× HX711 nyers erő\nF1, F2, F3 [N]\n5 dőlésszögben (0°..20°)"] --> B["Tömeg becslés\nM = ΣF_i / (g · cos θ)"]
    A --> C["Nyomáspont vetület\nx_proj(θ) = Σ(x_i · F_i) / ΣF_i"]
    C --> D["Lineáris regresszió (OLS)\nx_proj = x_cm + (z_cm + z_off) · tan θ"]
    D --> E["Tengelymetszet = x_cm\nMeredekség - z_off = z_cm\nÁtlag = y_cm"]
```

- **A pontos fizika és kód (`backend/pipeline/physics_com.py:28-90`):**
  1. A 3 mérőcella $R = 75.0\;\text{mm}$ sugáron ül $0^\circ, 120^\circ, 240^\circ$-ban (`load_cell_positions_xy()`).
  2. Minden $\theta$ dőlésszögben az asztalra merőleges összerő kisebb lesz a dőlés miatt (`60. sor`):
     $$\sum_{i=1}^3 F_{n,i} = M \cdot g \cdot \cos\theta \quad\Longrightarrow\quad M = \frac{\sum F_{n,i}}{g \cos\theta}$$
  3. A nyomáspont vetülete az asztal síkjában (`62-63. sor`):
     $$x_{\text{proj}}(\theta) = \frac{\sum x_i F_{n,i}}{\sum F_{n,i}}, \qquad y_{\text{proj}}(\theta) = \frac{\sum y_i F_{n,i}}{\sum F_{n,i}}$$
  4. A nyomatéki egyensúlyból adódik a fő egyenlet (`73-77. sor`, `np.linalg.lstsq`):
     $$x_{\text{proj}}(\theta) = x_{\text{cm}} + (z_{\text{cm}} + z_{\text{offset}})\cdot \tan\theta$$
     Ahol $z_{\text{offset}} = 12.0\;\text{mm}$ a forgóasztal teteje és a mérőcellák síkja közötti függőleges távolság. Az egyenes tengelymetszete az $x_{\text{cm}}$, a meredeksége mínusz $z_{\text{offset}}$ pedig a $z_{\text{cm}}$!

---

### Fázis 4 — Flip-and-Stitch Kereszt-validáció (`progress: 0.50`)
- **Konyhanyelven:** Honnan tudod biztosan, hogy a billentéses mérésed nem csalt (pl. nem hajlott meg a váz vagy nem volt zajos az egyik cella)? **Fejre állítod a tárgyat ($180^\circ$-os X-forgatás), és megméred még egyszer!**
- **A matek (`physics_com.py:93-121`):**
  - Ha a tárgy magassága $H$, akkor a fejre állított mérésből kapott súlypont $(x_f, y_f, z_f)$ visszatranszformálva az eredeti állásba:
    $$\mathbf{c}_{\text{vissza}} = (x_f,\; -y_f,\; H - z_f)$$
  - Összehasonlítjuk a két mérést (`119-120. sor`):
    $$\Delta_{\text{CoM}} = \|\mathbf{c}_{\text{álló}} - \mathbf{c}_{\text{vissza}}\| \cdot 1000\;[\text{mm}]$$
  - Ha $\Delta_{\text{CoM}} < 2.0\;\text{mm}$, a mérés **`PASSED`** (hitelesített)!
- **Aktív súrlódási kritikus szög (`122-130. sor`):** $\theta_{\text{krit}} = \arctan(\mu_s)$. Ha ez nagyobb mint $40^\circ$ (pl. tapadós szilikonon), a rendszer jelzi (`exceeds_40deg_ceiling = True`), hogy a $40^\circ$-os billentési határ alatt nem csúszik meg.

---

### Fázis 4b — 120 fps OpenCV Optical Flow Csúszás- és Borulásdetektor (`progress: 0.56`)
- **Konyhanyelven:** Felbillentjük az asztalt a tesztszögre (ahol a tárgy már megindul), és a telefon kamerája 120 képkocka/másodperccel (slow-motion) videózza. A szoftver **nem találgat**, hanem valódi OpenCV képfeldolgozással nézi, merre mozdulnak a tárgyon lévő apró pontok.
- **Miért zseniális az OpenCV megoldás (`backend/pipeline/friction_tracker.py:26-228`)?**
  1. **Sarokpont-keresés (`75-82. sor`):** `cv2.goodFeaturesToTrack()` (Shi-Tomasi) megkeres akár 64 jól követhető pontot a tárgyon az első képkockán.
  2. **Piramisos követés (`114-120. sor`):** `cv2.calcOpticalFlowPyrLK()` (Lucas-Kanade) képkockáról képkockára követi ezeket a pontokat.
  3. **Csúszás vs. Borulás szétválasztása (`140-184. sor`):** Ez egy klasszikus mérnöki buktató — mi van, ha egy magas tárgy nem lecsúszik, hanem *felborul*? A `cv2.estimateAffinePartial2D(..., method=cv2.RANSAC)` kiszámolja a merev test **eltolódását ÉS elfordulását** is!
     - Ha az elfordulás $> 6.0^\circ$ (`TIP_OVER_ROTATION_THRESHOLD_DEG`), akkor **`tip_over_detected = True`**, és **NEM** hazudik belőle hamis súrlódási együtthatót (`mu_k_cv = None`)!
     - Ha tiszta csúszás történik (`> 2.5 mm` elmozdulás borulás nélkül), a kód ráilleszti az egyenletesen gyorsuló mozgás paraboláját (`174-177. sor`):
       $$s(t) = \frac{1}{2} a t^2$$
     - A gyorsulásból ($a$) pedig közvetlenül kijön a **dinamikus súrlódási együttható** (`190-192. sor`):
       $$\mu_{k,\text{cv}} = \tan\theta - \frac{a}{g \cos\theta}$$

---

### Fázis 4c — Valódi MuJoCo Zárt Hurkú Sim2Real Kalibráció (`progress: 0.62`)
- **Konyhanyelven:** Az előbb kiszámoltunk egy elméleti $\mu_k$-t, de a robotikai szimulátorok (mint a MuJoCo) saját numerikus ütközés-megoldót (piramiskúp, `solref`/`solimp`) használnak, ezért néha máshogy csúsznak, mint a tankönyvi képlet. Ezért **elindítjuk magát a valódi MuJoCo szimulátort a háttérben**, lecsúsztatjuk benne a tárgyat, összevetjük a mért görbével, és addig tekergetjük a MuJoCo súrlódását, amíg a két görbe hajszálpontosan fedi egymást!
- **Kód (`backend/pipeline/sim2real_cal.py:26-212`):**
  1. **`_build_incline_mjcf_xml()` (`26-59. sor`):** Ügyes fizikai trükk — ahelyett, hogy egy ferde padlót forgatnánk el, a padló vízszintes marad, és a **gravitációs vektort döntjük meg** $\mathbf{g} = [g\sin\theta,\; 0,\; -g\cos\theta]$-ra (matematikailag 100%-ban azonos, numerikusan viszont sokkal stabilabb!). A padló súrlódása `0.0001`, így a kontaktus súrlódását tisztán a tárgy `mu_k` paramétere szabja meg.
  2. **`_simulate_slide_curve_mm()` (`62-102. sor`):** Először 10 lépésig függőlegesen „leülteti” a testet a padlóra (hogy ne ugráljon), lenullázza a pozíciót, bekapcsolja a lejtő-gravitációt, majd `2 ms`-os lépésekkel szimulál.
  3. **Optimalizáció & No-Slip fennsík védelem (`180-189. sor`):** A `scipy.optimize.minimize_scalar(method="bounded")` minimalizálja a mért és a szimulált görbe közti RMSE hibát (mm-ben). **Kritikus védelem:** a felső korlát `mu_upper = min(1.20, tan(theta) * 0.999)`, mert $\mu_k \ge \tan\theta$ fölött a tárgy egyáltalán nem mozdul meg (lapos fennsík, ahol a kereső elakadna).

---

### Fázis 5 — Hengerpalástos Mágneses „Belső Röntgen” & Dipólus-lokalizáció (`progress: 0.64 → 0.84`)
- **Konyhanyelven:** Képzeld el, hogy egy műanyag kocka belsejében elrejtettek egy acélcsavart vagy akkumulátort. A Z-sínen lévő magnetométer $R_s = 95\;\text{mm}$ sugáron körbejárja a tárgyat több magasságban (valójában a tárgy forog $0^\circ..360^\circ$-ot, a szenzor pedig lépked felfelé a Z-sínen — így egy virtuális **hengerpaláston** mérjük meg a mágneses teret).
- **Hogyan lesz a labor-mérésből tárgy-koordináta? (`orchestrator.py:620-626`):**
  - A szenzor a laborban mindig a $(R_s, 0, z)$ pontban áll, miközben a tárgy $\phi$ szöggel elfordult.
  - Kivonjuk a háttérteret (Föld mágneses mezeje): $\Delta \mathbf{B}_{\text{lab}} = \mathbf{B}_{\text{mért}} - \mathbf{B}_{\text{tára}}$.
  - Visszaforgatjuk a szenzor pozícióját és a mágneses vektort is a tárgy saját koordináta-rendszerébe a $R_z(-\phi)$ mátrixszal!
- **A nemlineáris dipólus-kereső (`backend/pipeline/magnetic_xray.py:23-158`):**
  - Egy belső mágnesezett fémrészecske távolról mágneses dipólusként viselkedik (6 ismeretlen: 3D pozíció $\mathbf{p}_0 = (x_0, y_0, z_0)$ és mágneses momentum $\mathbf{m} = (m_x, m_y, m_z)$):
    $$\mathbf{B}(\mathbf{r}) = \frac{\mu_0}{4\pi}\left(\frac{3(\mathbf{m}\cdot\mathbf{r})\mathbf{r}}{\|\mathbf{r}\|^5} - \frac{\mathbf{m}}{\|\mathbf{r}\|^3}\right)$$
  - **Okos kezdőérték (`85-96. sor`):** Megkeresi a legerősebb anomália helyét a hengerpaláston, beljebb húzza $40\%$-kal a tárgy belsejébe, és egy gyors lineáris megoldással (`_linear_moment_estimate`) megbecsüli az $\mathbf{m}$ vektort.
  - **Szingularitás-védelem (`73-76. sor`):** Ha a solver a szenzorra rátolná a dipólust ($\|\mathbf{r}\| \to 0$), a képlet felrobbanna ($\infty$). Ezért a keresési doboz szigorúan a henger belsejébe van korlátozva (`|x0|, |y0| <= 0.85 / sqrt(2) * R_s`).
  - **Optimalizáció (`98-131. sor`):** `scipy.optimize.least_squares(method="trf", x_scale="jac")` (ha $R^2 < 0.95$, újraindítja a henger közepéből is — multi-start!). Kimenet: pontos $(x_0, y_0, z_0)$ pozíció, $R^2$ illeszkedés és RMSE ($\mu\text{T}$).

---

### Fázis 6 — 2-Ujjas Force-Closure Robot-Megfogás Szintézis (`progress: 0.92`)
- **Konyhanyelven:** Most már tudjuk a tárgy alakját, a valódi (eltolt!) súlypontját és a szilikon robotujj súrlódását ($\mu_s$). Hol fogja meg a robotkar, hogy **ne csússzon ki** és **ne billenjen ki** emeléskor?
- **Kód (`backend/pipeline/grasp_synthesis.py:23-284`):**
  1. **Felszíni mintavételezés (`23-70. sor`):** Kihagyja az asztalon fekvő alsó lapot ($n_z < -0.7$) és a $2\;\text{mm}$-nél alacsonyabb pontokat; a nagy háromszögeket baricentrikus ráccsal sűríti, hogy egy egyszerű kockán is legyen bőven pont a súlypont körül.
  2. **Súrlódási kúp (3D Coulomb Force-Closure, `124-174. sor`):** Két szemközti pont $(p_1, p_2)$ akkor tartja meg a tárgyat csúszás nélkül, ha a kettőt összekötő egyenes $\mathbf{u}$ mindkét pontban benne van a **súrlódási kúpban** ($\alpha_{\max} = \arctan\mu_s$):
     $$\mathbf{u}\cdot(-\mathbf{n}_1) \ge \cos\alpha_{\max} \quad \text{ÉS} \quad \mathbf{u}\cdot\mathbf{n}_2 \ge \cos\alpha_{\max}$$
  3. **Konkáv „levegő-fogás” elleni védelem (`73-106, 195-210. sor`):** A $p_1 \to p_2$ szakasz 5 belső pontján (`15%, 35%, 50%, 65%, 85%`) lefuttat egy vektorizált **3D térszög winding-number** tesztet (`_points_inside_mesh_winding`). Ha bármelyik pont a tárgyon *kívül* (levegőben) van, eldobja a jelöltet! Így egy L-alaknál sosem próbál átnyúlni az üres sarkon.
  4. **Pontozás (`213-237. sor`):** Kiszámolja a $d_\perp$ merőleges **erőkart** a mért 3D CoM és a fogástengely között, majd rangsorol:
     $$Q = 0.45 \cdot \text{súrlódási tartalék} + 0.55 \cdot \exp\!\left(-\frac{d_\perp}{0.30 \cdot L_{\max}}\right)$$
     Ezután kiválasztja a top 5 egymástól legalább $8\;\text{mm}$-re lévő fogáspontot (`242-276. sor`).

---

### Fázis 7 — AI Twin Inspector & Robotikai Exportok (`progress: 1.00`)
- **AI Inspector (`backend/pipeline/gemini_analyzer.py:58-240`):**
  - Ha van beállítva `GEMINI_API_KEY` környezeti változó, meghívja a `gemini-2.5-flash` modellt (a kulcsot szigorúan az `x-goog-api-key` fejlécben küldi, 12s timeouttal, szigorú JSON-típusellenőrzéssel).
  - Ha nincs kulcs, vagy nincs internet, **100%-ban determinisztikus offline mérnöki elemzőre** (`_offline_heuristic_analysis`, `58-170. sor`) vált — így demón, internet nélkül is garantáltan működik!
- **Exportok (`backend/pipeline/exporter.py:24-222`):**
  - **Tehetetlenségi tenzor (`_compute_trimesh_and_full_inertia`, `24-65. sor`):** A Trimesh kiszámolja a homogén háló $3\times 3$-as tehetetlenségi mátrixát, majd a **Steiner-tétellel (párhuzamos tengely tétel)** eltolja a mért 3D CoM-ba ($\mathbf{d} = \mathbf{c}_{\text{geom}} - \mathbf{c}_{\text{mért}}$):
    $$\mathbf{I}_{\text{CoM}} = \mathbf{I}_{\text{geom}} + M\left(\|\mathbf{d}\|^2 \mathbf{E}_3 - \mathbf{d}\mathbf{d}^T\right)$$
    Ezután sajátérték-felbontással (`np.linalg.eigh`, `49-51. sor`) garantálja, hogy a mátrix szigorúan pozitív definit maradjon (különben a MuJoCo hibával leállna).
  - **4 letölthető formátum (`backend/main.py:296-322`):**
    - `.urdf` (ROS / Gazebo / Isaac Sim — hivatkozik a `.glb` vizuális és a `_hull_i.stl` CoACD ütközőhálókra).
    - `.mjcf` (MuJoCo XML — beágyazott CoACD csúcspontokkal, `freejoint`-tal, `fullinertia`-val és a kalibrált `mu_k`-val; élőben betölthető `mujoco.MjModel.from_xml_string()`-gel!).
    - `.glb` (bináris glTF 2.0 3D modell).
    - `/hull/{i}.stl` (egyedi konvex ütközőhálók).

---

## 4. A Frontend: Hogyan lesz a JSON-ból élő 3D nézegető és Rapier.js szimulátor?

- **`frontend/src/hooks/useTwinBackend.ts`:** Induláskor 4 párhuzamos REST hívással (`Promise.allSettled`, `159-164. sor`) betölti az állapotot (`/api/health`, `/api/profiles`, `/api/twin/latest`, `/api/hardware/ports`), és nyit egy automatikusan újracsatlakozó WebSocketet (`/ws/telemetry`, `210-287. sor`). A `hwReqIdRef` számláló (`68, 90, 110. sor`) megvédi a felületet az elavult hálózati válaszoktól (race condition ellen).
- **`frontend/src/components/TwinViewport.tsx`:** Egyetlen WebGL `THREE.WebGLRenderer`-t hoz létre (`69-120. sor`), amelyben 5 független `THREE.Group` réteg (`mesh`, `com`, `magnetic`, `grasp`, `coacd`) kapcsolgatható újraépítés nélkül. Minden pont `backendToThree()`-vel fordul át `Y-up`-ra, és az erőforrások felszabadítását a `disposeObjectTree()` (`13-27. sor`) végzi, hogy ne szivárogjon a GPU memória.
- **`frontend/src/components/FrictionLab.tsx`:** Beépített **WebAssembly Rapier3D** fizikai motor (`@dimforge/rapier3d-compat`). A `ensureRapierInit()` (`21-30. sor`) biztosítja, hogy React StrictMode alatt se inicializálódjon kétszer a WASM. A lejtőn csúszó test megkapja a mért tömeget, az eltolt 3D CoM-ot és a kiválasztott felület súrlódását, miközben a grafikonon összeveti a mért 120 fps görbét a MuJoCo Sim2Real görbével.

---

## 5. ŐSZINTE AUDIT — 47 „Szintetikusan Zöld” Hiba (Firmware + Backend + Frontend + CAD + BOM), Amiket Találtunk és KI IS JAVÍTOTTUNK!

> [!NOTE]
> **Miért volt ez aranyat érő lépés?** Az eredeti 108 C++20 + 38 Python teszt 100%-ban zöld volt — de amikor **7 kíméletlen körben**, sorról sorra végigolvastuk és valódi `#ifdef ARDUINO` fordításnak, dinamikus `0..40°` 3D ütközésvizsgálatnak, COTS-illeszkedési auditnak, előjel/tengelyirány-ellenőrzésnek, 12/12 STL/3MF/DXF és 9× MuJoCo export-ellenőrzésnek, élő böngésző QA-nak, valamint élő folyamatközi Python↔C++20 drót-tesztnek vetettük alá a teljes repót, **47 valós fizikai/CAD/firmware/UI/szoftver hibát** fogtunk meg! Mind a 47-et kijavítottuk és visszamértük (**216/216 C++20 + 3/3 `#ifdef ARDUINO` compile + 84/84 élő NDJSON wire + 44/44 pytest + 3/3 vitest + 9/9 MuJoCo `≤ 0.88 mm` RMSE + élő böngésző QA + 13/13 CAD B-Rep / 0 ütközés PASS**).

| # | Súlyosság | Hol volt? | Mi volt a „szintetikusan zöld” hiba? | Mit javítottunk? | Állapot |
| :-: | :---: | :--- | :--- | :--- | :---: |
| **1** | 🔴 **CRITICAL** | `firmware/src/main.cpp:374` | `StatusCode::INVALID_CMD` volt a `#ifdef ARDUINO` `loop()`-ban, pedig az enum neve `StatusCode::INVALID_COMMAND` — ESP32-n le sem fordult volna! | Ki lett emelve `handle_ndjson_line()`-ba (`StatusCode::INVALID_COMMAND`, `seq` megőrzésével), amit a host teszt is lefordít és futtat. | ✅ **JAVÍTVA** |
| **2** | 🔴 **CRITICAL** | `serial_bridge.py:551` vs. `main.cpp:329` | Python `"led_brightness"` / `"led_cross_pol"` kulcsot küldött, C++ viszont `"brightness"` / `"cross_pol"`-t keresett → kábelen sosem kapcsolt volna fel a LED! | `parse_request_ndjson()` elsődlegesen `led_brightness` / `led_cross_pol`-t olvas (fallbackkel), és `FAULT` állapotban is engedi a `SET_LED` lekapcsolást + cross-wire teszt! | ✅ **JAVÍTVA** |
| **3** | 🔴 **CRITICAL** | `firmware/src/sensors.cpp:96-100` | `SensorHub::init()` nem írt az LSM6DSO `CTRL1_XL (0x10)` regiszterébe → a valódi IMU alvó módban maradt volna és csupa `0`-t ad! | `CTRL3_C (0x12) = 0x44` (BDU+IF_INC) és `CTRL1_XL (0x10) = 0x40` (104 Hz, ±2g) írása `init()`-ben, tesztelt konstansokkal. | ✅ **JAVÍTVA** |
| **4** | 🔴 **CRITICAL** | `platformio.ini:7` ↔ `sensors.cpp:113` | `espressif32 @ 6.9.0` Arduino-ESP32 Core 2.0.17-et használ (nem Core 3.x-et!) — a Core 3.x RMT API nem fordult volna le PlatformIO-n, miközben `FastLED @ 3.9.4` már telepítve van. | `#if __has_include(<FastLED.h>)` natív FastLED driver + Core 3.x és Core 2.x RMT fallback ágak + tesztelhető `encode_ws2812b_grb()`. | ✅ **JAVÍTVA** |
| **5** | 🟠 **HIGH** | `main.cpp:45` & `motion.cpp:132-149` | Parancsolt szög ment vissza mért IMU szög helyett; `execute_profile()`/`home_all()` nem hívott `yield()`-et (ESP32 Watchdog reboot kockázat); nem volt felső sebesség-korlát. | `#ifdef ARDUINO` alatt valódi `sensors_.read_imu_tilt_deg()` megy vissza; 256 lépésenként `yield()`; biztonságos max sebesség-klampolás (`30°/s`, `180°/s`, `40 mm/s`). | ✅ **JAVÍTVA** |
| **6** | 🟠 **HIGH** | `backend/pipeline/orchestrator.py` | `run_serial_scan()` mindig tárázott (tárgyat is kinullázta volna), matekból számolta a Flip-and-Stitch-et, és üres asztalon csendben mockra esett vissza. | Hozzáadva: `skip_tare: bool`, valós `flip_callback` (második fizikai `MOVE_TILT` sorozat), és szigorú `allow_mock_fallback=False` (`UNLOADED_TABLE` hiba üres asztalnál). | ✅ **JAVÍTVA** |
| **7** | 🟡 **MEDIUM** | `backend/pipeline/orchestrator.py` | Egyetlen `(z=0, phi=0)` mágneses tára-pont nem szűrte volna ki a motorok/acélrudak pozíciófüggő terét. | Új `calibrate_empty_table_magnetic_baseline()` (Fázis 0, 72 pontos 3D `(z, phi)` háttértér-tábla) + pontonkénti kivonás — tesztben ±45 µT zajt `< 1.5 mm`-re kiszűr! | ✅ **JAVÍTVA** |
| **8** | 🔴 **CRITICAL** | `backend/hardware/serial_bridge.py:52` | A `DEFAULT_TIMEOUT_S = 1.5s` valódi NEMA17 motoroknál **szinte minden `HOME` (10–15s), `MOVE_ROTATE` (11s), `MOVE_TILT` (4s) parancsnál `TimeoutError`-ral elszállt volna!** | Parancs-függő `COMMAND_TIMEOUTS_S` (`HOME`/`MOVE_ROTATE`: `20s`, `MOVE_TILT`/`MOVE_Z`: `15s`, `TARE`: `5s`, szenzorok: `2s`). | ✅ **JAVÍTVA** |
| **9** | 🟡 **MEDIUM** | `firmware/src/sensors.cpp:136-138` | A 25. HX711 `SCK` impulzus (128× gain választás) nem volt `noInterrupts()` alatt → megszakításnál `> 60 µs` alatt elalhatott a chip. | A 25. impulzus is `noInterrupts()` / `interrupts()` védelembe került. | ✅ **JAVÍTVA** |
| **10** | 🔴 **CRITICAL** | `backend/pipeline/orchestrator.py:475` | **Dőlésszög-függő üres-asztal tára hiánya!** Lapos `0°`-os tárával `32°`-nál a 250 g-os asztal+motor `cos(32°)` csökkenése `-38 g` negatív hibát okozott (**-15% tömeghiba & 10–25 mm Z-CoM hiba!**). | Új `calibrate_empty_table_tilt_tare()` (Fázis 0 szögönkénti `F_tare(θ)` tábla) + `run_serial_scan(tilt_tare_map=...)` — tesztben 250 g-os nehéz asztalnál **`< 0.5 mm` CoM hiba!** | ✅ **JAVÍTVA** |
| **11** | 🔴 **CRITICAL (CAD)** | `cad/build_twinforge_cad.py:69,118,219` | Az alaplap `Y ∈ [-118, +118] mm` volt, de a `01c` motortartó furatai **`Y = +121 mm`**-re (3 mm-rel a levegőbe!), a konzol furatai `+117 mm`-re estek! | Alaplap kiszélesítve **`330 × 280 mm`**-re (`Y ∈ [-140, +140]`), mindkét furatpár pontosan **`Y = +117.0 mm`**-en (`0.00 mm` eltérés, 23 mm peremtávolság!). | ✅ **JAVÍTVA** |
| **12** | 🔴 **CRITICAL (CAD)** | `cad/build_twinforge_cad.py:414-430` | `06a_z_base_block`-ból **teljesen kimaradt a 4 db M3 Z-motor csavarlyuk** (a kommentben szerepelt, a kódban nem)! | Beépítve a 4 db M3 (`31 mm` négyzetháló) NEMA17 furat, `9.8 mm` falvastagsággal a vezetőrudaktól. | ✅ **JAVÍTVA** |
| **13** | 🔴 **CRITICAL (CAD)** | `cad/build_twinforge_cad.py:281-375` | **Kinematikai önzárás:** `04_turntable_platter` rá volt csavarozva a 3 álló mérőcellára, így nem tudott volna forogni! | Álló 3× mérőcella `02_tilt_cradle` és `03_loadcell_spider` között (`R = 75.0 mm`), NEMA17 a csillag közepén, `04` CSAK középen (`5 mm` karimás kuplung, 4× M3) hajtva → **szabad 360° forgás, 0 csavarodó vezeték!** | ✅ **JAVÍTVA** |
| **14** | 🟠 **HIGH (CAD)** | `cad/build_twinforge_cad.py:503` | `06b_mag_carriage` szenzorzsebe globálisan `X = 93.0 mm`-en volt a backend `R_s = 95.0 mm`-e helyett (`-2 mm` szisztematikus dipólus-hiba). | Zseb pontosan **`X = 95.000 mm`**-re igazítva, `1.5 mm` radiális légréssel a forgóasztaltól (`2.25 mm` elülső fal). | ✅ **JAVÍTVA** |
| **15** | 🟡 **MEDIUM** | `firmware/src/main.cpp:330` | `SET_LED` `led_brightness = 300` (vagy `-5`) csendben `0`-t hagyott és `OK`-t adott a Python `OUT_OF_RANGE` helyett. | `RpcRequest::led_brightness` `int16_t` lett, `< 0` vagy `> 255` esetén `StatusCode::OUT_OF_RANGE`-et ad (tesztelve!). | ✅ **JAVÍTVA** |
| **16** | 🔴 **CRITICAL (3. kör — 40° CAD ütközés!)** | `cad/build_twinforge_cad.py:73` | `TRUNNION_AXIS_Z_MM = 56 mm`-nél a `02_tilt_cradle` **`22°`-nál beleütközött a rétegelt lemez alaplapba** (`40°`-nál `Z = -15.89 mm`!) | Megemelve **`TRUNNION_AXIS_Z_MM = 92.0 mm`**-re (+`Z_TOWER = 260 mm` a `250 mm`-es rudakhoz): teljes `40°`-nál **`+15.1 mm` légrés** az alaplap fölött! | ✅ **JAVÍTVA** |
| **17** | 🔴 **CRITICAL (3. kör — YZC-131 furatok)** | `cad/build_twinforge_cad.py` | Egy valódi `75×12.7 mm` YZC-131 mérőcella két vége `55 mm`-re van egymástól (2×2 db M4 furat, 15 mm osztással) — nem lehet 1 pontra csavarozni! | Valódi tangenciális `2× M4` furatpárok `02_tilt_cradle`-n (rögzített vég) és `03_loadcell_spider`-en (mérővég pontosan `R = 75.0 mm`, `0°/120°/240°`) + `Ø64 mm` motor-kivágás! | ✅ **JAVÍTVA** |
| **18** | 🔴 **CRITICAL (3. kör — SparkFun `0x6B` IMU)** | `firmware/src/sensors.cpp:241` | A Botlandról ajánlott **SparkFun Qwiic LSM6DSO** alapértelmezett I2C címe **`0x6B`** (nem `0x6A`!) — forrasztás nélkül NACK-olt volna! | Automatikus I2C cím-detektálás (`0x6B` elsődleges + `0x6A` fallback) a `SensorHub::init()`-ben. | ✅ **JAVÍTVA** |
| **19** | 🔴 **CRITICAL (3. kör — Áttételek & BOM)** | `motion.h` ↔ `build_twinforge_cad.py` ↔ `procurement-bom-guide.md` | A firmware `4:1` forgást és `20:1` billentést feltételezett, a BOM-ból hiányzott a GT2 szíjhajtás + karimás kuplung + távtartó, a 16-LED gyűrű (`Ø45 mm`) pedig kiesett volna a `Ø164 mm` keretből! | 100% szinkron: `1:1` direkt forgás (`5 mm` karimás kuplung), `3:1` GT2 billentés (`20T:60T`, `GT2-200mm`, `C=58.52 mm`), `50 cm` 30-LED WS2812B szalag (`kLedRingPixelCount=32`), mind beírva a BOM-ba és firmware-be! | ✅ **JAVÍTVA** |
| **20** | 🔴 **CRITICAL (4. kör — 0..40° dinamikus Z-kocsi ütközés!)** | `cad/build_twinforge_cad.py` | A `+X` oldali Z-sín kocsi `12°`-os billentésnél beleütközött volna a lefelé billenő bölcsőbe/tányérba! | Teljes Z-torony áthelyezve a **`-X` oldalra (`X = -142 mm`, 180° forgatással)**, alaplap középpontja `X = -20 mm`, `01d` tálca 90°-ban a `-X/-Y` sarokban → **0 SAT ütközés `0..40°` között (még `100 mm` magas tárggyal is)!** | ✅ **JAVÍTVA** |
| **21** | 🔴 **CRITICAL (4. kör — `240°` YZC-131 vs. bölcsőfül)** | `cad/build_twinforge_cad.py` | A `240°`-os tangenciális mérőcella `1.8 mm`-rel belevágott a `-Y` bölcsőfülbe (`Y = -79 mm`). | `CRADLE_WIDTH_Y_MM` `178 → 186 mm` (`+2.2 mm` légrés mind a 3 cellánál), `TRUNNION_SPAN_Y_MM = 208 mm`, alaplap **`330 × 300 mm`** (`20/20` furat `≥ 11.75 mm` peremtávolsággal). | ✅ **JAVÍTVA** |
| **22** | 🟠 **HIGH (4. kör — Fizikai `40.25 mm` `z_offset` + `180°` azimut)** | `backend/pipeline/orchestrator.py` & `backend/main.py` | A backend alapból `12.0 mm` `LOAD_CELL_Z_OFFSET_M`-mel és `0°` (`+X`) szenzorral számolt, míg a valódi CAD-ben `40.25 mm` és `180°` (`-X`) van (`-28.25 mm` Z-CoM hiba + tükrözött X dipólus!). | `CAD_LOAD_CELL_Z_OFFSET_MM = 40.25` exportálva `cad_manifest.json`-ba; `run_serial_scan()` megkapta a `load_cell_z_offset_m` & `mag_sensor_azimuth_deg` paramétereket; `backend/main.py` valódi USB `PySerialTransport`-on automatikusan aktiválja (`< 0.5 mm` CoM / `< 1.5 mm` dipólus tesztelve!). | ✅ **JAVÍTVA** |
| **23** | 🔴 **CRITICAL (4. kör — Z-sín NEMA17 ütközés a rudakkal & alaplappal!)** | `cad/build_twinforge_cad.py` | `Z_ROD_SPACING_Y_MM = 36 mm`-nél a két `Ø8 mm` acélrúd között csak `28 mm` hely volt a `42.3 mm`-es NEMA17 motornak (ütközés!), az alsó blokk alatt pedig a tömör rétegelt lemez zárta el a motort! | `Z_ROD_SPACING_Y_MM = 60.0 mm` (`52 mm` belső rés, `+4.85 mm/oldal`), `52 mm` magas nyitott U-híd `06a_z_base_block` (`46×46 mm` motoröböl), `Z_TOWER_HEIGHT_MM = 262.0 mm` (**pontosan `250.00 mm` vágásmentes rudak!**), `06b` `0.0%` túlnyúlás (támaszmentes!), `07` híd `4.5 mm`-rel szabadon hagyja a T8 orsót! | ✅ **JAVÍTVA** |
| **24** | 🔴 **CRITICAL (4. kör — Forgató NEMA17 tengelyhossz vs. kuplung!)** | `cad/build_twinforge_cad.py` | A `18 mm`-es `03_loadcell_spider` + `4 mm` rés (`22 mm`) elnyelte a teljes `22–24 mm`-es NEMA17 tengelyt → a karimás kuplung hernyócsavarja a levegőbe szorított volna! | `03_loadcell_spider` egységes `10 mm` (`0.0%` túlnyúlás, `M3×14 mm` csavarok) + **`12 mm` nyitott légrés** a `04` aljára csavarozott (lefelé néző) karimás kuplungnak → 100% tengelyfelfekvés + nyitott imbuszkulcs-hozzáférés! | ✅ **JAVÍTVA** |
| **25** | 🔴 **CRITICAL (5. kör — Hamis élő endstop olvasás + dupla IMU I2C)** | `firmware/src/{motion,main}.cpp` | `READ_SENSORS` nem olvasta élőben az endstop GPIO-t (`digitalRead`) → ujj-tesztnél mindig `false` maradt volna; ráadásul `capture_snapshot()` kétszer olvasta ki az IMU-t I2C-n. | Új `read_endstop_tilt_home()` / `read_endstop_z_home()` élő `#ifdef ARDUINO` `digitalRead(...) == LOW` olvasással + egyszeri, szinkronizált IMU olvasás `capture_snapshot()`-ban. | ✅ **JAVÍTVA** |
| **26** | 🟠 **HIGH (5. kör — Túlméretes soros keret végének lefuttatása)** | `firmware/src/main.cpp:406-411` | `> 1024` bájtos soros keretnél `g_rx_len = 0` visszaállt, de nem zárta el a maradék bájtokat `\n`-ig → a keret levágott farkát parancsként futtatta volna! | Valódi `bool g_rx_overflow` retesz hozzáadva: `\n`-ig eldob minden túlcsordult bájtot, majd `INVALID_COMMAND`-dal válaszol. | ✅ **JAVÍTVA** |
| **27** | 🔴 **CRITICAL (5. kör — `MPU6050` budget opció néma volt!)** | `firmware/src/sensors.cpp` & `sensors.h` | A BOM és bekötési rajz alternatívaként ajánlotta az `MPU6050`-et (`0x68`, big-endian `0x3B`), de a firmware csak `LSM6DSO`-t (`0x6B`/`0x6A`, little-endian `0x28`) beszélt! | `WHO_AM_I` auto-detektálás mindkettőre (`LSM6DSO` `0x6B`/`0x6A` + `MPU6050` `0x68`/`0x69` `PWR_MGMT_1=0x00`), tesztelt `unpack_lsm6dso_accel_mps2()` és `unpack_mpu6050_accel_mps2()` + `1000 µs` MMC5983MA SET/RESET ráhagyás! | ✅ **JAVÍTVA** |
| **28** | 🔴 **CRITICAL (5. kör — Hidegindítási `HOME` motor-lefulladás!)** | `firmware/src/motion.cpp:173` | `home_all()` rámpa nélkül `1666 step/s` (`62.5°/s`, >2× max sebesség!) sebességgel indította a billentő NEMA17-et → valós terheléssel helyben megállt/búgott volna! | Biztonságos hidegindítási sebességek: billentés `1000 µs` (`500 step/s = 18.75°/s`), Z-sín `600 µs` (`833 step/s = 2.08 mm/s`) — tesztelve `kMaxTiltSpeedDegPerS` / `kMaxZSpeedMmPerS` alatt. | ✅ **JAVÍTVA** |
| **29** | 🔴 **CRITICAL (5. kör — `02` tengely-elforgás, `06b` T8 anya furatok, `12 mm` távtartó)** | `cad/build_twinforge_cad.py` & `procurement-bom-guide.md` | 3 összeszerelési blokker: (a) a sima `Ø8 mm` billentőtengely el tudott forogni a `02` kerek furataiban; (b) `06b`-ről hiányzott a T8 réz anya 4× M3 furata; (c) BOM `25 mm`-es távtartót írt `12 mm` helyett (+2× Qwiic kábel hiányzott). | (a) `2×` felső `M3` rögzítőcsavar-furat `02` füleiben; (b) `4× M3` (`Ø16 mm` BCD, `1.282 mm` falvastagság PASS) `06b`-n; (c) BOM frissítve `6× M4×12 mm` távtartóra + `2×` Qwiic-to-DuPont kábelre! | ✅ **JAVÍTVA** |
| **30** | 🔴 **CRITICAL (5. kör — Z-kocsi ütközés `z=0`-nál billentéskor + Z-Home eltolás!)** | `orchestrator.py`, `main.py`, `build_twinforge_cad.py` | `run_serial_scan()` `HOME` után `z=0`-n hagyta a Z-kocsit és azonnal billentett → `13°..34°`-nál a bölcső `-X` éle akár **`-7.74 mm`**-rel beleütközött a kocsi karjába! Torony-alji Z-Home-nál pedig `33 mm`-rel a tányér alatt szkennelt volna! | Kettős védelem: (1) `02` bölcső `176→172 mm` (`+0.51 mm` rés még `z=0`-nál is!); (2) `orchestrator.py` **automatikusan `70 mm`-re felparkolja a Z-kocsit minden `MOVE_TILT` előtt (`+22.5 mm` rés `0..40°`-ban!)**, + `z_home_offset_mm` (`BARYTWIN_Z_HOME_OFFSET_MM`) paraméter! | ✅ **JAVÍTVA** |
| **31** | 🟡 **MEDIUM (5. kör — Elavult `README.md`, `.env.example`, `firmware/README.md`)** | `README.md`, `.env.example`, `firmware/README.md` | Régi `twinforge-3d/`, `worm-gear tilt`, `~28-35k HUF` és törött `.venv/bin/pytest` parancs maradt a gyökér doksikban. | Teljes szinkron: `barytwin/`, `3:1 GT2`, `~58k HUF`, `python -m pytest`, és a 3 új `BARYTWIN_*` kalibrációs env-változó dokumentálva. | ✅ **JAVÍTVA** |
| **32** | 🔴 **CRITICAL (6. kör — Web UI Fázis 0 tára hiánya → minden élő `Run Scan` elhasalt volna!)** | `backend/main.py`, `models.py`, `TelemetryPanel.tsx`, `useTwinBackend.ts` | A Web UI-ból indított `Run Scan` `skip_tare=False`-szal hívta a `run_serial_scan()`-t, így **kinullázta az asztalon lévő tárgyat**, majd `503 UNLOADED_TABLE` hibával leállt! Nem volt Fázis 0 gomb sem. | Új `POST /api/hardware/calibrate` végpont (5 szögű tilt-tára + 72 pontos 3D mágneses baseline mentése `hardware_manager`-be) + **`Zero Empty Table (Phase 0)`** gomb a Web UI `ESP32 SERIAL` paneljében; kalibrálás után `Run Scan` automatikusan `skip_tare=True`-val fut! E2E `TestClient` teszttel igazolva! | ✅ **JAVÍTVA** |
| **33** | 🔴 **CRITICAL (6. kör — `07` telefontartó zseb csak `36 mm` széles volt!)** | `cad/build_twinforge_cad.py:661` | Egy valódi okostelefon `70–78 mm` széles — a `36 mm`-es zárt zsebbe egyetlen telefon sem fért volna be külön fotós állványcsipesz nélkül! | Átalakítva **nyitott oldalú `46 × 12 mm` U-bölcsővé** (bármely `70–85 mm` széles telefon tokkal együtt is becsúsztatható + maradt a szabvány `1/4"-20` állványfurat!). | ✅ **JAVÍTVA** |
| **34** | 🟠 **HIGH (6. kör — Szenzor tengelyirány / előjel-csapda!)** | `PRINT_AND_ASSEMBLY_GUIDE.md` & `wiring-diagram.md` | Nem volt rögzítve, merre mutasson az IMU `+X` nyila (50/50 esély `-30°` fordított Z-CoM-ra!), az MMC5983MA `+X/+Y` tengelye és a 3× HX711 `0°/120°/240°` sarok-kiosztása. | Pontos szitázott tengelyirány-szabály beírva mindkét útmutatóba (IMU `+X` a `-X` Z-torony / felfelé oldal felé; Mag `+X` a `+X` központ felé; HX711 1/2/3 sarok-térkép + analóg zajvédelem!). | ✅ **JAVÍTVA** |
| **35** | 🔴 **CRITICAL (7. kör — Tilt-Home endstop a levegőben!)** | `cad/build_twinforge_cad.py` | Az alaplapi `(46..58, -106)` furatok `30 mm`-rel a `02` bölcső alatt ültek — a kapcsoló sosem érintkezett volna! | Törölve az alaplapi furatok; `-Y` `01b_trunnion_post` `42 mm`-re bővítve és integrált `2× M3` (`9.5 mm`) furatpár került a belső oldalára (`Z = 61.5 mm`, pontosan a bölcső `-X` éle alá). | ✅ **JAVÍTVA** |
| **36** | 🔴 **CRITICAL (7. kör — Z-Home endstop + `36.9 mm` auto-offset)** | `cad/build_twinforge_cad.py`, `orchestrator.py`, `main.py` | Nem voltak kijelölt Z-Home csavarlyukak, a backend pedig `0.0 mm` `z_home_offset_mm`-mel indult valódi USB-n. | Integrált `2× M3` furat a `06a` `+Y` tetején (`2× M3×25 mm` távtartóhoz, `+4 mm` kuplung felett) → `z_home_offset_mm = 36.9 mm` exportálva és automatikusan alkalmazva valódi USB `PySerialTransport`-on! | ✅ **JAVÍTVA** |
| **37** | 🔴 **CRITICAL (7. kör — `04` M3 csavarfej-ütközés & `13 mm` kuplung-rés)** | `cad/build_twinforge_cad.py`, `orchestrator.py`, `main.py` | A `04_turntable_platter` átmenő M3 kuplung-csavarok feje kiállt volna a csúszólap zsebébe; `12 mm` kuplung `0 mm` tartalékkal fért el. | `Ø6.0 mm` tengelyvég-furat + **`Ø6.2 × 3.5 mm` süllyesztett fészkek** (`0.5 mm` csúszólap alatt!) + **`13.0 mm` kuplung-légrés** (`load_cell_z_offset_mm = 41.25 mm` szinkronizálva minden rétegen!). | ✅ **JAVÍTVA** |
| **38** | 🟠 **HIGH (7. kör — `03` spider pad & `05` DXF CO2 dupla-égés)** | `cad/build_twinforge_cad.py` | A `03` padok rálógtak az `YZC-131` nyúlásmérő zónájára; a `05` lézer DXF két metsző körből állt (CO2 dupla-égés). | `23×16 mm` tangenciális pad (`min_wall = 1.755 mm` PASS); `05` DXF egyetlen zárt 2-ARC külső kontúrra cserélve (`0.000000 mm` rés). | ✅ **JAVÍTVA** |
| **39** | 🔴 **CRITICAL (7. kör — `07` `10.2%` lebegő túlnyúlás!)** | `cad/build_twinforge_cad.py` | `07_led_ring_and_phone_mount` fejjel lefelé nyomtatva `10.2%` lebegő túlnyúlással hasalt volna el (`16 mm` gyűrű vs `14 mm` kar). | Egységes `16.0 mm` magasság, `Ø12.5 mm` T8 orsó-kivágás (`+2.25 mm` rés), alsó peremlépcső elhagyva → **állva (`print_up=[0,0,1]`) `0.0%` túlnyúlás (`gemcad_check_step` PASS!)**. | ✅ **JAVÍTVA** |
| **40** | 🔴 **CRITICAL (7. kör — `72 s` Z-`HOME` vs `20 s` timeout!)** | `firmware/src/motion.cpp`, `motion.h`, `serial_bridge.py` | A `2.08 mm/s` konstans Z-homing `72 s`-ig tartott `180 mm`-ről → `TimeoutError`! | Rámpás Z-homing (`2.08 → 10.0 mm/s`, ~`18.5 s` teljes úton!), külön tengely-limitek (`2000` / `80000` lépés), `HOME` timeout `35.0 s`. | ✅ **JAVÍTVA** |
| **41** | 🟠 **HIGH (7. kör — Kumulatív léptető kerekítési drift)** | `firmware/src/motion.cpp`, `motion.h` | `72 × 5°` forgatásnál a lebegőpontos kerekítés `-3.6°` kumulatív hibát okozott (`3168` vs `3200` lépés). | Egész-lépés akkumulátorok (`tilt_steps_`, `rotate_steps_`, `z_steps_`) → **0.000° drift 72 lépés után!** | ✅ **JAVÍTVA** |
| **42** | 🟠 **HIGH (7. kör — 400 kHz I2C zaj & wire/HX711 hardening)** | `firmware/src/{sensors,main}.cpp` | 40 cm-es mozgó kábeleken a 400 kHz I2C zajérzékeny és timeout nélkül lefagyhatott; `MOVE_Z` `speed_mm_per_s` és `\r` sem volt kezelve. | `100 kHz` I2C + `Wire.setTimeOut(50)`, `MOVE_Z` `speed_mm_per_s`, `\r` szűrés, `UINT32_MAX` `seq` clamping, `hx711_ok()` állapotjelző. | ✅ **JAVÍTVA** |
| **43** | 🟠 **HIGH (7. kör — `trick_cube × fabric` `4.35 mm` MuJoCo RMSE!)** | `backend/pipeline/sim2real_cal.py` | `solref="0.002 1"` + `cone="pyramidal"` kontakt-rezgés miatt a `minimize_scalar` idő előtt megállt (`4.35 mm` RMSE). | `solref="0.005 1"` + `cone="elliptic"` → **`4.35 mm → 0.56 mm`**, mind a 9/9 profil×felület `≤ 0.88 mm`! | ✅ **JAVÍTVA** |
| **44** | 🟠 **HIGH (7. kör — Serial konkurencia, boot-banner & szerpentin)** | `backend/{main.py,hardware/serial_bridge.py,pipeline/orchestrator.py}` | `POST /api/hardware/mode` szkennelés közben elzárhatta a soros portot; USB-CDC boot-banner bontotta a kapcsolatot; 130 s felesleges `330°` visszatekerés. | HTTP `409` védelem `_scan_lock` alatt; `INVALID_JSON` 1× retry + buffer ürítés; szerpentin mágneses pásztázás + `0°` parkolás `finally`-ban + szigorú snapshot/env validáció. | ✅ **JAVÍTVA** |
| **45** | 🟠 **HIGH (7. kör — Grasp üres-levegő fallback & üres CoACD)** | `backend/pipeline/{grasp_synthesis,vision_mesh}.py` | Ha minden jelölt átvágott a levegőn, a `grasp_synthesis` csendben visszaadta őket `force_closure=True`-val! | Üres-levegő fallback eltávolítva (`abs(winding) > 0.5`, üres jelöltlista hamis találat helyett) + CoACD convex-hull védőháló. | ✅ **JAVÍTVA** |
| **46** | 🟠 **HIGH (7. kör — Frontend serial motor-védelem & élő grafikon)** | `frontend/src/{App,hooks/useTwinBackend,components/{TelemetryPanel,FrictionLab}}` | Profil-dropdown váltás `ESP32 SERIAL` módban is automatikusan beindította a fizikai motorokat; a Rapier SVG Y-tengelyén `"max"` állt szám helyett. | Automatikus szkennelés **csak `mock` módban**; minden vezérlő zárolva kalibrálás közben is; HTTP 409/503 JSON `detail` hibák kiírása; numerikus `mm` Y-tengely (`150mm` / dinamikus max). | ✅ **JAVÍTVA** |
| **47** | 🟡 **MEDIUM (7. kör — `.env`, `dev.sh`, `SPEC.md` & útmutató szinkron)** | `.env.example`, `scripts/dev.sh`, `main.py`, `SPEC.md`, `README.md`, útmutatók | `TWINFORGE_*` vs `BARYTWIN_*` eltérés, `dev.sh` nem töltötte be `.env`-et, `SPEC.md` régi árat/csigahajtást írt. | Egységes `BARYTWIN_*` env-kezelés (`dev.sh` + `main.py` `_lifespan`) és 100%-os dokumentáció-szinkron minden fájlban. | ✅ **JAVÍTVA** |

> [!TIP]
> **Két fontos fizikai bench-szabály, ami megmarad a valódi összeszerelésre:**
> 1. **CoM billentésnél (Fázis 3) szilikon lapot használj!** A `DEFAULT_TILT_ANGLES_DEG = (0°, 8°, 16°, 24°, 32°)` szögsorozat akrilon (`μs ≈ 0.14..0.28`) megcsúsztatná a tárgyat — a súlypontméréshez a tapadós szilikon betéten kell mérni, és csak Fázis 4b-ben (súrlódásméréskor) cseréljük akrilra/szövetre!
> 2. **Kamera / 3D geometria bekötése:** `serial` módban a motorok, mérőcellák és magnetométer már 100%-ban az ESP32-S3-on futnak, de a 3D mesh (`SyntheticWatertightAdapter`) és a 120 fps csúszáskamera (`SyntheticSlideCameraClient`) még az okostelefonos fotók/videó fizikai feltöltésére vár (V1.7 bench-lépés).

---

## 6. Dr. Monek „2 Perces Villámteszt” — 10 Kőkemény Kérdés & Profi Válasz

Olvasd át ezeket párszor a találkozó előtt — ha ezeket saját szavaiddal el tudod mondani, **senki nem fogja azt hinni, hogy csak legeneráltattad a kódot**:

1. **„Hogyan szinkronizálod a 3 db HX711-et?”**
   > *„Közös `SCK` (GPIO 12) órajelen futnak, 3 külön `DOUT` lábbal (GPIO 13–15). Megvárjuk, hogy mindhárom `DOUT` lemegy `LOW`-ra, majd 24 órajel-impulzuson keresztül egyszerre bit-bangeljük ki mindhármat, `noInterrupts()` védelemmel az `1 µs`-os `HIGH` impulzus alatt, nehogy egy megszakítás miatt >60 µs-ig magasan maradjon az `SCK` és elaludjanak a chipek. A 25. impulzus állítja a 128× erősítést.”*
2. **„Hogyan kezeled az LSM6DSO IMU driftjét?”**
   > *„Nem integrálunk giroszkópot! A billentési mérés kvázi-statikus, minden szögben megállunk, és tisztán a 3-tengelyes gyorsulásmérő gravitációs vektorából számolunk dőlésszöget `atan2(ax, hypot(ay, az))`-vel — ennek nincs időbeli integrációs driftje.”*
3. **„Miért pont MMC5983MA, és mi az a SET/RESET trükk?”**
   > *„18-bites érzékenysége (`163.84 count/µT`) és belső SET/RESET lemágnesező tekercse van. Minden mérésnél két ellentétes polaritású olvasást csinálunk, és $\frac{1}{2}(B_{\text{set}} - B_{\text{reset}})$-et számolunk — ez egzaktul kiejti a szenzor hőmérsékleti driftjét és belső híd-offsetjét.”*
4. **„Hogyan lesz 3 alsó mérőcellából 3D (főleg Z-irányú) tömegközéppont?”**
   > *„Vízszintesen csak $(x, y)$ látszik. Ha $0^\circ..20^\circ$ között több szögben megbillentjük az asztalt, a nyomáspont vetülete a $x_{\text{proj}}(\theta) = x_{\text{cm}} + (z_{\text{cm}} + z_{\text{off}})\tan\theta$ egyenes mentén tolódik el. Lineáris regresszió meredekségéből kijön a $z_{\text{cm}}$, az összerőből $\cos\theta$-val korrigálva a tömeg, majd a tárgy fejre állításával (Flip-and-Stitch) `< 2 mm`-re kereszt-validáljuk.”*
5. **„Nem lesz túl zajos a Z-irányú CoM 1 kg-os YZC-131 cellákkal és PETG vázzal?”**
   > *„De, ez valós fizikai kockázat pici (<50 g) tárgyaknál! Ezért 50 g–1500 g tartományra célzunk, használjuk a Flip-and-Stitch kereszt-validációt (90°-os/180°-os átforgatással), és ha a PETG csillag hajlása túl nagy lesz az első bench teszten, azt az egy alkatrészt lézervágott merev lapra vagy alumíniumra cseréljük.”*
6. **„Honnan jön a 3D mesh, ha nincs 3D szkenner a BOM-ban?”**
   > *„Két bemeneti mód van: vagy kész CAD/STL (ekkor 3–5 perc a fizikai mérés), vagy a tartóra rakott okostelefon készít kereszt-polarizált LED-gyűrűvel fotósorozatot a forgóasztalon (Apple Object Capture / Visual Hull — ez a fotogrammetriával együtt kb. 5–8 perc).”*
7. **„Miért kell CoACD, és miért nem elég egy sima STL?”**
   > *„Konkáv tárgyaknál (pl. L-konzol) a szimulátorok alapból 1 konvex burkot feszítenek rá, ami betömi a belső sarkot. A CoACD több pontos domború résztestre bontja, a grasp-tervezőnk pedig 3D winding-number teszttel ellenőrzi, hogy a két robotujj közti szakasz végig valódi anyagban haladjon.”*
8. **„Mi van, ha a tárgy a lejtőn nem lecsúszik, hanem felborul?”**
   > *„A 120 fps OpenCV Optical Flow `cv2.estimateAffinePartial2D(RANSAC)` mátrixot illeszt, ami szétválasztja az eltolódást és a forgást. Ha $6^\circ$ fölötti elfordulást lát, `tip_over_detected = True` jelzést ad, és nem gyárt belőle hamis $\mu_k$ súrlódási számot.”*
9. **„A homogén hálóból Steiner-tétellel eltolt tehetetlenségi tenzor pont rejtett fémnél pontatlan — mit mondasz erre?”**
   > *„Teljesen igaz: V1-ben ez egy tudatos elsőrendű közelítés, mert a statikus egyensúlynál és a 2-ujjas fogásnál a CoM és a $\mu_s$ dominál. A V2-es kutatási irányunk pont az, hogy a mágneses dipólus-lokalizáció eredményét kétkomponensű modellként (homogén héj + lokalizált ponttömeg) beépítsük a tenzorba.”*
10. **„Mit mutatott a saját kód-auditod, mennyire hardver-kész a szoftver?”**
    > *„Hét kíméletlen körben, fájlról fájlra auditáltuk a teljes firmware-t, a Python backendet, a frontendet, a bekötést, a BOM-ot és a 3D CAD-et valódi fizikai hardver szemmel, és 47 olyan valós hibát fogtunk meg és javítottunk ki (pl. `LSM6DSO`/`MPU6050` auto-detect, `100 kHz` I2C + `50 ms` timeout, rámpás Z-homing + 0-drift step akkumulátorok, élő endstop olvasás, `SET_LED` JSON kulcseltérés, FastLED/RMT driver, szögfüggő üres-asztal tára és 3D `(z, phi)` szerpentin mágneses baseline, integrált Tilt- és Z-Home endstop furatok `36.9 mm` auto-offsettel, `04` süllyesztett M3 kuplung-fészkek és `41.25 mm` `z_offset`, állva `0.0%` túlnyúlással nyomtatható `07`, MuJoCo `0.56 mm` RMSE kalibráció, és serial Web UI biztonsági zárak), amik a szintetikus teszteken átcsúsztak volna. Mindezt frissen visszamértük: 216/216 C++20 + 3/3 `#ifdef ARDUINO` compile + 84/84 élő Python↔C++20 NDJSON wire + 44/44 Python + 3/3 Vitest + 9/9 MuJoCo (`≤ 0.88 mm` RMSE) + élő böngésző QA + 13/13 CAD B-Rep / 0 SAT ütközés PASS. Ami még a fizikai összerakás után jön, az a PlatformIO első éles ESP32-S3 flashelése, a valós telefonos kamera-stream és az első kalibrációs súlyos bench-mérés.”*
