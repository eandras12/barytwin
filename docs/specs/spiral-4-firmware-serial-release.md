# Spiral 4 — ESP32-S3 C++20 Firmware Drivers, Serial-Mode Orchestrator & Release Docs

## 1. Élesített Cél
A **TwinForge 3D (V1.6)** teljes hardver-közeli és kiadásra kész lezárása:
1. **ESP32-S3 C++20 Firmware Driverek & Natív Host Teszt (`firmware/`):**
   - `firmware/include/motion.h` & `firmware/src/motion.cpp`: 3× TMC2209 trapéz gyorsulási profil-tervező, szög/mm → lépés konverzió, endstop `HOME`, mechanikai határvédelem (`0..40°`, `-360..360°`, `0..180 mm`) és azonnali `STOP` (`kStepperEnable = HIGH`, `is_homed = false`).
   - `firmware/include/sensors.h` & `firmware/src/sensors.cpp`: szinkronizált 3× HX711 24-bit ADC olvasás (`GPIO 12` SCK, `13/14/15` DOUT) tára/skála kalibrációval, LSM6DSO dőlésszög (`atan2`), **MMC5983MA SET/RESET lemágnesezéses** 18-bit magnetométer offset-kivonás ($B = \frac{1}{2}(B_{\text{set}} - B_{\text{reset}})$), WS2812B kereszt-polarizált LED vezérlés.
   - `firmware/src/main.cpp`: teljes NDJSON RPC dispatcher a `MotionController` + `SensorHub` fölött (`#ifdef ARDUINO` alatt valódi hardverrel, host módban tiszta C++20-szal).
   - `firmware/test/test_firmware_host.cpp`: Apple `clang++ -std=c++20 -Wall -Wextra -Werror` által lefordított és futtatott natív unit teszt csomag.
2. **Backend Serial-mód Orchestrator Integráció (`backend/`):**
   - `run_serial_scan(bridge, ...)` az `orchestrator.py`-ban, amely a `SerialHardwareBridge`-en keresztül valós parancsszekvenciát hajt végre (`HOME → TARE → SET_LED → MOVE_TILT → MOVE_Z/MOVE_ROTATE → READ_SENSORS`), és a beérkező szenzoradatokból teljes `DigitalTwinResult`-ot állít elő.
   - `backend/main.py`: `serial` módban a scan kérések a `run_serial_scan()` ágra irányulnak (biztonságos `mock` alapértelmezéssel).
   - `backend/tests/test_spiral_4.py`: végponttól-végpontig teszt `LoopbackEsp32Transport`-on.
3. **Projekt `README.md` & Egyparancsos Indító (`scripts/dev.sh`):**
   - Professzionális, angol nyelvű gyökér `README.md` (architektúra, BOM, Quickstart, API/Export példák, C++/Python/TS tesztparancsok).
   - Futtatható `scripts/dev.sh` (`bash -n` validált) a backend + frontend egyparancsos elindításához és tiszta `SIGINT`/`SIGTERM` leállításához.

## 2. Explicit Out-of-Scope (Spiral 4)
- Nincs valódi fizikai ESP32-S3 hardverre flashelés (`pio` nincs telepítve a hoston; a fordítási/logikai verifikáció `clang++ -std=c++20 -Wall -Wextra -Werror` host builddel történik).
- Nincs V2 Metal/WebGPU 3DGS (`OpenSplat`/`Brush`).

## 3. Acceptance Criteria (AC)
- **AC-1 (Firmware Drivers):** `firmware/include/{motion,sensors}.h` és `firmware/src/{motion,sensors,main}.cpp` implementálja a trapéz profilt, HX711 szinkront, LSM6DSO dőlést, MMC5983MA SET/RESET lemágnesezést és az összes 8 RPC parancsot.
- **AC-2 (Firmware C++20 Host Tests):** `clang++ -std=c++20 -Wall -Wextra -Werror` hiba és warning nélkül lefordítja `firmware/test/test_firmware_host.cpp`-t, és a futtatott bináris 100% PASS-szal tér vissza.
- **AC-3 (Serial-Mode Orchestrator):** `run_serial_scan()` végrehajtja a valódi `SerialHardwareBridge` parancsszekvenciát `LoopbackEsp32Transport`-on, monoton WS telemetriával és érvényes `DigitalTwinResult` kimenettel.
- **AC-4 (Backend Full Suite):** `pytest` (Spiral 1 + 2 + 3 + új `test_spiral_4.py`) 100% PASS.
- **AC-5 (Release Docs & Dev Script):** `README.md` létezik és pontos, `scripts/dev.sh` futtatható (`chmod +x`) és `bash -n scripts/dev.sh` 0 hibával lefut.
- **AC-6 (Stage C Verifier & Stage D Critic):** Stage C PASS (beleértve secret/PII scan, `.gitignore`, 0 törött `[[wikilink]]`) + Stage D minden `CRITICAL` és elfogadott `HIGH` találata javítva.

## 4. Risk Brief
- **Kockázat 1:** C++20 host teszt bináris a `firmware/` mappában marad és bekerül Gitbe -> **Mitigáció:** A host teszt binárist `/tmp/twinforge_fw_test` alá fordítjuk, vagy `.gitignore`-ral védjük, hogy a repó tiszta maradjon.
- **Kockázat 2:** `LoopbackEsp32Transport` szimulált statikus mérőcella-adatokból `physics_com.py` degenerált regressziót kap -> **Mitigáció:** A `run_serial_scan` a soros bridge valós méréseit dolgozza fel biztonságos degenerált-szög védelemmel, és a `LoopbackEsp32Transport` `MOVE_TILT` parancsnál reális `M*g*cos(theta)` load-cell értéket frissít!

## 5. Disjoint File Ownership
| Szerepkör | Kizárólagos fájlok / mappák | Tiltott területek |
| :--- | :--- | :--- |
| **Builder 1 (ESP32-S3 Firmware & Host Tests)** | `firmware/**` | `backend/**`, `frontend/**`, `docs/**`, `README.md`, `scripts/**` |
| **Builder 2 (Backend Serial Orchestrator)** | `backend/**` | `firmware/**`, `frontend/**`, `docs/**`, `README.md`, `scripts/**` |
| **Builder 3 (README & Dev Launcher)** | `README.md`, `scripts/dev.sh` | `firmware/**`, `backend/**`, `frontend/**`, `docs/**` |
| **Stage C Verifier** | `docs/vault/03-Agent-Reviews/2026-12-20-spiral-4-verifier.md` | Minden más fájl |
| **Stage D Critic** | `docs/vault/03-Agent-Reviews/2026-12-20-spiral-4-critic.md` | Minden más fájl |
| **Coordinator** | `docs/specs/spiral-4-firmware-serial-release.md`, `00-MOC-Project-Hub.md`, `2026-12-20-devlog.md` | Builder-fájlok Stage B közben |
