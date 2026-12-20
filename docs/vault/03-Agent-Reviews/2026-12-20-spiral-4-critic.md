---
title: "Spiral 4 — Stage D Adversarial Critic Audit"
status: active
last_updated: 2026-12-20
tags: [twinforge, review, critic, stage-d, spiral-4, firmware, serial, release]
---

# Spiral 4 — Stage D Adversarial Critic Audit

Vissza: [[00-MOC-Project-Hub]] | Kapcsolódó Dev-Log: [[2026-12-20-devlog]]

## Összegzés
A Spiral 4 C++20 firmware, a soros orchestrator (`run_serial_scan`) és a kiadási dokumentáció (`README.md`, `scripts/dev.sh`) független, kíméletlen mérnöki auditja **3 `CRITICAL`**, **4 `HIGH`**, **3 `MEDIUM`** és **2 `LOW`** találatot azonosított. A jelenlegi állapot **nem telepíthető valós ESP32-S3 hardverre**: a firmware `loop()` függvénye egyáltalán nem parsolja a bejövő NDJSON kéréseket (`seq_id` mindig `0`), az I2C szenzorok és a WS2812B LED `#ifdef ARDUINO` alatt is stuboltak, a `run_serial_scan()` pedig a tárgy jelenlétében tárázza le a mérleget, majd csendben hamis mock adatra esik vissza.

| Súlyosság | Darab | Rövid összefoglaló |
| :--- | :---: | :--- |
| **CRITICAL** | 3 | Hiányzó NDJSON request parser `main.cpp`-ben; stubolt I2C/WS2812B driverek `sensors.cpp`-ben; tárgy alatti `tare()` + csendes mock fallback `orchestrator.py`-ban |
| **HIGH** | 4 | Blokkoló stepper/homing WDT & `STOP` nélkül + sebesség/overflow hibák; hiányzó `try...finally` hardver-cleanup; hamisított `0.0 mm` Flip-and-Stitch; hibás `README.md` `clang++` tesztparancs |
| **MEDIUM** | 3 | `LoopbackEsp32Transport` `NaN`/`Inf` áteresztése; `POST /api/hardware/mode` race condition aktív szkennelés közben; `scripts/dev.sh` fél-elhasaló `wait` és árva folyamat kockázat |
| **LOW** | 2 | Elavult V1.2+/Spiral 1 kommentek (`firmware/README.md`, `platformio.ini`); `resp.message` JSON-escaping hiánya |

---

## CRITICAL Találatok

### CRITICAL-01 — `firmware/src/main.cpp:228-245`: A `loop()` nem parsolja a bejövő NDJSON kéréseket (`parse_request_ndjson` hiányzik)
- **Probléma:** A `loop()` beolvassa a soros sort (`Serial.readStringUntil('\n')`), majd **teljesen figyelmen kívül hagyja**: minden beérkező parancs helyett fixen `RpcRequest{seq_id=0, cmd=READ_SENSORS}` fut le. Mivel a `backend/hardware/serial_bridge.py:474-511` `seq_id = 1`-től indul és szigorúan ellenőrzi a válasz `seq` mezőjét, az ESP32-S3 **már az első `READ_SENSORS` handshake-nél `SEQ_MISMATCH` hibával elhasal**, és egyetlen mozgatási/vezérlési parancs (`HOME`, `TARE`, `MOVE_*`, `SET_LED`, `STOP`) sem végrehajtható rajta. Emellett a `Serial.readStringUntil()` hosszkorlát nélkül allokál memóriát (figyelmen kívül hagyva a `kMaxFrameBytes = 1024` korlátot).
- **Javítás:**
  1. Implementálj egy tiszta C++20 `bool parse_request_ndjson(std::string_view line, contract::RpcRequest& out)` függvényt (`firmware/include/firmware_controller.h` + `firmware/src/main.cpp`), amely parsolja a `seq`/`seq_id`, `cmd`, `target_deg`, `target_mm`, `speed_deg_per_s`, `led_brightness`, `led_cross_pol` mezőket, elutasítja a `> kMaxFrameBytes` sorokat és a hibás JSON/ismeretlen parancsokat (`StatusCode::INVALID_COMMAND`, a `seq_id` megtartásával).
  2. Kösd be `loop()`-ba fix méretű (`char rx_buf[kMaxFrameBytes]`) sor-olvasóval (heap-allokáció nélkül).
  3. Adj hozzá host round-trip teszteket a `firmware/test/test_firmware_host.cpp`-be (mind a 8 parancs + hibás JSON + `seq` egyezés).

### CRITICAL-02 — `firmware/src/sensors.cpp:104-204` & `firmware/src/main.cpp:40-48`: Az LSM6DSO, MMC5983MA és WS2812B `#ifdef ARDUINO` alatt is stubolt; az IMU szög nincs bekötve
- **Probléma:**
  1. `SensorHub::read_accel_mps2()` (`sensors.cpp:181-185`) és `SensorHub::read_mag_uT()` (`sensors.cpp:192-195`) **egyetlen sor I2C kódot sem tartalmaz `#ifdef ARDUINO` alatt** — valós ESP32-S3-on mindig a statikus `sim_*` mezőket (`{0, 0, 9.80665}` és `{0, 0, 0}`) adják vissza. Az MMC5983MA SET (`0x09` bit 3) / RESET (`0x09` bit 4) lemágnesezési ciklus nincs implementálva I2C-n.
  2. `SensorHub::set_led()` (`sensors.cpp:197-204`) `#ifdef ARDUINO` alatt `digitalWrite(kLedRingData, HIGH)`-t hív — a WS2812B 800 kHz-es soros protokoll, statikus `HIGH` jeltől nem gyullad fel.
  3. `SensorHub::read_hx711_raw_sync()` (`sensors.cpp:107-142`): ha a 200 ms-os DOUT-ready timeout lejár (pl. szakadt mérőcella), a kód hiba jelzése nélkül kiórázza a 24 bit szemetet. Emellett a 24-bites SCK `HIGH` impulzus nincs interrupt-védett kritikus szakaszban (ESP32-S3 RTOS megszakítás >60 µs-ra `HIGH`-on hagyhatja az SCK-t, ami power-down módba küldi az HX711-et).
  4. `FirmwareController::capture_snapshot()` (`main.cpp:40-48`): a `snap.tilt_deg` mezőbe a parancsolt `motion_.tilt_deg()` értéket írja a `sensors_.read_imu_tilt_deg()` helyett (szembemenve a `protocol_contract.h:244` szerződéssel: `LSM6DSO IMU pitch angle [deg]`).
- **Javítás:**
  1. Implementáld a valós `Wire` (LSM6DSO `OUTX_L_A 0x28..0x2D`) és `Wire1` (MMC5983MA SET/RESET + `TM_M` + 18-bit `0x00..0x06`) olvasást I2C hibakezeléssel (`endTransmission() == 0`, `requestFrom() == expected`), valamint FastLED / RMT vezérlést a WS2812B-hez `#ifdef ARDUINO` alatt.
  2. Az HX711 timeout esetét jelezd vissza (pl. `std::optional` vagy `bool& ok` flag → `StatusCode::SENSOR_FAULT`), és védd az SCK impulzust kritikus szakasszal (`portENTER_CRITICAL` / `noInterrupts()`).
  3. `#ifdef ARDUINO` alatt a snapshot `tilt_deg` értékét az IMU-ból (`sensors_.read_imu_tilt_deg()`) töltsd fel.

### CRITICAL-03 — `backend/pipeline/orchestrator.py:385-388, 478-481` & `backend/hardware/serial_bridge.py:354-374`: Tárgy alatti `bridge.tare()` + csendes `MockHardware` fallback
- **Probléma:**
  1. A `run_serial_scan()` elején (`orchestrator.py:386`) automatikusan lefut a `bridge.tare()`, miközben a mérendő fizikai tárgy **már az asztalon van**. Valódi ESP32-S3-on ez lenullázza a tárgy tömegét (`0 g` vízszintesen, billentéskor negatív értékek!).
  2. Ugyanez történik a mágneses háttérrel (`b_tare_lab_T` a 387. sorban): a tárgy saját dipólusmezője `(phi=0, z=0)` pontban beleég a háttér-kivonásba, eltorzítva a teljes hőtérképet.
  3. A `LoopbackEsp32Transport` (`serial_bridge.py:354-374`) ezt a hibát **elfedi**, mert `TARE`-nál csak `[0,0,0]`-ra állítja `load_cells_g`-t, majd `MOVE_TILT`-nél felülírja a teljes `245 g` objektumtömeggel — így a teszt hamis biztonságérzetet ad.
  4. A legveszélyesebb: az `orchestrator.py:478-481` érvénytelen/üres mérőcella-érték esetén (`not valid_loads`) **csendben, hibaüzenet nélkül lecseréli a valós mérést `hw.measure_upright_tilt_sweep()` szintetikus mock adatra**!
- **Javítás:**
  1. A `TARE` műveletet válaszd le a szkennelésről (pl. külön `POST /api/hardware/tare` üres asztalon, vagy `tare_empty_platter: bool = False` opció), és `run_serial_scan()` ne tárázzon automatikusan tárgy alatt (csak ha nincs tárgy, vagy a tára-offsetet előre elmentettük).
  2. Töröld a csendes mock fallbacket (`orchestrator.py:480-481`): soros módban érvénytelen/üres terhelésnél dobj explicit `SerialRpcError`-t (`"Load cells report zero/invalid mass; verify platter tare and object placement"`).
  3. A `LoopbackEsp32Transport`-ban modellezd korrekten az üres vs. megterhelt asztal tárázását.

---

## HIGH Találatok

### HIGH-01 — `firmware/src/motion.cpp:50-53, 127-194, 220-285` & `firmware/src/main.cpp:60-76, 207-210`: WDT reboot, `STOP` képtelenség mozgás közben, sebesség-korlát és overflow hibák
- **Probléma:**
  1. **ESP32-S3 WDT reboot & megállíthatatlan mozgás (`motion.cpp:131-148`, `166-193`):** Az `execute_profile()` és `home_all()` blokkoló `delayMicroseconds()` ciklusai (akár 10–60 mp!) egyszer sem hívnak `yield()`-et (ESP32-S3 TWDT 5 mp-nél újraindítja az MCU-t!), nem ellenőrzik a soros portot `STOP` parancsra, és mozgás közben nem figyelik a végálláskapcsolókat negatív irányban.
  2. **Felső sebesség-korlát hiánya (`motion.cpp:220-226, 249-255, 277-283`):** Egy véges, de extrém `speed_deg_per_s` (pl. `1e9f`) átjut a validáción, és `half_us = 5 µs` (100 kHz) impulzusokkal megpróbálja meghajtani a NEMA17 motort → azonnali lépésvesztés/stall.
  3. **`INT32_MIN` túlcsordulás (`motion.cpp:50-52`):** `plan_trapezoid_profile(INT32_MIN, ...)` esetén `static_cast<int32_t>(abs_steps64)` túlcsordul és negatív `total_steps`-et ad.
  4. **Állapotgép-eltérés `STOP`-nál:** `main.cpp:62` `STOP` után `SystemState::IDLE`-be lép, míg `serial_bridge.py:421` (`LoopbackEsp32Transport`) `FAULT`-ba.
  5. **Csonkolt JSON (`main.cpp:207-210`):** Ha `snprintf` visszatérési értéke `n >= sizeof(buf)`, a függvény csonkolt, érvénytelen JSON-t ad vissza záró `\n` nélkül.
- **Javítás:**
  - Adj `yield()` + `Serial`/endstop ellenőrzést a lépésciklusokba (vagy használj nem-blokkoló timer/step-tick állapotgépet `loop()`-ból).
  - Vezess be tengelyenkénti `kMax*Speed*` felső korlátot (`std::clamp`).
  - `plan_trapezoid_profile`-ban kezeld `steps == INT32_MIN`-t (`INT32_MAX`-ra clampelve vagy `0`-val visszatérve).
  - Egységesítsd a `STOP` utáni állapotot a firmware és a `LoopbackEsp32Transport` között (`IDLE` + `is_homed = false`, `status = EMERGENCY_STOP`).
  - `format_response_ndjson`-ban `n <= 0 || static_cast<std::size_t>(n) >= sizeof(buf)` esetén add vissza a fallback hiba-JSON sort.

### HIGH-02 — `backend/pipeline/orchestrator.py:385-627`: Hiányzó `try...finally` hardver-helyreállítás a `run_serial_scan()`-ban
- **Probléma:** A 388. sor bekapcsolja a WS2812B LED gyűrűt (`set_led(220, True)`), de **még sikeres futás végén sem kapcsolja ki**. Ha pedig bármelyik RPC (`MOVE_TILT`, `MOVE_Z`, `MOVE_ROTATE`, `READ_SENSORS`) vagy pipeline-lépés kivételt dob a szkennelés közepén, az asztal akár **32°-ra billentve**, a Z-sín felemelve, a léptetőmotorok feszültség alatt és a LED 220-as fényerőn maradnak.
- **Javítás:** Burkolj minden hardveres fázist `try ... finally` blokkba: normál lefutáskor parkolj `0°`/`0 mm`-re és hívd meg `bridge.set_led(0, False)`-t; hiba/megszakítás esetén best-effort módon hívd meg `bridge.set_led(0, False)`-t és `bridge.stop()`-ot (vagy `move_tilt(0.0)` + `stop()`), a másodlagos hibákat elnyelve és logolva.

### HIGH-03 — `backend/pipeline/orchestrator.py:483-505`: Cirkuláris, hamisított Flip-and-Stitch kereszt-validáció
- **Probléma:** A `run_serial_scan()` az upright mérésből kiszámolja `est_com_m`-et, majd abból analitikusan legyártja a zajmentes `flipped_measurements` listát (`_solve_load_cell_forces`), és átadja a `compute_physics_com()`-nak. Ez **matematikai azonosságból garantáltan `0.0 mm` hibát és `passed_validation = True`-t hamisít**, akkor is, ha a valódi upright mérés hibás volt.
- **Javítás:** Ne hamisíts szintetikus flipped mérést soros módban! Vagy vezess be explicit kétfázisú Flip-and-Stitch soros protokollt (felhasználói megfordítás után második mérés), vagy jelöld egyértelműen a modellben/eredményben, hogy egypózú soros mérés történt (`cross_validation_error_mm` nem hazudhat `0.0`-t valós második mérés nélkül).

### HIGH-04 — `README.md:185-190, 67, 136-140`: A dokumentált C++20 firmware tesztparancs nem fordul le (linker hiba), plusz nem létező env változók
- **Probléma:**
  1. A `README.md:185-190`-ben megadott `clang++` parancsból **hiányzik a `-DTWINFORGE_HOST_TEST` és a `firmware/src/main.cpp`**. Élő futtatással ellenőrizve a parancs `exit code 1`-gyel elbukik:
     `Undefined symbols for architecture arm64: FirmwareController::init(), FirmwareController::dispatch_rpc(...), format_response_ndjson(...)`.
  2. A `README.md:67` fastruktúrájából kimaradt `firmware_controller.h`.
  3. A `README.md:136-140` táblázatában szereplő `TWINFORGE_HARDWARE_MODE`, `TWINFORGE_SERIAL_PORT`, `TWINFORGE_BACKEND_HOST` és `TWINFORGE_BACKEND_PORT` változókat sem a `backend/main.py`, sem a `scripts/dev.sh` nem olvassa be.
- **Javítás:**
  - Javítsd a `README.md:185-190` parancsot a `firmware/README.md:59`-ben szereplő működő verzióra (`-DTWINFORGE_HOST_TEST` + `firmware/src/main.cpp`).
  - Egészítsd ki a 67. sort `firmware_controller.h`-val.
  - Vagy kösd be `TWINFORGE_BACKEND_HOST`/`TWINFORGE_BACKEND_PORT` támogatását a `scripts/dev.sh`-ba és jelöld a többi változót `planned` / `.env.example` sablonként, vagy távolítsd el a nem támogatottakat.

---

## MEDIUM Találatok

### MEDIUM-01 — `backend/hardware/serial_bridge.py:362-415, 479`: `NaN`/`Inf` áteresztése a `LoopbackEsp32Transport`-ban és `json.dumps` hívásban
- **Probléma:** A `LoopbackEsp32Transport` tartomány-ellenőrzései (`target < MIN_TILT_DEG or target > MAX_TILT_DEG`) `float("nan")` esetén `False`-t adnak, így `NaN` célpontok átjutnak `OUT_OF_RANGE` nélkül. Emellett a `SerialHardwareBridge._send_rpc` (`serial_bridge.py:479`) alapértelmezett `allow_nan=True`-val hív `json.dumps()`-t, ami szabványtalan `NaN`/`Infinity` JSON-t küldhet az ESP32-S3-nak.
- **Javítás:** Használj `not math.isfinite(target)` ellenőrzést a `LoopbackEsp32Transport`-ban, és `json.dumps(..., allow_nan=False)`-t a `SerialHardwareBridge._send_rpc`-ben (a `ValueError`-t `SerialRpcError`-rá konvertálva).

### MEDIUM-02 — `backend/main.py:137-206, 244-252`: Race condition `POST /api/hardware/mode` és futó soros szkennelés között
- **Probléma:** Ha egy aktív `run_serial_scan()` közben valaki meghívja a `POST /api/hardware/mode` (`mock` vagy új port) végpontot, a `HardwareModeManager.set_mode()` nem ellenőrzi a `_scan_lock`-ot, és lezárja a soros portot a futó szkennelés alól.
- **Javítás:** `POST /api/hardware/mode`-ban ellenőrizd `if _scan_lock.locked(): raise HTTPException(status_code=409, detail="Cannot switch hardware mode while a scan is in progress.")`.

### MEDIUM-03 — `scripts/dev.sh:39-48, 53-75`: Fél-elhasaló `wait` (portütközésnél beragadó szerver) és árva `vite` alfolyamat
- **Probléma:** A script macOS bash 3.2 kompatibilis (nem használ `wait -n`-t), viszont a `wait "${BACKEND_PID}" "${FRONTEND_PID}"` (75. sor) **mindkét** folyamat kilépéséig vár: ha a backend (pl. foglalt 8000-es port miatt) azonnal elhasal, a frontend örökké futva marad hiba nélkül. Emellett `npm run dev` alfolyamatot (`vite`) indít, amelyet a puszta `kill "${FRONTEND_PID}"` macOS-en árván hagyhat.
- **Javítás:**
  - Cseréld a 75. sort macOS bash 3.2 kompatibilis figyelő ciklusra:
    ```bash
    while kill -0 "${BACKEND_PID}" 2>/dev/null && kill -0 "${FRONTEND_PID}" 2>/dev/null; do
      sleep 1
    done
    ```
    Így bármelyik folyamat elhasalásakor az `EXIT` trap azonnal leállítja a másikat és nem-nulla exit kóddal kilép.
  - A `cleanup()`-ban hívd meg `pkill -TERM -P "${FRONTEND_PID}" 2>/dev/null || true` és `pkill -TERM -P "${BACKEND_PID}" 2>/dev/null || true` parancsokat a fő PID lelövése előtt.

---

## LOW Találatok

### LOW-01 — `firmware/README.md:50-52` & `firmware/platformio.ini:3-4, 30`: Elavult V1.2+ / Spiral 1 megjegyzések
- **Probléma:** A `firmware/README.md:50-52` még jövő időben ír a `serial_bridge.py`-ról (`"In V1.2+, serial_bridge.py will implement..."`), a `platformio.ini:3-4` pedig `"Spiral 1 defines the compile-time pinout ... only"` szöveget tartalmaz.
- **Javítás:** Frissítsd a kommenteket a Spiral 4 aktuális állapotára.

### LOW-02 — `firmware/src/main.cpp:180, 201-202`: `resp.message` JSON-escaping hiánya
- **Probléma:** A `format_response_ndjson()` közvetlenül `%.*s`-sel illeszti be `resp.message`-t. Bár jelenleg minden belső üzenet tiszta ASCII literál, bármilyen jövőbeli idézőjel (`"`) vagy backslash (`\`) érvénytelen JSON-t eredményezne.
- **Javítás:** Adj hozzá egy kis `append_json_escaped()` segédfüggvényt a `resp.message` kiírásához.
