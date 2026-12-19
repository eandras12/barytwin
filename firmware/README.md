# TwinForge 3D — ESP32-S3 Firmware Contract (V1.6)

This directory contains the **V1.6 ESP32-S3 interface contract** for TwinForge 3D.
In **Spiral 1 (Vertical Slice 1)**, the platform runs in Mock-first mode (`backend/hardware/mock_hardware.py`). Physical flashing and driver implementation are scheduled for **V1.2+**.

## Files
- `platformio.ini` — PlatformIO build config for `esp32-s3-devkitc-1` (8MB Octal PSRAM, C++20, native USB-CDC, pinned `lib_deps`).
- `include/protocol_contract.h` — Single source of truth for safe ESP32-S3 GPIO assignments (with compile-time `static_assert` guards), mechanical limits, state machine enums, and USB-CDC JSON RPC structs.
- `src/main.cpp` — Minimal state-machine skeleton (`IDLE`, `HOMING`, `TARING`, `SCANNING`, `FAULT`) and `dispatch_rpc()` stub referencing `protocol_contract.h`.

## Safe ESP32-S3 GPIO Pinout

All pins are verified at compile time (`static_assert`) to avoid:
- **Strapping pins:** `GPIO 0, 3, 45, 46`
- **Native USB D-/D+:** `GPIO 19, 20`
- **Octal PSRAM / Flash:** `GPIO 26..37`

| Subsystem | Signal | GPIO | Notes |
| :--- | :--- | :---: | :--- |
| I2C Bus 0 (LSM6DSO IMU) | SDA / SCL | `8` / `9` | Table tilt angle (`0..40 deg`) |
| I2C Bus 1 (MMC5983MA Mag) | SDA / SCL | `10` / `11` | Z-rail 18-bit magnetometer |
| 3× HX711 Load Cells | SCK / DOUT1..3 | `12` / `13, 14, 15` | Synchronized read; use 3.3V or level shifter |
| Stepper 1 (Rotate 360°) | STEP / DIR | `16` / `17` | TMC2209 bidirectional (no slip ring) |
| Stepper 2 (Tilt 0–40°) | STEP / DIR | `18` / `21` | TMC2209 worm-gear tilt |
| Stepper 3 (Z-rail) | STEP / DIR | `38` / `39` | **Caveat (MED-01):** see below |
| Common Stepper Enable | ENABLE | `40` | Active-low (`HIGH` = safe disable) |
| Endstops | Tilt Home / Z Home | `4` / `5` | Active-low with `INPUT_PULLUP` |
| WS2812B LED Ring | DATA | `6` | Cross-polarized illumination |

> **Hardware Caveat (MED-01):** On some `ESP32-S3-DevKitC-1 v1.1` boards, `GPIO 38` is connected to the onboard WS2812 RGB LED. Verify/open the RGB jumper before connecting Stepper 3, or relocate Z-rail STEP/DIR to free `GPIO 41/42` in V2 hardware.

## USB-CDC NDJSON RPC Wire Protocol

- **Transport:** Native USB-CDC (`ARDUINO_USB_MODE=1`, `ARDUINO_USB_CDC_ON_BOOT=1`), nominal `921600` baud, newline-delimited JSON (`\n`), max `1024` bytes/frame.
- **Coordinate Frame & Units:** Right-handed **Z-up** frame with explicit unit suffixes (`*_deg`, `*_mm`, `*_g`, `*_uT`, `*_mps2`, `*_ms`).
- **Commands (`CommandType`):** `HOME`, `TARE`, `MOVE_TILT`, `MOVE_ROTATE`, `MOVE_Z`, `READ_SENSORS`, `SET_LED`, `STOP`.

Example request:
```json
{"seq":1,"cmd":"MOVE_TILT","target_deg":15.0,"speed_deg_per_s":5.0}
```

Example response:
```json
{"seq":1,"status":"OK","state":"IDLE","sensors":{"tilt_deg":15.0,"rotation_deg":0.0,"z_mm":0.0,"load_cells_g":[81.2,79.8,75.4],"mag_uT":[12.4,-3.1,44.8],"timestamp_ms":12450},"message":"ok"}
```

## Binding to `backend/hardware/serial_bridge.py` (V1.2+)

In V1.2+, `serial_bridge.py` will implement the same async hardware interface as `backend/hardware/mock_hardware.py` (`home()`, `tare()`, `move_tilt()`, `move_rotate()`, `move_z()`, `read_sensors()`, `set_led()`, `stop()`), translating each call into a sequenced NDJSON line over `pyserial` / `pyserial-asyncio` and validating `status == "OK"` and `seq` monotonicity before returning telemetry to `orchestrator.py`.

## Host Syntax & `static_assert` Verification

Without installing PlatformIO, the C++20 pin-safety `static_assert` guards and stub syntax can be verified directly on macOS/Linux:

```bash
clang++ -std=c++20 -Wall -Wextra -Werror -fsyntax-only -x c++ firmware/include/protocol_contract.h
clang++ -std=c++20 -Wall -Wextra -Werror -fsyntax-only -Ifirmware/include firmware/src/main.cpp
```
