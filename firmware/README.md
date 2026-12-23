# BaryTwin — ESP32-S3 C++20 Firmware (V1.6)

This directory contains the **V1.6 ESP32-S3 C++20 firmware drivers, protocol contract, and native host unit tests** for BaryTwin.

## Files
- `platformio.ini` — PlatformIO build config for `esp32-s3-devkitc-1` (8MB Octal PSRAM, GCC 8 `gnu++2a` with C++17 library features, native USB-CDC and pinned FastLED).
- `include/protocol_contract.h` — Single source of truth for safe ESP32-S3 GPIO assignments (with compile-time `static_assert` guards), mechanical limits, state machine enums, and USB-CDC JSON RPC structs.
- `include/motion.h` & `src/motion.cpp` — 3× TMC2209 stepper driver (`Rotate`, `Tilt`, `Z-rail`), trapezoidal/triangular velocity profile planner (`plan_trapezoid_profile`), `ENABLE = HIGH` boot initialization, endstop `HOME`, strict mechanical bounds (`0..40°`, `-360..360°`, `0..120 mm`), and a polled USB `STOP` during motion.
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
| I2C Bus 0 (LSM6DSO / MPU6050 IMU) | SDA / SCL | `8` / `9` | Table tilt angle (`0..40 deg`, 100 kHz I2C, auto-detected) |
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

The parser accepts a single flat object with an unsigned 32-bit integer `seq`, one `cmd`, and only the arguments of that command. Targets are mandatory for motion. Supply a positive speed corresponding to at least one step per second, or omit the speed. LED brightness must be an integer. Repeated fields, unexpected fields, wrong units, invalid numbers and trailing data are rejected before dispatch.

**Motion limits and remaining bench checks**

- The CAD top cap starts at 247 mm. The Z carriage top starts at 88 + 26 = 114 mm. The 120 mm software travel cap leaves 13 mm of nominal clearance in this model. Verify the actual assembly, fasteners and harness on the bench.
- Raise Z to at least 100 mm before positive tilt. The default serial scan parks at 106.9 mm. Return to level before lowering Z below 100 mm. The step planner rounds the maximum 40° command inward to 1066 steps.
- `HOME` checks the sensors and bounds the tilt search by the measured pitch plus a 2° allowance, up to 1066 steps. The Z search is bounded by 48000 steps. A broken or incorrectly mounted switch can still cause mechanical contact. Rotation has a software zero and no absolute encoder. Z position and rotation are step estimates.
- HX711 timeout or saturation, invalid IMU data, I²C read failures and magnetometer conversion timeout invalidate measurements. `TARE` changes the offsets only after every requested HX711 sample succeeds. The nominal 420 counts/g is a placeholder for per-channel bench calibration. The MMC5983MA driver checks conversion completion in both phases per [MEMSIC Rev A, pages 14 and 17](https://cdn.sparkfun.com/assets/a/b/7/7/2/19921-09102019_MMC5983MA_Datasheet_Rev_A-1635338.pdf#page=14).
- Sensor and endstop faults disable the drivers. In `FAULT`, only diagnostics, LED-off, `STOP` and recovery via a new `HOME` are available. Accept a measurement only with both `status=OK` and `state=IDLE`.

### Interrupting motion

Send one request at a time, except for `STOP`. The firmware checks for a complete newline-terminated STOP frame during `HOME` and `MOVE_*`, including the final pulse. Slow step periods include checks between waits of at most 1000 µs. USB buffering, scheduling, parsing, sensor sampling and physical deceleration affect the actual latency. The polling interval applies only to the software pulse waits. Other operations such as `TARE` and individual sensor reads are synchronous. **An independent hardware stop remains necessary.**

On interruption the controller disables the drivers and LED output before sampling sensors. It sends the interrupted command's `EMERGENCY_STOP` / `FAULT` response first, then the STOP acknowledgement with its own `seq` and the same post-fault snapshot. A partial move invalidates the position estimate. Wait for the acknowledgement before issuing a new recovery `HOME`. The firmware marks bytes already visible in its receive FIFO when the acknowledgement write returns as busy. The host must also cancel unsent commands because the device cannot identify stale requests that arrive later.

Other valid requests received during motion are rejected with their own `seq` and `BUSY`. The firmware also rejects a buffered `HOME` behind a STOP and requests fragmented across a motion boundary. Error replies reuse the last snapshot and cannot serve as new measurements. The pulse loop defers up to 16 rejections to avoid blocking on serial output. STOP has a separate slot and takes priority over those replies. A 17th rejection trips an emergency stop with `motion_rx_overload`. Outputs are disabled before any transmission. Further buffered input, including a later STOP, is serviced after the 17 error replies. The firmware cannot recover frames lost by the underlying USB transport.

Example request after homing and parking Z
```json
{"seq":1,"cmd":"MOVE_TILT","target_deg":15.0,"speed_deg_per_s":5.0}
```

Example response
```json
{"seq":1,"status":"OK","state":"IDLE","sensors":{"tilt_deg":15.0,"rotation_deg":0.0,"z_mm":106.9,"load_cells_g":[81.2,79.8,75.4],"mag_uT":[12.4,-3.1,44.8],"accel_mps2":[2.538,0.0,9.472],"endstop_tilt_home":false,"endstop_z_home":false,"timestamp_ms":12450},"message":"moved_tilt"}
```

## Binding to `backend/hardware/serial_bridge.py`

`backend/hardware/serial_bridge.py` implements the sequenced NDJSON client (`home()`, `tare()`, `move_tilt()`, `move_rotate()`, `move_z()`, `read_sensors()`, `set_led()`, `stop()`) over `pyserial` (`PySerialTransport`) or in-process `LoopbackEsp32Transport`, checking the response state and matching the request `seq`, and per-command timeouts (`HOME`: `35 s`, `MOVE_ROTATE`: `30 s`, `MOVE_TILT`/`MOVE_Z`: `15 s`) before returning telemetry to `backend/pipeline/orchestrator.py`.

## Native C++20 Host Unit Tests

Run the host tests from the repository root.

```bash
clang++ -std=c++20 -Wall -Wextra -Werror -DTWINFORGE_HOST_TEST -Ifirmware/include firmware/src/motion.cpp firmware/src/sensors.cpp firmware/src/main.cpp firmware/test/test_firmware_host.cpp -o /tmp/barytwin_fw_test && /tmp/barytwin_fw_test
```


The following host test uses simulated GPIO and I²C devices to exercise the Arduino driver branches. It injects bus failures, stuck data lines, conversion timeouts and endstop faults. It does not measure real timing, LED operation, switch tolerances, load calibration or mechanical motion.

```bash
clang++ -std=c++17 -Wall -Wextra -Werror -DTWINFORGE_HOST_TEST -DARDUINO -Ifirmware/test/arduino -Ifirmware/include firmware/src/*.cpp firmware/test/arduino/test_peripherals.cpp -o /tmp/barytwin_io_test && /tmp/barytwin_io_test
```

Run the production `setup()` and `loop()` against simulated USB, I²C and GPIO. This checks pulse counts, slow motion, final-pulse cancellation, fragmented frames, ordered replies and overload. The mock clock counts requested delays only.

```bash
clang++ -std=c++20 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all -DARDUINO -Ifirmware/test/arduino -Ifirmware/include firmware/src/*.cpp firmware/test/arduino/test_usb_stop_wiring.cpp -o /tmp/barytwin_usb_test && /tmp/barytwin_usb_test
```

Build the target separately with `pio run -d firmware`. This compiles and links the ESP32-S3 binary without uploading it.
