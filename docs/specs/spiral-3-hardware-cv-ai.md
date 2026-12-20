# Spiral 3 — ESP32-S3 Serial Bridge, 120 fps OpenCV Optical Flow & Gemini AI Twin Inspector

## 1. Élesített Cél
A **TwinForge 3D** szoftverrendszer felkészítése valódi hardveres és okostelefonos CV-csatlakozásra, valamint AI-alapú digitális iker elemzésre, 100%-os offline tesztelhetőség mellett:
1. **ESP32-S3 USB-CDC Serial Bridge & Hardver Módváltó (`backend/hardware/serial_bridge.py`):**
   - Teljes NDJSON soros protokoll kliens (`pyserial`), 1:1-ben illesztve a `firmware/include/protocol_contract.h` 8 parancsához (`HOME`, `TARE`, `MOVE_TILT`, `MOVE_ROTATE`, `MOVE_Z`, `READ_SENSORS`, `SET_LED`, `STOP`), 921 600 baud, `seq_id` korrelációval, timeout- és CRC/státusz-ellenőrzéssel.
   - Tiszta `SerialTransport` absztrakció (valódi `pyserial.Serial` + determinisztikus in-memory `LoopbackEsp32Transport` a 100%-os unit-tesztelhetőséghez).
   - Új FastAPI végpontok: `GET /api/hardware/ports` (elérhető soros portok + aktuális mód) és `POST /api/hardware/mode` (`{"mode": "mock" | "serial", "port": "/dev/cu.usbmodem..."}`) — ha a kiválasztott soros port nem elérhető, strukturált hibaüzenetet ad és biztonságosan `mock` módban marad.
2. **120 fps OpenCV Optical Flow Csúszás- és Boruláskövetés (`backend/pipeline/friction_tracker.py` + `backend/hardware/camera_client.py`):**
   - `CameraClient` adapter interfész (`SyntheticSlideCameraClient` + előkészített `OpenCvStreamCameraClient` USB/IP okostelefon-kamerához).
   - Valódi **OpenCV (`cv2.goodFeaturesToTrack` + `cv2.calcOpticalFlowPyrLK` + `cv2.estimateAffinePartial2D`)** csúszás- és borulásdetektor, amely 120 fps-es szintetikus renderelt lejtő-képkockákon (valódi textúrázott blokk + skála + zaj) méri meg:
     - a csúszás indulási szögét ($\theta_{\text{slip}} \to \mu_{s,\text{cv}}$),
     - a lejtő menti gyorsulást ($a \to \mu_{k,\text{cv}}$),
     - és a szögelfordulásból (`rotation_deg_delta > 6.0°`) detektálja a **borulást (`tip_over_detected`)** (pl. magas CoM + nagy tapadású szilikon felület).
3. **Gemini Vision AI Twin Inspector (`backend/pipeline/gemini_analyzer.py`):**
   - `httpx`-alapú Gemini Vision REST kliens (`GEMINI_API_KEY` környezeti változóból; 0 extra SDK bloat, biztonságos 12s timeout).
   - **100%-os offline determinisztikus fallback:** kulcs nélkül (vagy hálózati hiba esetén) a mért fizikai, mágneses, CoACD, Optical Flow és Grasp adatok alapján strukturált mérnöki elemzést ad (`object_category`, `summary`, `hidden_metal_alert`, `grasp_recommendation`, `friction_risk_level`, `engineering_notes`, `provider: "offline_heuristic" | "gemini_api"`).
4. **Frontend UI Integráció (`frontend/`):**
   - **Mock / Serial Hardver Módváltó** a Headerben / `TelemetryPanel`-ben (portlista + biztonságos módváltás + fallback státusz).
   - **Optical Flow CV Jelvény** a `FrictionLab`-ban (`Lucas–Kanade 120 fps`, $\mu_{s,\text{cv}} / \mu_{k,\text{cv}}$, `tracked_features`, `SLIP` / `TIP-OVER` / `NO-SLIP` státusz).
   - **AI Twin Inspector Kártya** (`AiInspectorCard.tsx`) a `TelemetryPanel` vagy fő nézet alatt: kategória, összefoglaló, rejtett fémtartalom-riasztás, ajánlott robotfogó-stratégia, csúszási kockázati szint és `OFFLINE HEURISTIC` / `GEMINI VISION` jelvény.

## 2. Explicit Out-of-Scope (Spiral 3)
- Nincs valódi fizikai ESP32-S3 flashelés vagy élő okostelefon-kamera RTSP/USB hardveres bekötés (csak az adapterek, a protokoll és a szintetikus 120 fps OpenCV pipeline).
- Nincs 3DGS (`OpenSplat`/`Brush` — opcionális V2).
- Nincs valódi `GEMINI_API_KEY` tárolása a repóban (kizárólag env-ből olvasva, tesztben mockolt `httpx` transporttal).

## 3. Shared Contract Extensions
A `DigitalTwinResult` séma **visszafelé kompatibilisen** bővül két új mezővel (`optical_flow` és `ai_analysis`):

```json
{
  "optical_flow": {
    "fps": 120,
    "frame_count": 48,
    "tracked_features": 28,
    "slip_detected": true,
    "tip_over_detected": false,
    "slip_onset_angle_deg": 15.8,
    "mu_s_cv": 0.283,
    "mu_k_cv": 0.224,
    "peak_displacement_mm": 62.4,
    "max_rotation_deg": 0.8,
    "confidence": 0.94
  },
  "ai_analysis": {
    "provider": "offline_heuristic",
    "model": "twinforge-physics-rules-v1",
    "object_category": "Asymmetric Weighted Test Block",
    "summary": "...",
    "hidden_metal_alert": true,
    "hidden_metal_detail": "Ferromagnetic dipole detected at (18.0, 14.0, 44.0) mm (R²=0.995).",
    "grasp_recommendation": "...",
    "friction_risk_level": "medium",
    "engineering_notes": ["..."]
  }
}
```
- **Új Hardware REST végpontok:**
  - `GET /api/hardware/ports` → `{"mode": "mock" | "serial", "active_port": str | null, "connected": bool, "available_ports": [{"device": str, "description": str}]}`
  - `POST /api/hardware/mode` → body `{"mode": "mock" | "serial", "port": str | null}` → `{"mode": "mock" | "serial", "active_port": str | null, "connected": bool, "message": str}` (ha `serial` mód sikertelen, 200 helyett 400 vagy `connected: false` + `mode: "mock"` biztonságos fallbackkel — legyen `mode: "mock"`, `connected: false`, `fallback_used: true`, `message: "..."` HTTP 200-zal, hogy a UI tisztán megjeleníthesse a fallback indokát!).

## 4. Acceptance Criteria (AC)
- **AC-1 (ESP32-S3 Serial Bridge):** `serial_bridge.py` megvalósítja mind a 8 NDJSON RPC parancsot (`protocol_contract.h` szerint), `seq_id` ellenőrzéssel, timeout/hibakezeléssel, és a `LoopbackEsp32Transport` unit tesztek 100%-ban átmennek.
- **AC-2 (Hardware Mode API):** `GET /api/hardware/ports` és `POST /api/hardware/mode` működik; nem létező soros portnál biztonságosan `mock` módba esik vissza (`fallback_used=True`).
- **AC-3 (Valódi 120 fps OpenCV Optical Flow):** `friction_tracker.py` valódi `cv2.calcOpticalFlowPyrLK` + `cv2.estimateAffinePartial2D` futtatással méri a csúszást (`|mu_k_cv - mu_k_true| < 0.06` csúszó eseten) és sikeresen detektálja a szintetikus **borulást** (`tip_over_detected == True` boruló eseten, `False` sima csúszáson).
- **AC-4 (Gemini Vision + Offline Fallback):** `gemini_analyzer.py` kulcs nélkül 100%-ban determinisztikus offline elemzést ad (`provider="offline_heuristic"`), és mockolt `httpx` transporttal validálva működik a valódi Gemini REST útvonal is (`provider="gemini_api"`), API-kulcs szivárgás nélkül.
- **AC-5 (Backend Tesztek):** A teljes `pytest` csomag (Spiral 1 + Spiral 2 + új `test_spiral_3.py`) 100% PASS.
- **AC-6 (Frontend Hardware Switch + Optical Flow + AI Inspector):**
  - Mock/Serial módváltó + portválasztó élőben működik a `TelemetryPanel`-ben/Headerben.
  - `FrictionLab` megjeleníti az OpenCV Optical Flow metrikákat (`120 fps LK`, `μs_cv / μk_cv`, `tracked_features`, `SLIP`/`TIP-OVER`).
  - `AiInspectorCard` megjeleníti a Gemini / Offline AI elemzést (kategória, összefoglaló, rejtett fém riasztás, fogáspont-ajánlás).
- **AC-7 (Frontend Build & Tests):** `vitest`, `tsc --noEmit` és `vite build` 0 hibával lefut.
- **AC-8 (Stage C Live QA & Stage D Critic):** Hideg indítású élő böngésző QA (desktop + mobil, 0 konzolhiba, 0 mobil túlcsordulás) + Stage C PASS + Stage D `CRITICAL`/elfogadott `HIGH` találatok javítva.

## 5. Risk Brief
- **Kockázat 1:** OpenCV Optical Flow lassú lehet sok képkockán -> **Mitigáció:** Kompakt `320×200` grayscale képkockák, `48` frame (0.4 s @ 120 fps), `asyncio.to_thread` offload (< 80 ms futási idő).
- **Kockázat 2:** `GEMINI_API_KEY` kiszivárgása logba vagy HTTP hibába -> **Mitigáció:** A kulcsot `x-goog-api-key` HTTP headerben küldjük (NEM URL query paraméterben!), és soha nem logoljuk vagy adjuk vissza válaszban.
- **Kockázat 3:** Soros port blokkolása asyncio loopban -> **Mitigáció:** Minden `pyserial` művelet `asyncio.to_thread()` alatt fut, szigorú `timeout_s = 1.5` értékkel.

## 6. Disjoint File Ownership
| Szerepkör | Kizárólagos fájlok / mappák | Tiltott területek |
| :--- | :--- | :--- |
| **Builder 1 (Backend Serial, OpenCV Flow & Gemini AI)** | `backend/**` | `frontend/**`, `firmware/**`, `docs/**` |
| **Builder 2 (Frontend Hardware Switch, CV Badge & AI Card)** | `frontend/**` | `backend/**`, `firmware/**`, `docs/**` |
| **Stage C Verifier** | `docs/vault/03-Agent-Reviews/2026-12-20-spiral-3-verifier.md` | Minden kód- és egyéb doksifájl |
| **Stage D Critic** | `docs/vault/03-Agent-Reviews/2026-12-20-spiral-3-critic.md` | Minden kód- és egyéb doksifájl |
| **Coordinator** | `docs/specs/spiral-3-hardware-cv-ai.md`, `00-MOC-Project-Hub.md`, `docs/vault/02-Dev-Log/2026-12-20-devlog.md` | Builder-fájlok Stage B közben |
