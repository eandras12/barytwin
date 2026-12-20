---
title: "Spiral 3 Stage D — Adversarial Critic Audit"
status: active
last_updated: 2026-12-20
tags: [twinforge, review, stage-d, critic, spiral-3]
---

# Spiral 3 — Stage D Adversarial Critic Audit

Vissza: [[00-MOC-Project-Hub]] | Kapcsolódó napló: [[2026-12-20-devlog]]

## Összegzés

| Súlyosság | Darabszám | Érintett területek |
| :--- | :---: | :--- |
| **CRITICAL** | **2** | Serial `port` validáció hiánya (tetszőleges eszköz/PTY megnyitása); cirkuláris/hamisított `mu_s_cv` és `mu_k_cv` fallback az OpenCV Optical Flow-ban |
| **HIGH** | **4** | `PySerialTransport` framing/exception/lifespan hiányosságok + handshake nélküli `connected=True`; Optical Flow tip-over hamis `slip_detected` + edge-case hiányok; Gemini untrusted LLM kimenet (`bool("false") -> True`, string szétbontás, korlátlan hossz); Frontend `switchHardwareMode` / `refreshPorts` race condition & 1-portos reconnect UX |
| **MEDIUM** | **3** | `LoopbackEsp32Transport` vs. `firmware/src/main.cpp` `STOP`/`FAULT` eltérés + `NaN` JSON szerializáció + 1.5s vs 5.0s timeout; `FrictionLab` Optical Flow stale-surface jelzés hiánya; Backend/Frontend típus-szerződés eltérések |
| **LOW** | **2** | Mobil `390×844` apró zsúfolódási kockázatok (`TelemetryPanel`, `FrictionLab`, `AiInspectorCard`); `OpenCvStreamCameraClient` paraméter- és forrás-ellenőrzés hiánya |

---

## CRITICAL Találatok

### CRIT-01: Validálatlan `port` paraméter a `POST /api/hardware/mode` végponton (tetszőleges eszköz / PTY megnyitása)
- **Fájlok és sorok:** `backend/main.py:130-167`, `backend/hardware/serial_bridge.py:128-133`
- **Hiba leírása:**
  A `HardwareModeManager.set_mode()` a kliens által küldött `req.port` stringet mindennemű allowlist-, útvonal- vagy prefix-ellenőrzés nélkül adja át a `PySerialTransport(port=port)` → `serial.Serial(port=port, ...)` hívásnak.
  POSIX/macOS rendszereken a `pyserial` `os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)` hívással nyitja meg az adott útvonalat, majd `tcgetattr`/`tcsetattr` módosítást végez rajta. Ennek következtében bármely kliens (pl. helyi böngészőből) megnyithat:
  - aktív felhasználói terminál PTY-kat (`/dev/ttys000`, `/dev/tty`), elállítva azok `termios` / baudrate beállításait és I/O-t eltérítve,
  - path traversal jellegű útvonalakat (`/dev/../...`),
  - vagy nem-ESP32 Bluetooth/modem eszközöket (`/dev/cu.Bluetooth-Incoming-Port`), amelyeket a `serial.Serial` sikeresen megnyit, így a szerver hamisan `connected: true`, `mode: "serial"` állapotba kerül.
- **Konkrét javítási javaslat:**
  1. A `HardwareModeManager.set_mode()`-ban a `PySerialTransport` példányosítása **előtt** szigorú `port` validáció kötelező:
     - Elsődleges szabály: a kért `port` szerepeljen a `list_serial_ports()` által aktuálisan felderített eszközök között, **ÉS** illeszkedjen szigorú USB-CDC soros port allowlist regexre (pl. `^(/dev/(cu|tty)\.(usbmodem|usbserial|SLAB_USBtoUART|wchusbserial)[A-Za-z0-9._-]+|/dev/tty(USB|ACM)[0-9]+|COM[1-9][0-9]*)$`), elutasítva a `..`, null-byte és nem-soros `/dev/ttys*` / `/dev/tty` útvonalakat.
     - Érvénytelen port esetén azonnal térjen vissza `mode="mock"`, `connected=False`, `fallback_used=True` válasszal anélkül, hogy meghívná a `serial.Serial`-t.
  2. Adjunk hozzá unit tesztet a `test_spiral_3.py`-ba, amely igazolja, hogy `/etc/passwd`, `/dev/tty`, `/dev/ttys000` és `../../dev/cu.usbmodem1` elutasításra kerül és `PySerialTransport` meg sem hívódik.

### CRIT-02: Cirkuláris / hamisított `mu_s_cv` mérés és fabrikált `mu_k_cv` fallback az OpenCV Optical Flow-ban
- **Fájlok és sorok:** `backend/pipeline/friction_tracker.py:31-32, 71-84, 170-180`, `backend/pipeline/orchestrator.py:187-194`
- **Hiba leírása:**
  A `track_incline_optical_flow()` függvény bemenetként megkapja a ground-truth `mu_s_hint` és `expected_slip` paramétereket, majd a 176–180. sorokban ezt hajtja végre:
  ```python
  if expected_slip and slip_detected:
      slip_onset_angle_deg = math.degrees(math.atan(max(0.01, float(mu_s_hint))))
  else:
      slip_onset_angle_deg = float(test_angle_deg)
  mu_s_cv = math.tan(math.radians(slip_onset_angle_deg))
  ```
  **Empirikus bizonyíték (lefuttatva ugyanazon a 48 képkockás videón):**
  - `mu_s_hint=0.28` → `mu_s_cv=0.28`
  - `mu_s_hint=0.99` → `mu_s_cv=0.99`
  A `mu_s_cv` tehát **egyáltalán nem** az OpenCV Optical Flow-ból számolódik, hanem `tan(atan(mu_s_hint)) == mu_s_hint` azonossággal visszatükrözi a bemeneti hint-et! Továbbá:
  - Ha `p0 is None` (textúrázatlan képkocka, `tracked_features=0`, `confidence=0.0`, 71–84. sorok) vagy `not slip_detected` / `tip_over_detected` (173–174. sorok), a kód hamis `mu_k_cv = mu_s_hint * 0.85` és `mu_s_cv = mu_s_hint` számokat gyárt ahelyett, hogy `None`-t adna vissza.
  - Állandó `test_angle_deg` mellett rögzített 48 képkockából fizikailag csak a gyorsulás ($a \to \mu_{k,\text{cv}}$) mérhető közvetlenül; $\mu_{s,\text{cv}}$ csak akkor mérhető valódi CV-vel, ha képkockánként növekvő dőlésszög-vektor (`frame_angles_deg`) mentén detektáljuk a csúszás megindulási képkockáját.
- **Konkrét javítási javaslat:**
  1. **Töröljük** az `expected_slip` és `mu_s_hint` paramétereket a `track_incline_optical_flow()` aláírásából (0 ground-truth szivárgás a CV modulba!).
  2. A `backend/models.py:OpticalFlowResult`-ban `slip_onset_angle_deg`, `mu_s_cv` és `mu_k_cv` legyenek `Optional[float] = None` (ez már pontosan egyezik a `frontend/src/types/twin.ts:139-141` típussal!).
  3. Két tiszta megoldás közül válasszuk a következőt:
     - **A opció (ajánlott):** Adjunk opcionális `frame_angles_deg: Optional[Sequence[float]] = None` paramétert. Ha meg van adva (rámpa-felfutás), az első olyan képkocka szögéből számoljuk a `slip_onset_angle_deg`-et és `mu_s_cv = tan(theta_onset)`-et, ahol a CV elmozdulás átlépi a küszöböt. Ha fix szögű klippet mérünk (`frame_angles_deg is None`), `slip_onset_angle_deg = None` és `mu_s_cv = None` (őszinte mérnöki kimenet: fix szögű csúszásból csak $\mu_{k,\text{cv}}$ mérhető).
     - Sikertelen követésnél (`p0 is None`), no-slipnél vagy borulásnál (`tip_over_detected=True`) `mu_k_cv = None` legyen a hamis `mu_s_hint * 0.85` helyett.

---

## HIGH Találatok

### HIGH-01: `PySerialTransport` framing/exception/lifespan hiányosságok és handshake nélküli `connected=True`
- **Fájlok és sorok:** `backend/hardware/serial_bridge.py:128-158`, `backend/main.py:144-167`
- **Hiba leírása:**
  1. **Handshake hiánya (`backend/main.py:145-155`):** A `HardwareModeManager.set_mode()` megnyitja a portot és azonnal `connected=True`, `mode="serial"` státuszt ad vissza, anélkül hogy akár egy `READ_SENSORS` pinggel ellenőrizné, valóban TwinForge ESP32-S3 firmware válaszol-e a porton.
  2. **Csonkolt NDJSON keret deszinkronizáció (`serial_bridge.py:150-153`):** A `self._ser.readline(MAX_FRAME_BYTES)` ha `MAX_FRAME_BYTES` bájt után sem lát `\n`-t, csonkolt választ ad vissza, a keret maradékát pedig a pufferben hagyja, ami minden következő RPC-t elront. Ellenőrizni kell a záró `\n` meglétét, és ha hiányzik, `SerialRpcError`-t kell dobni (plusz `reset_input_buffer()`).
  3. **Kezeletlen `serial.SerialException` / `UnicodeDecodeError` (`serial_bridge.py:143-153`):** A `write()`, `flush()`, `readline()` és `raw.decode("utf-8", errors="strict")` nyers kivételeket dobhat (USB-CDC boot zaj vagy kábelkihúzás esetén), amelyeket a `SerialRpcError` nem csomagol be egységesen.
  4. **Erőforrás-szivárgás leállításkor (`backend/main.py`):** A FastAPI alkalmazásnak nincs `lifespan` shutdown hookja, így szerver leállításkor a nyitott `hardware_manager.bridge` soros port fájl-leírója nem záródik be explicit módon.
- **Konkrét javítási javaslat:**
  - `PySerialTransport.write_line()` / `read_line()` csomagolja be a `serial.SerialException` és `UnicodeDecodeError` hibákat `SerialRpcError`-ba; `read_line()` dobjon `SerialRpcError`-t, ha a beolvasott bájtfolyam nem `\n`-re végződik (túl hosszú/csonkolt keret).
  - `HardwareModeManager._open_serial_sync()` hívjon `bridge.read_sensors()` handshake-et; ha nem érkezik valid `SerialRpcResponse`, zárja be a transzportot (`bridge.close()`) és essen vissza `mock` módba.
  - FastAPI `lifespan` context managerrel biztosítsuk `hardware_manager._close_bridge_sync()` meghívását leállításkor.

### HIGH-02: Optical Flow tip-over hamis `slip_detected=True` és bemeneti edge-case hiányok
- **Fájlok és sorok:** `backend/pipeline/friction_tracker.py:36-50, 120-165, 183-192`
- **Hiba leírása:**
  1. **Tip-over hamis pozitív `slip_detected`:** A 140–143. sorok a feature-ök súlypontjának euklideszi távolságát (`hypot(dx, dy)`) mérik. Tiszta borulásnál (`slipped=False, tip_over_deg=18.0`), amikor a blokk az alsó-első éle körül billen, a súlypont ~13.36 mm-es köríven mozdul el. Empirikus futtatással igazolva: a tip-over teszt **`slip_detected=True`, `peak_displacement_mm=13.36`, `confidence=0.99`** eredményt ad, holott a tárgy egyetlen millimétert sem csúszott el a lejtőn!
  2. **Korai track-vesztés nincs büntetve a `confidence`-ban (120–121, 183–192. sorok):** Ha a blokk kimegy a képből vagy a feature-ök elvesznek az 5. képkockánál (`len(s_arr) == 5` a 48-ból), a `confidence` csak a 5 pontra számolt $R^2$-et nézi, a `frame_coverage = len(s_arr) / len(gray_frames)` arányt figyelmen kívül hagyja.
  3. **Bemeneti validáció hiánya (36–50. sorok):** `math.isfinite(px_per_m)`, `math.isfinite(test_angle_deg)` és `0 < test_angle_deg < 89.0` nincs ellenőrizve; üres (`0×0`) vagy eltérő méretű képkockákon az OpenCV kezeletlen `cv2.error`-t dob.
- **Konkrét javítási javaslat:**
  - Ha `tip_over_detected` igaz (szögelfordulás > `6.0°`), ne jelölje tiszta csúszásnak (`slip_detected = False`, vagy számoljon lejtő-menti érintkezési pont elmozdulást / különválasztott `motion_regime`-et), és `mu_k_cv = None`.
  - Validáljuk a `frames` dimenzió-egyezőségét, nem-ürességét, valamint `isfinite(px_per_m)` és `0.0 < test_angle_deg < 89.0` feltételeket.
  - A `confidence` képletbe szorozzuk be a `frame_coverage = len(s_arr) / len(gray_frames)` tényezőt.

### HIGH-03: Gemini AI Inspector nem megbízható LLM kimenet típuskonverziós hibái és hossz-korlátok hiánya
- **Fájlok és sorok:** `backend/pipeline/gemini_analyzer.py:34-39, 197-215`, `backend/models.py:160-170`
- **Hiba leírása:**
  1. **`bool("false") == True` biztonsági/logikai hiba (`gemini_analyzer.py:209`):** A `bool(parsed["hidden_metal_alert"])` Pythonban bármely nem-üres stringet (`"false"`, `"0"`, `"no"`) **`True`**-ra konvertál! Empirikusan igazolva: ha a Gemini `"hidden_metal_alert": "false"`-ot ad vissza, a rendszer hamis ferromágneses riasztást aktivál (`True`).
  2. **Stringként kapott `engineering_notes` szétbontása karakterekre (`gemini_analyzer.py:213`):** Ha a Gemini `"engineering_notes": "Single note"` stringet ad vissza lista helyett, a `[str(n) for n in ...]` lista-komprehenzió `['S', 'i', 'n', 'g', 'l', 'e', ' ', 'n', 'o', 't', 'e']` karaktertömböt gyárt.
  3. **Korlátlan LLM string- és listahossz (`models.py:160-170`):** Nincs `max_length` a szöveges mezőkön és nincs maximális elemszám az `engineering_notes` listán; prompt injection vagy hallucináció esetén több tízezer karakteres payload kerülhet a WebSocketre és a UI-ra.
  4. **Törékeny markdown-fence eltávolítás (`gemini_analyzer.py:34-39`):** A `^```...```$` regex elbukik, ha a Gemini a JSON elé vagy mögé magyarázó szöveget ír (pl. `Here is the JSON:\n```json\n{...}\n````).
- **Konkrét javítási javaslat:**
  - Ellenőrizzük szigorúan a típusokat a Pydantic validáció előtt/során: `isinstance(parsed.get("hidden_metal_alert"), bool)` (string `"false"`/`"true"` vagy elutasítva → fallback, vagy explicit parserrel kezelve), `isinstance(parsed.get("engineering_notes"), list)` és minden elem `isinstance(n, str)`.
  - Adjunk `Field(max_length=...)` korlátokat az `AiAnalysisResult` mezőire (pl. `object_category` ≤ 120, `summary` ≤ 800, `engineering_notes` ≤ 8 elem, elemenként ≤ 300 karakter) és csonkoljuk/validáljuk a Gemini választ.
  - A `_strip_json_fences()` használjon `re.search(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL | re.IGNORECASE)` fallbacket.

### HIGH-04: Frontend `switchHardwareMode` / `refreshPorts` race condition és 1-portos reconnect UX zsákutca
- **Fájlok és sorok:** `frontend/src/hooks/useTwinBackend.ts:88-146`, `frontend/src/components/TelemetryPanel.tsx:85-103, 224-262`
- **Hiba leírása:**
  1. **Race condition (`useTwinBackend.ts:88-146`):** Sem a `switchHardwareMode`, sem a `refreshPorts`, sem a kezdeti `bootstrap()` `/api/hardware/ports` hívása nem használ monoton request ID-t vagy `AbortController`-t. Egy lassabb korábbi válasz felülírhatja a frissebb `hardwareStatus` / `hardwareMessage` / `hardwareFallbackUsed` állapotot.
  2. **1-portos csatlakozási zsákutca (`TelemetryPanel.tsx:98-102, 226-248`):** Ha a felhasználó rákattint az `ESP32 SERIAL` gombra mielőtt bedugta volna a kábelt, a kérés `port: null`-lal azonnal `MOCK FALLBACK`-re fut. Ezután ha bedugja az ESP32-t és megnyomja a `Refresh` gombot, a `useEffect` (85–91. sor) kiválasztja az 1 db új portot a `<select>`-ben, de a `<select onChange>` nem hívható meg (nincs másik opció amire átválthatna), külön `Connect` gomb pedig nincs — csak az `ESP32 SERIAL` gomb újbóli megnyomása indít kapcsolódást, ami nem nyilvánvaló, mivel a gomb már aktív/kiemelt állapotban van (`serialPanelOpen === true`).
- **Konkrét javítási javaslat:**
  - Használjunk `hwReqSeqRef` számlálót a `useTwinBackend.ts`-ben, és dobjuk el az elavult válaszokat (`if (reqId !== hwReqSeqRef.current) return`).
  - A `TelemetryPanel.tsx` soros port sorában jelenítsünk meg egy kompakt `Connect` gombot (amikor `availablePorts.length > 0` és `!hardwareStatus?.connected`), így 1 detektált portnál is egyértelmű és egykattintásos a csatlakozás.

---

## MEDIUM Találatok

### MED-01: `LoopbackEsp32Transport` vs. `firmware/src/main.cpp` `STOP`/`FAULT` szerződés-eltérés, `NaN` JSON és timeout eltérés
- **Fájlok és sorok:** `backend/hardware/serial_bridge.py:34, 308-313, 368, 394-408`, `firmware/src/main.cpp:71-86`, `firmware/include/protocol_contract.h:18`
- **Hiba leírása:**
  1. A `firmware/src/main.cpp:71-78` szerint a `STOP` parancs `state = IDLE`-be állítja a gépet (törli `is_homed`-ot, `EMERGENCY_STOP` státusszal), míg `FAULT` állapotban minden nem-`STOP` parancs `SENSOR_FAULT`-ot ad vissza. Ezzel szemben a `LoopbackEsp32Transport:308-313` `STOP`-ra `state = "FAULT"`-ba lép, de utána nem blokkolja a parancsokat. A két állapotgép nincs szinkronban.
  2. `json.dumps(frame_dict, separators=(",", ":"))` (`serial_bridge.py:368`) alapértelmezetten `allow_nan=True`, így `move_tilt(float("nan"))` érvénytelen `NaN` JSON-t küld ki a soros portra (amit az ESP32 `ArduinoJson` elutasít).
  3. `serial_bridge.py:395` (`int(resp_seq)`) és `407` (`SerialSensorSnapshot.from_dict(sensors_raw)`) nem kezeli a hibás típusokat (pl. nem-int `seq` vagy nem-dict `sensors`), nyers `ValueError`/`AttributeError`-t dobva `SerialRpcError` helyett.
  4. `DEFAULT_TIMEOUT_S = 1.5` (`serial_bridge.py:34`) rövidebb a `protocol_contract.h:18` `kCommandTimeoutMs = 5000` (5.0s) értékénél — egy valódi `HOME` vagy 180 mm-es `MOVE_Z` művelet 2–4 másodpercig tarthat, így 1.5s-nél tévesen timeoutolna.
- **Konkrét javítási javaslat:**
  - Igazítsuk össze a `LoopbackEsp32Transport` `STOP`/`FAULT` átmenetét a `firmware/src/main.cpp` állapotgépével.
  - Használjunk `json.dumps(..., allow_nan=False)`-ot és validáljuk `math.isfinite()`-tel a lebegőpontos paramétereket.
  - Csomagoljuk a `resp_seq` és `sensors` parsing hibákat `SerialRpcError`-ba.
  - Emeljük `DEFAULT_TIMEOUT_S`-t `5.0`-ra (vagy biztosítsunk parancs-szintű timeoutot, `HOME`/`MOVE_*` parancsokhoz 5.0s-t).

### MED-02: `FrictionLab` OpenCV Optical Flow sáv nem jelzi a felületváltás miatti elavult (stale) adatot
- **Fájlok és sorok:** `frontend/src/components/FrictionLab.tsx:785-853`
- **Hiba leírása:**
  A `Sim2Real` panel (`FrictionLab.tsx:864-868`) megjeleníti a `surface: {sim2realChart.data.surface}` jelvényt, ha a felhasználó más felületet választott a szkennelés óta, de a közvetlenül felette lévő **OpenCV Optical Flow Telemetry** sáv (`785-853`) ezt nem teszi meg. Felületváltáskor (`acrylic` → `silicone`) a Rapier szimulátor már no-slip szilikonra vált, miközben alatta az OpenCV sáv továbbra is jelzés nélkül `SLIP DETECTED` és `μs_cv / μk_cv = 0.280 / 0.223` értéket mutat.
- **Konkrét javítási javaslat:**
  - Ha `selectedSurface !== twin.surface`, jelenítsünk meg egy `surface: {twin.surface}` (vagy `stale: {twin.surface}`) jelvényt az OpenCV LK sáv fejlécében is.

### MED-03: Backend (`models.py`) és Frontend (`types/twin.ts`) típus-szerződés eltérések
- **Fájlok és sorok:** `backend/models.py:152-154, 193`, `frontend/src/types/twin.ts:139-141, 148, 155, 175`
- **Hiba leírása:**
  - `OpticalFlowResult`: backend `float` (kötelező), frontend `number | null` (a `CRIT-02` javításával a backendet célszerű `Optional[float] = None`-ra igazítani).
  - `HardwareModeResponse.fallback_used`: backend `bool` (kötelező), frontend `fallback_used?: boolean` (opcionális).
  - `AiAnalysisResult`: `provider: AiProvider | string` és `friction_risk_level: FrictionRiskLevel | string` kikapcsolja a TypeScript union-ellenőrzést.
- **Konkrét javítási javaslat:**
  - Szinkronizáljuk 1:1-re a Pydantic és TypeScript típusokat (`fallback_used: boolean`, szűk unionok `AiProvider` / `FrictionRiskLevel`, és `Optional[float]` a nullable CV mezőkre).

---

## LOW Találatok

### LOW-01: Mobil `390×844` elrendezési finomítások (`TelemetryPanel`, `FrictionLab`, `AiInspectorCard`)
- **Fájlok és sorok:** `frontend/src/components/TelemetryPanel.tsx:155-165`, `frontend/src/components/FrictionLab.tsx:631-641`, `frontend/src/components/AiInspectorCard.tsx:67-82`
- **Hiba leírása:**
  - `TelemetryPanel.tsx:155`: a fejléc (`flex items-center justify-between`) nem tördelhető (`flex-wrap` nélkül), így hosszú `phaseLabel` (pl. `coacd_decomposition`, `sim2real_calibration`) szűk mobilon összepréselheti a címet.
  - `FrictionLab.tsx:631`: a 3 lebegő HUD badge (`θ`, `θ_crit`, `Δs`) nem tartalmaz `flex-wrap` és `right-2.5` osztályt.
  - `AiInspectorCard.tsx:67,78`: a `model` badge `truncate`-je akkor tud megbízhatóan zsugorodni flex konténerben, ha a szülő `div`-en is szerepel `min-w-0`.
- **Konkrét javítási javaslat:**
  - Adjunk `flex-wrap gap-2`-t a `TelemetryPanel` fejlécre és a `FrictionLab` HUD overlay-re (`right-2.5 flex-wrap`), valamint `min-w-0`-t az `AiInspectorCard` badge konténerre.

### LOW-02: `OpenCvStreamCameraClient` paraméter- és forrás-ellenőrzés hiánya
- **Fájlok és sorok:** `backend/hardware/camera_client.py:215-275`
- **Hiba leírása:**
  Az `OpenCvStreamCameraClient` nem ellenőrzi, hogy `px_per_m > 0`, `frame_count >= 2` és `fps > 0` mielőtt megnyitja a `cv2.VideoCapture`-t. Továbbá ha később REST végponton keresztül lesz bekötve, a tetszőleges fájlútvonalú `source` stringet protokoll-allowlistre (`rtsp://`, `http://`, `https://`, vagy integer device index) érdemes korlátozni.
- **Konkrét javítási javaslat:**
  - Validáljuk a `px_per_m > 0`, `frame_count >= 2`, `fps > 0` feltételeket a `__init__` és `capture_slide_sequence` elején.
