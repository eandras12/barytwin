---
title: "TwinForge 3D — Elektronikai Bekötési Rajz & Táp-architektúra"
status: active
last_updated: 2026-12-20
tags: [twinforge, hardware, wiring, esp32-s3, power, tmc2209, hx711]
---

# TwinForge 3D — Elektronikai Bekötési Rajz & Táp-architektúra

Vissza: [[00-MOC-Project-Hub]] | Szenzor & Fizika: [[hardware-and-sensor-notes]] | FabLab Géppark: [[fablab-equipment-inventory]]

Ez az útmutató a teljes **TwinForge 3D (V1.6)** elektronika füstmentes összekötéséhez készült, 1:1 összhangban a `firmware/include/protocol_contract.h` fájllal.

---

## 1. Tápellátási & Busz-architektúra (3 feszültségszint: 12V / 5V / 3.3V)

```mermaid
flowchart LR
    PSU["12V 5A (60W) Tápegység"] --> CAP["3x 100uF/25V Kondenzátor"]
    CAP --> TMC_VMOT["3x TMC2209 VMOT (Motor táp 12V)"]
    PSU --> BUCK["LM2596 Buck Konverter (12V -> 5.0V)"]
    BUCK --> ESP5V["ESP32-S3-DevKitC 5V / VIN"]
    BUCK --> LED5V["WS2812B LED Gyűrű 5V (+ 470 Ohm adat-ellenállás)"]
    ESP5V --> ESP3V3["ESP32-S3 3.3V kimenet"]
    ESP3V3 --> TMC_VIO["3x TMC2209 VIO (3.3V logika)"]
    ESP3V3 --> HX3V3["3x HX711 VCC (SZIGORÚAN 3.3V!)"]
    ESP3V3 --> IMU3V3["LSM6DSO / MPU6050 IMU (I2C Bus 0)"]
    ESP3V3 --> MAG3V3["MMC5983MA Magnetométer (I2C Bus 1)"]
    ESP3V3 --> END["2x Endstop (INPUT_PULLUP -> GND)"]
```

> [!CAUTION]
> **Közös GND (Földelés):** A 12V tápegység `GND`, az `LM2596` `GND`, az `ESP32-S3` `GND`, mindhárom `TMC2209` `GND`, mindhárom `HX711` `GND`, az `IMU`, a `Magnetométer` és a `WS2812B` `GND` lábainak **egy közös csillagpontban** kell találkozniuk!

---

## 2. Teljes ESP32-S3 GPIO Bekötési Táblázat (18 biztonságos láb)

*(Minden strapping [0, 3, 45, 46], natív USB [19, 20], Octal PSRAM/Flash [26–37] és nem létező [22–25] láb elkerülve.)*

| ESP32-S3 Láb | Modul / Funkció | Modul láb | Tápellátás | Ajánlott vezetékszín / Megjegyzés |
| :---: | :--- | :---: | :---: | :--- |
| **`GPIO 8`** | **I2C Bus 0 — Asztal IMU** (LSM6DSO / MPU6050) | `SDA` | `3.3V` | Kék — LSM6DSO cím `0x6A` (MPU6050: `0x68`) |
| **`GPIO 9`** | **I2C Bus 0 — Asztal IMU** (LSM6DSO / MPU6050) | `SCL` | `3.3V` | Sárga — 400 kHz Fast Mode I2C |
| **`GPIO 10`** | **I2C Bus 1 — Z-sín Magnetométer** (MMC5983MA) | `SDA` | `3.3V` | Zöld — **csavart érpár** a Z-kocsihoz, cím `0x30` |
| **`GPIO 11`** | **I2C Bus 1 — Z-sín Magnetométer** (MMC5983MA) | `SCL` | `3.3V` | Fehér — **nylon csavarral** rögzítsd a szenzort! |
| **`GPIO 12`** | **3× HX711 (Közös órajel)** | `SCK` (mind a 3!) | `3.3V` | Narancs — elágaztatva mindhárom HX711 `SCK`-jára |
| **`GPIO 13`** | **HX711 #1 (0°-os mérőcella)** | `DOUT` | `3.3V` | Lila — 0° irány (+X tengely) |
| **`GPIO 14`** | **HX711 #2 (120°-os mérőcella)** | `DOUT` | `3.3V` | Szürke — 120° irány |
| **`GPIO 15`** | **HX711 #3 (240°-os mérőcella)** | `DOUT` | `3.3V` | Barna — 240° irány |
| **`GPIO 16`** | **Stepper 1 (Forgatás 360°) — TMC2209** | `STEP` | `VIO=3.3V, VMOT=12V` | `MS1=HIGH, MS2=HIGH` → **1/16 microstep** |
| **`GPIO 17`** | **Stepper 1 (Forgatás 360°) — TMC2209** | `DIR` | `VIO=3.3V, VMOT=12V` | Forgásirány (szoftverben fordítható) |
| **`GPIO 18`** | **Stepper 2 (Billentés 0–40°) — TMC2209** | `STEP` | `VIO=3.3V, VMOT=12V` | `MS1=HIGH, MS2=HIGH` → **1/16 microstep** |
| **`GPIO 21`** | **Stepper 2 (Billentés 0–40°) — TMC2209** | `DIR` | `VIO=3.3V, VMOT=12V` | Billentésirány |
| **`GPIO 38`** | **Stepper 3 (Z-sín) — TMC2209** | `STEP` | `VIO=3.3V, VMOT=12V` | ⚠️ *DevKitC-1 v1.1-en ellenőrizd, nincs-e RGB LED jumperen!* |
| **`GPIO 39`** | **Stepper 3 (Z-sín) — TMC2209** | `DIR` | `VIO=3.3V, VMOT=12V` | Z-sín irány |
| **`GPIO 40`** | **Közös Stepper `ENABLE` (mind a 3 TMC2209)** | `EN` | `3.3V` | **Aktív-LOW!** `HIGH` = motorok azonnali tiltása (`STOP`) |
| **`GPIO 4`** | **Billentés Home Endstop ($0^\circ$)** | `NO` / `COM` | `GND` | Belső `INPUT_PULLUP` — megnyomva `GND`-re húzza (`LOW`) |
| **`GPIO 5`** | **Z-sín Home Endstop ($z = 0$)** | `NO` / `COM` | `GND` | Belső `INPUT_PULLUP` — megnyomva `GND`-re húzza (`LOW`) |
| **`GPIO 6`** | **WS2812B LED Gyűrű** | `DIN` | `5.0V` | **330–470 Ω soros ellenállás** az adatvezetékbe! |

---

## 3. Mérőcella (YZC-131-SCL-1) → HX711 Színkódok
Mindhárom 1 kg-os mérőcellánál az alábbi szabványos 4-vezetékes bekötés érvényes:
- **Piros (`E+`)** → HX711 `E+` (Excitation +)
- **Fekete (`E-`)** → HX711 `E-` (Excitation -)
- **Fehér (`A-`)** → HX711 `A-` (Signal -)
- **Zöld (`A+`)** → HX711 `A+` (Signal +)

> [!IMPORTANT]
> **HX711 3.3V szabály:** Az ESP32-S3 GPIO lábai **NEM 5V-toleránsak!** A HX711 modulok `VCC` lábát **szigorúan 3.3V-ra** kösd (ha a modulon külön `VDD` és `VCC` van, mindkettőt 3.3V-ra), különben tönkremehet az ESP32-S3!

---

## 4. TMC2209 Driver Kötelező Védelmi Szabályok
1. **100 µF / 25V elektrolit kondenzátor** minden egyes TMC2209 `VMOT` és `GND` lába közé, a driverhez a lehető legközelebb (megfogja az induktív feszültségtüskéket).
2. **Soha ne húzd le vagy dugd rá a NEMA17 motorkábelt bekapcsolt 12V-nál** — a TMC2209 azonnal elég!
3. **Áramkorlát (`Vref`) beállítása multiméterrel:**
   - A TMC2209 potméter csavarja és `GND` között mérve állítsd be **`Vref ≈ 0.75 – 0.85 V`** értékre (~0.8 A RMS). Ez bőven elég nyomatékot ad a billentéshez/forgatáshoz, de a NEMA17 motorok csak langyosak maradnak (~40–45 °C), így **nem lágyítják meg a PETG konzolokat**!
4. **Microstep (1/16):** Kösd a `MS1` és `MS2` lábakat `3.3V`-ra (`VIO`), hogy egyezzen a `firmware/include/motion.h` lépésszám-konstansaival!

---

## 5. Első Bekapcsolás — 5 Lépéses „Füstmentes” Teszt (Smoke Test)
1. **Áramtalanított szakadásvizsgálat:** Multiméterrel ellenőrizd, hogy nincs zárlat a `12V–GND`, `5V–GND` és `3.3V–GND` ágak között.
2. **LM2596 5.0V beállítása ÜRESEN:** Mielőtt az ESP32-S3-at rádugnád, adj 12V-ot az `LM2596`-ra, és tekerd a potméterét pontosan **`5.00 V`**-ra!
3. **Csak USB teszt (12V KIKAPCSOLVA):** Dugd be az ESP32-S3-at USB-C-n a Mac-be, flasheld a firmware-t, és a soros monitoron (`921600 baud`) küldj egy `{"seq":1,"cmd":"READ_SENSORS"}` parancsot. Ellenőrizd, hogy a 3× HX711, az IMU és az MMC5983MA válaszol, és az endstopok ujjra `true`-ra váltanak!
4. **12V motor-teszt + `Vref`:** Kapcsold be a 12V-ot (motorok csatlakoztatva, `Vref` beállítva), küldj `{"seq":2,"cmd":"HOME"}` parancsot — ujjal nyomd meg az endstopot, és győződj meg róla, hogy a motor azonnal megáll!
5. **Web UI csatlakozás:** Indítsd el a `./scripts/dev.sh`-t, válassz `ESP32 SERIAL` módot a jobb oldali panelen, csatlakozz a `/dev/cu.usbmodem...` portra, és futtasd az első élő szkennelést!
