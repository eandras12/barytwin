# BaryTwin — ESP32-S3 C++20 Firmware (V1.6)

This directory contains the **V1.6 ESP32-S3 C++20 firmware drivers, protocol contract, and native host unit tests** for BaryTwin.

## Files
- `platformio.ini` — PlatformIO build config for `esp32-s3-devkitc-1` (8MB Octal PSRAM, C++20, native USB-CDC, pinned `lib_deps`).
- `include/protocol_contract.h` — Single source of truth for safe ESP32-S3 GPIO assignments (with compile-time `static_assert` guards), mechanical limits, state machine enums, and USB-CDC JSON RPC structs.
- `include/motion.h` & `src/motion.cpp` — 3× TMC2209 stepper driver (`Rotate`, `Tilt`, `Z-rail`), trapezoidal/triangular velocity profile planner (`plan_trapezoid_profile`), glitch-free `ENABLE = HIGH` boot init, endstop `HOME`, strict mechanical bounds (`0..40°`, `-360..360°`, `0..180 mm`), and immediate `emergency_stop()`.
- `include/sensors.h` & `src/sensors.cpp` — `SensorHub` implementing synchronized 3× HX711 24-bit ADC reads (`tare`, `raw_to_grams`), LSM6DSO 6-axis IMU tilt (`accel_to_tilt_deg`), MMC5983MA 18-bit magnetometer SET/RESET degaussing (`compute_mmc5983ma_set_reset_uT`), and WS2812B cross-polarized LED ring control.
- `include/firmware_controller.h` & `src/main.cpp` — `FirmwareController` composing `MotionController` + `SensorHub`, 8-command RPC dispatcher (`dispatch_rpc`), NDJSON response serializer (`format_response_ndjson`), and `#ifdef ARDUINO` USB-CDC `setup()`/`loop()`.
- `test/test_firmware_host.cpp` — Native C++20 host unit test suite verifying GPIO safety, motion profiles, safety bounds, sensor calibration/SET-RESET degaussing, and RPC/NDJSON serialization.

## Safe ESP32-S3 GPIO Pinout

All pins are verified at compile time (`static_assert`) to avoid:
- **Strapping pins:** `GPIO 0, 3, 45, 46`
- **Native USB D-/D+:** `GPIO 19, 20`
- **Octal PSRAM / Flash:** `GPIO 26..37`

| Subsystem | Signal | GPIO | Notes |
| :--- | :--- | :---: | :--- |
| I2C Bus 0 (LSM6DSO / MPU6050 IMU) | SDA / SCL | `8` / `9` | Table tilt angle (`0..40 deg`, 100 kHz noise-immune I2C, auto-detected) |
| I2C Bus 1 (MMC5983MA Mag) | SDA / SCL | `10` / `11` | Z-rail 18-bit magnetometer (100 kHz I2C, 50 ms bus timeout) |
| 3× HX711 Load Cells | SCK / DOUT1..3 | `12` / `13, 14, 15` | Synchronized read; use 3.3V or level shifter |
| Stepper 1 (Rotate 360°) | STEP / DIR | `16` / `17` | TMC2209 1:1 direct-drive flanged coupler |
| Stepper 2 (Tilt 0–40°) | STEP / DIR | `18` / `21` | TMC2209 3:1 GT2 (`20T:60T`, `GT2-200mm` belt) |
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
{"seq":1,"status":"OK","state":"IDLE","sensors":{"tilt_deg":15.0,"rotation_deg":0.0,"z_mm":0.0,"load_cells_g":[81.2,79.8,75.4],"mag_uT":[12.4,-3.1,44.8],"accel_mps2":[2.538,0.0,9.472],"endstop_tilt_home":false,"endstop_z_home":true,"timestamp_ms":12450},"message":"moved_tilt"}
```

## Binding to `backend/hardware/serial_bridge.py`

`backend/hardware/serial_bridge.py` implements the sequenced NDJSON client (`home()`, `tare()`, `move_tilt()`, `move_rotate()`, `move_z()`, `read_sensors()`, `set_led()`, `stop()`) over `pyserial` (`PySerialTransport`) or in-process `LoopbackEsp32Transport`, validating `status == "OK"`, `seq` monotonicity, and per-command timeouts (`HOME`: `35 s`, `MOVE_ROTATE`: `20 s`, `MOVE_TILT`/`MOVE_Z`: `15 s`) before returning telemetry to `backend/pipeline/orchestrator.py`.

## Native C++20 Host Unit Tests

Without installing PlatformIO, the full C++20 firmware driver suite, pin-safety `static_assert` guards, and RPC/NDJSON tests can be compiled and executed directly on macOS/Linux (compiling the binary to `/tmp` so no build artifacts enter Git):

```bash
clang++ -std=c++20 -Wall -Wextra -Werror -DTWINFORGE_HOST_TEST -Ifirmware/include firmware/src/motion.cpp firmware/src/sensors.cpp firmware/src/main.cpp firmware/test/test_firmware_host.cpp -o /tmp/barytwin_fw_test && /tmp/barytwin_fw_test
```
