# BaryTwin – Master Engineering Specification (V1.6)

## 0. Ellenőrzött állapot és célok határa

A következő fejezetek a célállapotot írják le. A tényleges szoftver szerződését és korlátait a [Spiral 6](docs/specs/spiral-6-evidence-audit.md) és a [README](README.md) rögzíti. A 3–5 perc, a teljes automatikus rekonstrukció, a valós tárgyon mért súrlódás és a fizikai pontosság még nincs igazolva. A 3D geometria, az optikai képsor, a csúszásgörbe és a súrlódási referencia soros módban is szintetikus. A tárgy kézi megfordításához csak Python-visszahívás van. A webes soros mérés egyetlen helyzetből ad becslést.

Az engedélyezett Z-parancs 0–120 mm, pozitív dőléshez legalább 100 mm Z-pozíció szükséges. A 41,25 és 36,9 mm névleges CAD-eltolás. Az erősítést, a tényleges geometriát és az érzékelők tájolását be kell mérni. A középen átmenő billentőtengely ütközését és a gyártási korlátokat a [szerelési útmutató](cad/PRINT_AND_ASSEMBLY_GUIDE.md) részletezi.

## 1. Projekt Célja
A **BaryTwin** egy ~58 000 Ft-os (budget csomagban ~39–44 000 Ft-os), 3D-nyomtatott + lézervágott asztali **Real2Sim Fizikai Digitális Iker Szkenner** és AI szoftverrendszer.
Egy 3–15 cm-es, 50–1500 g-os fizikai tárgyról 3–5 perc alatt automatikusan létrehoz egy **fizikailag hiteles, exportálható Digitális Ikert** (`.urdf`, `.mjcf`, `.glb`, opcionális V2 `.ply` 3DGS), amely tartalmazza:
- **macOS-natív vízzáró 3D Mesh rekonstrukciót** (Apple Object Capture CLI / vagy Python Visual Hull + Poisson fallback) + közvetlen **CoACD Convex Decomposition** fizikai ütközőhálót. *(A CUDA-s 3DGS törölve; a Metal/WebGPU 3DGS — pl. `OpenSplat`/`Brush` — csak opcionális V2 vizuális modul.)*
- Valódi tömeget ($M$) és **3D tömegközéppontot ($x_{cm}, y_{cm}, z_{cm}$)** két független módszerrel kereszt-validálva (3× mérőcella billentéssel + Flip-and-Stitch).
- **Statikus ($\mu_s$) és dinamikus ($\mu_k$) súrlódási együtthatót** cserélhető felületi betéteken (pl. akril, szilikon robotujj-betét, szövet).
- **Hengeres Mágneses Anomália-hőtérképet + Mágneses Dipólus-lokalizációt** (SciPy `least_squares` nemlineáris dipólus-illesztéssel a rejtett ferromágneses objektumok $(x, y, z)$ koordinátájának becslésére).
- **Zárt hurkú Sim2Real önkalibrációt** (Backend: natív macOS **MuJoCo**, Frontend: **Rapier.js WASM**) és **Automata Robot-Fogáspont Szintézist (Force-Closure Grasp Synthesis)**.
- **Opcionális Gemini Vision API** metaadat- és tárgyfelismerő modult, amely kulcs nélkül 100%-ban offline (szintetikus fallbackkel) is fut.

---

## 2. V1.6 Architektúra Döntések (Prompt Looping Lezárás)
1. **Fejlesztési stratégia (1A):** Mock-first teljes szoftveres Vertical Slice (`mock_hardware.py` + szintetikus adatok), minimális firmware interfész-szerződéssel; a valódi ESP32-S3 firmware-illesztés későbbi Spiralban következik.
2. **3D Geometria & CoACD (2A):** Moduláris adapter-architektúra (`MeshReconstructionBackend`). V1-ben vízzáró mesh-rekonstrukció (macOS Apple Object Capture CLI / Python Visual Hull + Poisson fallback) adja a közvetlen bemenetet a `CoACD`-hez. A CUDA-s 3DGS törölve; Metal/WebGPU 3DGS opcionális V2 modul.
3. **Sim2Real & AI (3A):** Backend = MuJoCo (Python, natív macOS), Frontend = Rapier.js (WASM). Gemini API opcionális, offline fallbackkel.
4. **Nyelvezet (4A):** Kód, fájlnevek, API-k és Git commitok angolul; Obsidian Vault (`docs/vault/`), spec-ek, Dev-Logok magyarul.

---

## 3. Hardverterv és névleges alkatrészek

| Alkatrész | Mennyiség | Szerep |
| :--- | :---: | :--- |
| **ESP32-S3-WROOM-1 DevKitC** (8MB PSRAM) | 1 db | Motorvezérlés, szenzor-szinkron, USB-CDC JSON/bináris RPC |
| **1 kg mérőcella + HX711** (24-bit ADC) | 3 db | 120°-ban elhelyezve az asztal alatt: tömeg + 3D súlypont |
| **LSM6DSO** (vagy MPU6050) I2C 6-axis IMU | 1 db | Asztal valódi dőlésszögének ($\theta$, 0–40°) mérése |
| **MMC5983MA** 18-bit I2C magnetométer | 1 db | Hengeres 3D mágneses anomália-pásztázás (fix függőleges Z-sínen) |
| **NEMA17 + TMC2209** (csendes driver) | 2 szett | Asztal 360° 1:1 direkt forgatás (oda-vissza, csúszógyűrű nélkül) + 0–40° **3:1 GT2 szíjhajtásos** billentés (`20T:60T`, `GT2-200mm`) |
| **NEMA17/28BYJ-48 + TMC2209 + T8 menetes orsó** | 1 szett | Z-tengelyes lineáris sín a magnetométer függőleges pásztázásához |
| **Végálláskapcsoló (Endstop)** | 2 db | Billentés Home ($0^\circ$) és Z-sín Home ($z=0$) |
| **WS2812B LED gyűrű + lineáris polarizációs fólia** | 1 szett | Árnyékmentes, kereszt-polarizált (Cross-Pol) megvilágítás |
| **Okostelefon (60–120 fps, manuális mód)** | 1 db | Wi-Fi/USB kamera: Cross-Pol fotogrammetria/mesh + 120 fps csúszáskövetés |
| **Cserélhető csúszólapok** (akril, szilikon, szövet) | 3 db | Mágneses/füles betétek az asztalra (robotujj-anyag súrlódásmérés) |

### Biztonságos ESP32-S3 GPIO Kiosztás
*(Kerüli a strapping pineket [0, 3, 45, 46], a natív USB-t [19, 20] és az Octal PSRAM/Flash lábakat [26–37]!)*
- **I2C Bus 0 (Asztal IMU – LSM6DSO):** SDA `GPIO 8`, SCL `GPIO 9`
- **I2C Bus 1 (Z-sín Magnetométer – MMC5983MA):** SDA `GPIO 10`, SCL `GPIO 11`
- **3× HX711 (Szinkronizált):** Közös SCK `GPIO 12`, DOUT1 `GPIO 13`, DOUT2 `GPIO 14`, DOUT3 `GPIO 15`
- **Stepper 1 (Forgatás 360°):** STEP `GPIO 16`, DIR `GPIO 17`
- **Stepper 2 (Billentés 0–40°):** STEP `GPIO 18`, DIR `GPIO 21`
- **Stepper 3 (Z-sín Mágneses Röntgen):** STEP `GPIO 38`, DIR `GPIO 39`
- **Közös Stepper ENABLE:** `GPIO 40`
- **Endstopok:** Billentés Home `GPIO 4`, Z-sín Home `GPIO 5`
- **WS2812B LED Gyűrű:** `GPIO 6`

---

## 4. Monorepo Szoftveres Architektúra (V1.6)

```text
barytwin/
├── SPEC.md                       # Master Engineering Specification (V1.6)
├── AGENTS.md                     # Kötelező AI működési szabályzat
├── AGENT_PROTOCOL.md             # Stage A–D és Obsidian Vault protokoll
├── docs/
│   ├── specs/                    # Spiral specifikációk (Stage A)
│   └── vault/                    # Obsidian Vault tudásbázis
├── firmware/                     # ESP32-S3 (PlatformIO / C++20) — VS1-ben minimális interfész-szerződés
│   ├── platformio.ini
│   ├── include/protocol_contract.h
│   └── src/main.cpp
├── backend/                      # Python 3.11+ (FastAPI + WebSockets + NumPy/SciPy)
│   ├── main.py                   # FastAPI REST + WebSocket szerver
│   ├── hardware/
│   │   ├── mock_hardware.py      # Teljes szimulált hardver (Trükk-kocka + Gamer egér profilok)
│   │   └── serial_bridge.py      # [V1.2+] Valódi ESP32-S3 USB-CDC kliens
│   └── pipeline/
│       ├── orchestrator.py       # Szkennelési ciklus és élő WebSocket telemetria
│       ├── physics_com.py        # 3D CoM számítás + Flip-and-Stitch kereszt-validáció
│       ├── magnetic_xray.py      # Hengeres anomália-hőtérkép + SciPy least_squares dipólus-lokalizáció
│       ├── grasp_synthesis.py    # Force-Closure 2-ujjas robot-fogáspont szintézis (szilikon mu_s)
│       └── ...                   # További modulok későbbi Spiralokban (mesh/CoACD, MuJoCo Sim2Real, exporter)
└── frontend/                     # React + TypeScript + Vite + Tailwind + Three.js + Rapier.js (WASM)
    └── src/components/
        ├── TwinViewport.tsx      # 3D Mesh + CoM + Mágneses Hotspot/Dipólus + Robot Grasp + Rapier.js lejtő
        ├── LayerSwitcher.tsx     # Nézetek: Mesh | CoM | Mágneses Hotspot & Dipólus | Robot Grasp
        ├── FrictionLab.tsx       # Interaktív 40°-os lejtő-csúszásteszt szimulátor (Rapier.js)
        └── TelemetryPanel.tsx    # Élő szenzoradatok, fázis-állapot, profilváltó
```
