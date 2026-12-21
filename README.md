# BaryTwin (V1.6)

**Desktop Real2Sim Physical Digital Twin Scanner & Robotics Simulation Stack**

BaryTwin is a ~58,000 HUF (~$145) 3D-printed & laser-cut desktop Real2Sim scanner that turns a 3–15 cm, 50–1,500 g physical object into a **physically grounded, simulation-ready Digital Twin** (`.urdf`, `.mjcf`, `.glb`, per-hull `.stl`) in 3–5 minutes.

The platform runs **100% offline in deterministic Mock Hardware mode** out of the box, and switches seamlessly to a physical **ESP32-S3 USB-CDC Serial** rig when connected.

---

## Key Capabilities

- **Watertight 3D Mesh + `CoACD` Convex Decomposition:** Modular `MeshReconstructionAdapter` (macOS Apple Object Capture CLI / Visual Hull + Poisson / Synthetic watertight) feeding directly into `coacd` + `trimesh` for simulation-ready convex collision hulls.
- **3× HX711 3D Center-of-Mass + Flip-and-Stitch Cross-Validation:** Measures true mass ($M$) and 3D Center of Mass $(x_{cm}, y_{cm}, z_{cm})$ using 3 synchronized 24-bit load cells across tilt angles, cross-validated with an inverted Flip-and-Stitch pass.
- **Cylindrical Magnetic Anomaly Heatmap + SciPy Dipole Localization:** Scans a 360° × Z-rail cylindrical field with an 18-bit `MMC5983MA` magnetometer (with SET/RESET demagnetization offset cancellation) and localizes hidden ferromagnetic cores via `scipy.optimize.least_squares` nonlinear dipole fitting.
- **120 fps OpenCV Lucas–Kanade Optical Flow Slip & Tip-Over Tracker:** Tracks rigid-body translation and rotation (`cv2.goodFeaturesToTrack` + `cv2.calcOpticalFlowPyrLK` + RANSAC affine estimation) across swappable friction plates (acrylic, silicone gripper pad, fabric) to separate true sliding from tip-over.
- **Native macOS MuJoCo Closed-Loop Sim2Real Calibration:** Fits dynamic friction ($\mu_k$) directly inside `mujoco` against the measured 120 fps incline trajectory, paired with an interactive browser **Rapier.js (WASM)** 40° Friction Lab using the object's shifted 3D CoM inertia.
- **Force-Closure 2-Finger Robot Grasp Synthesis:** Generates antipodal grasp pairs ranked by wrench margin and torque load, with vectorized 3D solid-angle winding-number interior checks for concave geometries (e.g., CNC L-Brackets).
- **Automated Twin Inspector (100% Offline Heuristics + Optional Vision API):** Deterministic physics-rule engineering report (object classification, hidden-metal safety flags, grasp strategy notes) running 100% offline out of the box, with optional `GEMINI_API_KEY` vision enrichment.
- **Simulation-Ready Exports:** One-click **URDF** (with per-hull `.stl` collision meshes), **MuJoCo MJCF** (with full $3\times 3$ parallel-axis `fullinertia` tensor), and **GLB** export.

---

## Architecture & Repository Layout

```text
+-----------------------------------------------------------------------------+
|  Hardware Layer (Mock-First or Physical ESP32-S3 USB-CDC @ 921600 baud)     |
|  - firmware/ (ESP32-S3 C++20: 3x TMC2209, 3x HX711, LSM6DSO, MMC5983MA, LED)|
|  - backend/hardware/mock_hardware.py  |  serial_bridge.py  |  camera_client |
+--------------------------------------+--------------------------------------+
                                       | NDJSON RPC / Synthetic Profiles
                                       v
+-----------------------------------------------------------------------------+
|  FastAPI Backend & Physics Pipeline (Python 3.11+ / WebSockets)             |
|  - orchestrator.py     -> Mock & Serial scan state machine + WS telemetry   |
|  - vision_mesh.py      -> Watertight Mesh Adapter + CoACD Convex Hulls      |
|  - physics_com.py      -> 3x HX711 3D CoM + Flip-and-Stitch Cross-Val       |
|  - magnetic_xray.py    -> Cylindrical Heatmap + SciPy Dipole Localization   |
|  - friction_tracker.py -> 120 fps OpenCV Lucas-Kanade Slip/Tip-Over Tracker |
|  - sim2real_cal.py     -> Native macOS MuJoCo Closed-Loop Calibration       |
|  - grasp_synthesis.py  -> Force-Closure Grasp Synthesis (Concave-Safe)      |
|  - gemini_analyzer.py  -> Automated Twin Inspector (Offline + Vision API)   |
|  - exporter.py         -> URDF / MJCF (fullinertia) / GLB / Hull STL        |
+--------------------------------------+--------------------------------------+
                                       | REST + WS (/ws/telemetry)
                                       v
+-----------------------------------------------------------------------------+
|  React + TypeScript + Three.js + Rapier.js (WASM) Frontend                  |
|  - TwinViewport.tsx    -> 5 Layers: Mesh, CoM, Mag X-Ray, Grasp, CoACD      |
|  - FrictionLab.tsx     -> 40 deg Rapier.js Incline + Sim2Real & OpenCV HUD  |
|  - TelemetryPanel.tsx  -> Mock/Serial Switcher, Live Telemetry, Exports     |
|  - AiInspectorCard.tsx -> Gemini / Offline Heuristic Engineering Report     |
+-----------------------------------------------------------------------------+
```

```text
barytwin/
├── README.md                     # Project overview, quickstart, API & hardware reference
├── SPEC.md                       # Master Engineering Specification (V1.6)
├── .env.example                  # Environment variable template (never commit .env)
├── scripts/
│   └── dev.sh                    # One-command backend + frontend dev launcher
├── firmware/                     # ESP32-S3 C++20 PlatformIO firmware & host tests
│   ├── platformio.ini
│   ├── README.md                 # Pinout caveats & NDJSON wire protocol
│   ├── include/                  # protocol_contract.h, motion.h, sensors.h
│   ├── src/                      # main.cpp, motion.cpp, sensors.cpp
│   └── test/                     # test_firmware_host.cpp (native clang++ C++20 tests)
├── backend/                      # Python 3.11+ FastAPI + MuJoCo + CoACD + OpenCV
│   ├── requirements.txt
│   ├── main.py                   # REST API, Export endpoints & /ws/telemetry
│   ├── models.py                 # Pydantic schemas & units contract
│   ├── hardware/                 # mock_hardware.py, serial_bridge.py, camera_client.py
│   ├── pipeline/                 # orchestrator, vision_mesh, physics_com, magnetic_xray,
│   │                             # friction_tracker, sim2real_cal, grasp_synthesis,
│   │                             # gemini_analyzer, exporter
│   └── tests/                    # pytest suite (Spiral 1–4)
├── frontend/                     # React 18 + TypeScript + Vite + Tailwind + Three.js + Rapier.js
│   ├── package.json
│   └── src/                      # App.tsx, hooks/, types/, components/
├── cad/                          # Parametric Build123d CAD, Mobilis 3MF/STL/STEP & laser DXF/SVG
└── docs/
    ├── specs/                    # Spiral 0–5 engineering specifications
    └── vault/                    # Project Obsidian Vault (architecture, dev-logs, reviews, guides)
```

---

## Quickstart

### Prerequisites
- **Python 3.11+** (tested on macOS Apple Silicon with native `mujoco`, `coacd`, `opencv-python-headless`)
- **Node.js 20+** and `npm`
- *(Optional)* **Clang / GCC with C++20** for native firmware host unit tests
- *(Optional)* **PlatformIO** for flashing a physical `esp32-s3-devkitc-1`

### 1. One-Time Setup

```bash
# Backend virtual environment
python3 -m venv backend/.venv
backend/.venv/bin/pip install --upgrade pip
backend/.venv/bin/pip install -r backend/requirements.txt

# Frontend dependencies
cd frontend && npm install && cd ..

# Optional: local environment variables (never commit .env)
cp .env.example .env
```

### 2. One-Command Dev Launcher

```bash
./scripts/dev.sh
```

This starts both servers and cleanly terminates them on `Ctrl+C`:
- **Frontend UI:** `http://127.0.0.1:5173`
- **Backend API & Docs:** `http://127.0.0.1:8000` (`http://127.0.0.1:8000/docs`)

### 3. Manual Startup (Alternative)

```bash
# Terminal 1 — FastAPI Backend
backend/.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload

# Terminal 2 — Vite Frontend
cd frontend && npm run dev -- --host 127.0.0.1 --port 5173
```

### Environment Variables (`.env.example`)

| Variable | Default | Purpose |
| :--- | :--- | :--- |
| `BARYTWIN_HARDWARE_MODE` | `mock` | `mock` (offline deterministic profiles) or `serial` (ESP32-S3 USB-CDC) |
| `BARYTWIN_SERIAL_PORT` | `/dev/cu.usbmodem101` | Target USB-CDC serial device path (validated against OS port enumeration) |
| `GEMINI_API_KEY` | *(empty)* | Optional Gemini Vision API key; leave blank for 100% offline heuristics |
| `BARYTWIN_BACKEND_HOST` | `127.0.0.1` | FastAPI bind host |
| `BARYTWIN_BACKEND_PORT` | `8000` | FastAPI bind port |
| `BARYTWIN_CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Allowed frontend CORS origins |
| `BARYTWIN_LOAD_CELL_Z_OFFSET_M` | `0.04125` | Vertical offset (m) from load-cell pivot plane to platter top (auto-applied on real USB serial, matches CAD) |
| `BARYTWIN_MAG_SENSOR_AZIMUTH_DEG` | `180.0` | Magnetometer Z-tower azimuth angle in deg (`-X` side in CAD) |
| `BARYTWIN_Z_HOME_OFFSET_MM` | `36.9` | Physical Z-rail home offset (mm) from integrated `06a` M3×25 standoff endstop (auto-applied on real USB serial) |
| `VITE_API_BASE_URL` | `http://127.0.0.1:8000` | Frontend REST API base URL |
| `VITE_WS_URL` | `ws://127.0.0.1:8000/ws/telemetry` | Frontend WebSocket telemetry endpoint |

---

## API & Export Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Service health and active hardware mode (`mock` or `serial`) |
| `GET` | `/api/profiles` | Lists available synthetic object profiles (`trick_cube`, `gaming_mouse`, `l_bracket`) |
| `POST` | `/api/scan/run` | Runs a full scan pipeline (`profile_id`, `surface`, `seed`) and returns `DigitalTwinResult` |
| `GET` | `/api/twin/latest` | Returns the most recent `DigitalTwinResult` (auto-runs default scan on cold start) |
| `GET` | `/api/twin/export/{urdf\|mjcf\|glb}` | Downloads the latest Digital Twin as `.urdf`, `.mjcf`, or `.glb` |
| `GET` | `/api/twin/export/hull/{index}.stl` | Downloads an individual `CoACD` convex collision hull `.stl` referenced by the URDF |
| `GET` | `/api/hardware/ports` | Enumerates connected USB-CDC serial devices and current bridge connection/calibration status |
| `POST` | `/api/hardware/mode` | Switches between `mock` and `serial` (`{"mode":"serial","port":"/dev/cu.usbmodem..."}`) with safe `mock` fallback |
| `POST` | `/api/hardware/calibrate` | Runs Phase 0 empty-table calibration (5-angle tilt tare + 72-pt 3D magnetic baseline) before loaded serial scans |
| `WS` | `/ws/telemetry` | Live scan telemetry stream (`{"action":"start_scan","profile_id":"l_bracket","surface":"silicone","seed":42}`) |

Example export via `curl`:
```bash
curl -fsSL http://127.0.0.1:8000/api/twin/export/mjcf -o twin.mjcf
curl -fsSL http://127.0.0.1:8000/api/twin/export/urdf -o twin.urdf
curl -fsSL http://127.0.0.1:8000/api/twin/export/glb  -o twin.glb
```

---

## Running the Test Suites

### Backend (`pytest`)
```bash
backend/.venv/bin/python -m pytest backend/tests -v
```

### Frontend (`vitest` + TypeScript & Production Build)
```bash
cd frontend && npm test && npm run build
```

### Firmware C++20 Native Host Tests (`clang++`)
Runs the ESP32-S3 motion planner, HX711/LSM6DSO/MMC5983MA sensor hub, pin-safety `static_assert` guards, and NDJSON RPC dispatcher natively on macOS/Linux without PlatformIO:
```bash
clang++ -std=c++20 -Wall -Wextra -Werror \
  -DTWINFORGE_HOST_TEST \
  -Ifirmware/include \
  firmware/src/motion.cpp \
  firmware/src/sensors.cpp \
  firmware/src/main.cpp \
  firmware/test/test_firmware_host.cpp \
  -o /tmp/barytwin_fw_test && /tmp/barytwin_fw_test && rm -f /tmp/barytwin_fw_test
```

---

## Hardware BOM & Safe ESP32-S3 GPIO Reference

Total estimated hardware BOM: **~58,000 HUF** (original SparkFun MMC5983MA + LSM6DSO sensors, CE 12V PSU, 3:1 GT2 tilt drive, Mobilis FabLab hybrid PETG + laser-cut frame). See [SPEC.md](SPEC.md), [procurement-bom-guide.md](docs/vault/04-Research-and-Discovery/procurement-bom-guide.md), and [firmware/README.md](firmware/README.md) for full specifications.

### Bill of Materials Summary

| Component | Qty | Role |
| :--- | :---: | :--- |
| **ESP32-S3-WROOM-1 DevKitC** (N16R8, 8MB PSRAM) | 1 | Motion control, sensor sync, USB-CDC NDJSON RPC |
| **1 kg Load Cell (`YZC-131`) + HX711** (24-bit ADC) | 3 | 120° tangential under-table placement: mass + 3D CoM |
| **LSM6DSO** (or MPU6050) I2C 6-axis IMU | 1 | True table tilt angle ($\theta$, 0–40°; both auto-detected!) |
| **MMC5983MA** 18-bit I2C Magnetometer | 1 | Cylindrical 3D magnetic anomaly scan (with SET/RESET) |
| **NEMA17 + TMC2209** silent driver (`1/16` microstep) | 3 | 1:1 turntable rotation, 3:1 GT2 tilt (`20T:60T`), T8 Z-rail |
| **T8 leadscrew (`250 mm`, `8 mm lead`) + 3× `Ø8×250 mm` rods** | 1 set | Z-rail linear stage + trunnion tilt shaft (zero cutting) |
| **Endstop Microswitch** | 2 | Tilt Home ($0^\circ$) and Z-rail Home ($z = 0$) |
| **50 cm WS2812B LED Strip (30 LED) + Polarizer Film** | 1 | Shadow-free Cross-Polarized illumination |
| **Smartphone (60–120 fps, manual mode)** | 1 | Cross-Pol photogrammetry + 120 fps slip/tip-over tracking |
| **Swappable Friction Plates** | 3 | Acrylic, silicone robot-finger pad, fabric inserts |

### Safe ESP32-S3 GPIO Pinout

All pins are enforced at compile time via `static_assert` in `firmware/include/protocol_contract.h` to avoid **strapping pins (`0, 3, 45, 46`)**, **native USB (`19, 20`)**, and **Octal PSRAM/Flash (`26–37`)**.

| Subsystem | Signal | GPIO | Notes |
| :--- | :--- | :---: | :--- |
| I2C Bus 0 (LSM6DSO / MPU6050 IMU) | SDA / SCL | `8` / `9` | Table tilt angle (`0..40°`, auto-detects `0x6B`/`0x6A`/`0x68`/`0x69`) |
| I2C Bus 1 (MMC5983MA Mag) | SDA / SCL | `10` / `11` | Z-rail 18-bit magnetometer |
| 3× HX711 Load Cells | SCK / DOUT1..3 | `12` / `13, 14, 15` | Synchronized read (3.3V logic) |
| Stepper 1 (Rotate 360°) | STEP / DIR | `16` / `17` | TMC2209 1:1 direct-drive flanged coupler |
| Stepper 2 (Tilt 0–40°) | STEP / DIR | `18` / `21` | TMC2209 3:1 GT2 (`20T:60T`, `GT2-200mm` belt) |
| Stepper 3 (Z-rail) | STEP / DIR | `38` / `39` | Verify RGB jumper on DevKitC-1 v1.1 (`MED-01`) |
| Common Stepper Enable | ENABLE | `40` | Active-low (`HIGH` = safe disable) |
| Endstops | Tilt Home / Z Home | `4` / `5` | Active-low with `INPUT_PULLUP` |
| WS2812B LED Ring | DATA | `6` | Cross-polarized illumination |
