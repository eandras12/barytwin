---
title: "BaryTwin — Laikusbarát Elektronikai Bekötési & Indítási Útmutató"
status: active
last_updated: 2026-12-21
tags: [twinforge, hardware, wiring, esp32-s3, power, tmc2209, hx711, beginner-guide]
---

# BaryTwin — Laikusbarát Elektronikai Bekötési & Füstmentes Indítási Útmutató

Vissza: [[00-MOC-Project-Hub]] | Nyomtatási útmutató: `cad/PRINT_AND_ASSEMBLY_GUIDE.md` | FabLab: [[fablab-equipment-inventory]]

> **Cél:** Ez az útmutató lépésről-lépésre, teljesen közérthetően mutatja meg, melyik vezetéket hová dugd, hogy **100% biztosan ne süss meg egyetlen alkatrészt sem**, akkor sem, ha most először szerelsz össze ESP32-t vagy léptetőmotort!

---

## 0. Kétperces Alapszótár (Hogy minden feliratot érts!)

- **`GND` (Ground / Föld / Fekete vezeték):** A „mínusz” (`-`). **Minden egyes modul `GND` lábát össze kell kötni egymással**, különben nem értenek szót egymással az áramkörök!
- **`12V` (Motor-táp):** Erős áram, **CSAK** a 3 db `TMC2209` motorvezérlő **`VMOT`** lábára és az `LM2596` átalakító **`IN+`** bemenetére mehet! Soha ne érintsen ESP32-t vagy szenzort!
- **`5V` (Közepes táp):** Az `LM2596` átalakító **`OUT+`** kimenete. Ebből kap áramot az **ESP32-S3 (`5V` vagy `VIN` láb)** és a **WS2812B LED-gyűrű (`5V` láb)**.
- **`3.3V` (Szenzor-táp):** Az ESP32-S3 saját **`3V3`** kimenete. Ebből kap áramot az **összes szenzor** (3× `HX711`, `IMU`, `MMC5983MA`) és a 3× `TMC2209` logikai része (`VIO`).
- **Elektrolit kondenzátor polaritása (100 µF / 25V):** A kis henger egyik oldalán van egy **fehér/szürke sáv mínusz (`-`) jelekkel** és ott rövidebb a lába. **A mínusz (`-`) sávos láb MINDIG a `GND`-re megy**, a másik a `+12V` (`VMOT`)-ra!

---

## ⚠️ AZ 5 LEGGYAKORIBB HIBA, AMI TÖNKRETESZI AZ ALKATRÉSZEKET (OLVASD EL ELŐRE!)

> [!CAUTION]
> 1. **Soha ne adj 5V-ot a HX711-nek!** A HX711 `VCC` lábát **CSAK `3.3V`-ra** kösd! Ha 5V-ra kötöd, 5V-os jelet küld az ESP32-S3-nak, ami tönkreteheti az ESP32-t!
> 2. **Az `LM2596` átalakítót MINDIG ÜRESEN állítsd be `5.00 V`-ra!** Gyárilag sokszor `10–11 V`-ra van tekerve. Ha rádugod az ESP32-t beállítás előtt, azonnal leég!
> 3. **Soha ne húzd ki és ne dugd be a motorok vezetékét, miközben a 12V be van kapcsolva!** A `TMC2209` azonnal zárlatos lesz tőle! Előbb mindig húzd ki a 12V tápegységet a konnektorból!
> 4. **Ne dugd be fordítva a `TMC2209` modult!** Ne a potméter helyét nézd (gyártónként eltérő!), hanem a panel alján/tetején lévő pici feliratokat: **`VMOT`**, **`GND`**, **`EN`**, **`STEP`**, **`DIR`**, **`VIO`**!
> 5. **Ne tegyél acélcsavart az MMC5983MA magnetométer mellé**, és a `100 µF` kondenzátor `-` sávja mindig a `GND`-n legyen!

---

## 1. Áttekintő Tápellátási Rajz

```mermaid
flowchart LR
    PSU["12V 5A (60W) Tápegység"] --> CAP["3x 100uF/25V Kondenzátor (- csík a GND-re!)"]
    CAP --> TMC_VMOT["3x TMC2209 VMOT (12V motor táp)"]
    PSU --> BUCK["LM2596 átalakító (előre 5.00V-ra beállítva!)"]
    BUCK --> ESP5V["ESP32-S3 5V / VIN láb"]
    BUCK --> LED5V["WS2812B LED Gyűrű 5V"]
    ESP5V --> ESP3V3["ESP32-S3 3V3 láb (3.3V kimenet)"]
    ESP3V3 --> TMC_VIO["3x TMC2209 VIO (3.3V)"]
    ESP3V3 --> HX3V3["3x HX711 VCC (SZIGORÚAN 3.3V!)"]
    ESP3V3 --> IMU3V3["LSM6DSO / MPU6050 IMU (3.3V)"]
    ESP3V3 --> MAG3V3["MMC5983MA Magnetométer (3.3V)"]
    ESP3V3 --> END["2x Végálláskapcsoló (GPIO -> GND)"]
```

---

## 2. Lépésről-lépésre Bekötési Forgatókönyv (6 Biztonságos Szakasz)

**Kezdés előtt:** A 12V tápegység és az USB-C kábel **LEGYEN KIHÚZVA**! Mindent áramtalanítva köss össze!

### 1. SZAKASZ — A 12V → 5.00V tápegység beállítása (Még semmi más nincs rákötve!)
1. Kösd a **12V 5A tápegység** `+` (piros) vezetékét az **`LM2596`** modul **`IN+`** bemenetére, a `-` (fekete) vezetékét pedig az **`IN-`** bemenetére.
2. Állítsd a multimétert **egyenfeszültség mérésre (`DC V` / `20V` állás)**.
3. Dugd be a 12V tápot a konnektorba, és érintsd a multiméter piros tüskéjét az `LM2596` **`OUT+`**, a feketét az **`OUT-`** pontjára.
4. Egy kis csavarhúzóval tekerd a kék dobozon lévő kis sárgaréz csavart (akár 10–15 fordulatot is kellhet!), amíg a multiméter pontosan **`5.00 V`**-ot (4.95–5.05 V) nem mutat!
5. **Húzd ki a 12V tápot a konnektorból!**
- [ ] **Ellenőrzés:** A multiméter `5.00 V`-ot mutatott az `OUT+`/`OUT-` lábakon, és a 12V táp most ki van húzva!

---

### 2. SZAKASZ — A 3 db Mérőcella és a 3 db HX711 bekötése
Először kösd be mindhárom mérőcellát a saját `HX711` moduljának **bal oldalára**:
- Mérőcella **Piros** → HX711 **`E+`**
- Mérőcella **Fekete** → HX711 **`E-`**
- Mérőcella **Fehér** → HX711 **`A-`**
- Mérőcella **Zöld** → HX711 **`A+`**

Ezután kösd össze a 3 db `HX711` **jobb oldalát** az **ESP32-S3**-mal:
- Mindhárom HX711 **`VCC`** → ESP32-S3 **`3V3`** *(NEM 5V!)*
- Mindhárom HX711 **`GND`** → ESP32-S3 **`GND`**
- Mindhárom HX711 **`SCK`** (közösen elágaztatva!) → ESP32-S3 **`GPIO 12`**
- **1. HX711** (`0°`-os mérőcella — **`+X` nyitott első oldal**) **`DT` / `DOUT`** → ESP32-S3 **`GPIO 13`**
- **2. HX711** (`120°`-os mérőcella — **`-X / +Y` billentőmotor oldali sarok**) **`DT` / `DOUT`** → ESP32-S3 **`GPIO 14`**
- **3. HX711** (`240°`-os mérőcella — **`-X / -Y` elektronika-tálca oldali sarok**) **`DT` / `DOUT`** → ESP32-S3 **`GPIO 15`**

> 💡 **Zajcsökkentési tipp:** A 3 db `HX711` modult célszerű közvetlenül a `02_tilt_cradle` aljára/szélére rögzíteni a mérőcellák közelében (hogy a millivoltos analóg cellavezetékek rövidek maradjanak), a `01d_electronics_tray` (`102 × 56 mm` belső tér) pedig kényelmesen befogadja az **ESP32-S3 + 3× TMC2209 + LM2596** 5 panelt!

- [ ] **Ellenőrzés:** Mindhárom HX711 `VCC` lába biztosan a **`3V3`** sínre megy, nem az 5V-ra!

---

### 3. SZAKASZ — Az IMU (Dőlésmérő) és az MMC5983MA (Magnetométer) bekötése
Mindkettő 4-vezetékes I2C szenzor, külön-külön buszon (`100 kHz` zavarvédett órajelen, `50 ms` busz-timeouttal a 40 cm-es mozgó kábelek miatt!):

**Asztal Dőlésmérő (`LSM6DSO` vagy olcsóbb `MPU6050 / GY-521`):**
- `VCC` → ESP32-S3 **`3V3`**
- `GND` → ESP32-S3 **`GND`**
- `SDA` → ESP32-S3 **`GPIO 8`**
- `SCL` → ESP32-S3 **`GPIO 9`**

**Z-sín Magnetométer (`MMC5983MA`):** *(A 4 vezetéket finoman csavard össze egymással, hogy ne szedjen össze mágneses zajt!)*
- `VCC` / `3V3` → ESP32-S3 **`3V3`**
- `GND` → ESP32-S3 **`GND`**
- `SDA` → ESP32-S3 **`GPIO 10`**
- `SCL` → ESP32-S3 **`GPIO 11`**

- [ ] **Ellenőrzés:** Az IMU a `8/9`-en, a magnetométer a `10/11`-en van, mindkettő `3V3`-ról megy!

---

### 4. SZAKASZ — A 2 db Végálláskapcsoló és a WS2812B LED-gyűrű
**Végálláskapcsolók (Endstopok):** *(A mikrokapcsolón lévő 3 lábból a `C` / `COM` és az `NO` lábat használd — amelyik megnyomva zár!)*
- **Billentés Home (0° — `01b` `-Y` torony belső oldalán):** egyik láb → ESP32-S3 **`GPIO 4`**, másik láb → **`GND`**
- **Z-sín Home (z=0 — `06a` `+Y` tetején `2× M3×25 mm` távtartón):** egyik láb → ESP32-S3 **`GPIO 5`**, másik láb → **`GND`**

**WS2812B LED-gyűrű:**
- LED **`5V`** → `LM2596` **`OUT+` (5.00V)** *(NE az ESP32 3.3V-járól!)*
- LED **`GND`** → Közös **`GND`**
- LED **`DIN`** (Data IN — figyelj a kis nyílra a gyűrűn, a bemenetre kösd!) → egy **330–470 Ω ellenálláson** keresztül az ESP32-S3 **`GPIO 6`** lábára!

---

### 5. SZAKASZ — A 3 db TMC2209 Motorvezérlő és a NEMA17 Motorok
Mindhárom `TMC2209` driveren ezek a lábak **azonosak**:
- **`VMOT`** → `12V` tápegység `+` ága
- **`GND`** (a `VMOT` melletti) → Közös **`GND`**
- **1 db `100 µF / 25V` kondenzátor** közvetlenül a `VMOT` (`+`) és `GND` (`-` fehér csík!) közé mindhárom drivernél!
- **`VIO`** → ESP32-S3 **`3V3`**
- **`GND`** (a `VIO` melletti) → Közös **`GND`**
- **`MS1` és `MS2`** → kösd össze a **`3V3` (`VIO`)**-val (ez állítja be a halk **1/16 microstep** módot!)
- **`EN` (Enable)** → mindhárom driveren közösen az ESP32-S3 **`GPIO 40`** lábára!

Az egyes motorok egyedi `STEP` és `DIR` lábai:
| Motor | TMC2209 `STEP` | TMC2209 `DIR` | Megjegyzés |
| :--- | :---: | :---: | :--- |
| **1. Forgatás (360°)** | **`GPIO 16`** | **`GPIO 17`** | A `03_loadcell_spider` közepében lévő NEMA17 |
| **2. Billentés (0–40°)** | **`GPIO 18`** | **`GPIO 21`** | Az alapváz oldalán lévő NEMA17 |
| **3. Z-sín (Mágneses)** | **`GPIO 38`** | **`GPIO 39`** | ⚠️ *Ha az ESP32-S3 DevKitC-1 v1.1 RGB LED-je villog motorozáskor, szólj és átírjuk `GPIO 41`-re!* |

**NEMA17 motor csatlakoztatása (`1A, 1B, 2A, 2B`):**
- A NEMA17 motoron 4 vezeték (2 tekercs) van. Multiméterrel sípolós állásban keresd meg a két összetartozó párt (amelyik kettő sípol egymással, az az 1. tekercs → megy `1A`-ra és `1B`-re; a másik kettő a 2. tekercs → megy `2A`-ra és `2B`-re). *(Ha fordítva forog a motor, áramtalanítva csak fordítsd meg a 4-es csatlakozót 180°-kal!)*

**TMC2209 áramkorlát (`Vref`) beállítása (1 perc / driver):**
- Amikor a 3.3V/5V és 12V már rajta van (de a motorok állnak!), mérd meg a multiméterrel (`DC V 2V` állás) a fekete tüskével a **`GND`**-n, a pirossal pedig óvatosan a TMC2209 **kis fém potméter csavarjához** érintve a feszültséget.
- Tekerd óvatosan (kerámia vagy szigetelt kis csavarhúzóval!), amíg **`0.75 – 0.85 V`** nem lesz! Így erősek a motorok, de nem melegszenek túl és nem olvasztják meg a 3D-nyomtatott PETG tartót.

---

### 6. SZAKASZ — Az 5-Lépéses Füstmentes Első Bekapcsolás!

Kövesd szigorúan ezt a sorrendet:
- [ ] **1. Szakadásvizsgálat (Áram NÉLKÜL!):** Multiméter sípolós állásban érintsd össze a `12V`–`GND`, `5V`–`GND` és `3.3V`–`GND` pontokat. **NEM szabad folyamatosan sípolnia!** *(Egy pici pillanatnyi csippanás a kondenzátorok töltődése miatt normális, de folyamatos sípolás = zárlat → keresd meg, mielőtt áramot adsz rá!)*
- [ ] **2. Csak USB-C (12V tápegység még KIHÚZVA!):** Dugd össze az ESP32-S3-at a Mac-eddel USB-C kábellel. Az ESP32 kék/piros LED-je kigyullad, semmi nem forrósodik.
- [ ] **3. Szenzor-teszt USB-n:** Nyisd meg a soros monitort (`921600 baud`), és küldd el: `{"seq":1,"cmd":"READ_SENSORS"}`. Ellenőrizd, hogy jön vissza JSON válasz, és ha ujjal megnyomod az endstopokat, `true`-ra váltanak!
- [ ] **4. 12V bekapcsolása & `HOME` ujj-teszt:** Ellenőrizd, hogy mindhárom motor be van dugva, dugd be a 12V-ot, majd küldd el a `{"seq":2,"cmd":"HOME"}` parancsot! Először **ujjal nyomd meg az endstopot**, hogy lásd, a motor azonnal megáll!
- [ ] **5. BaryTwin Web UI indítása & Fázis 0 üres-asztal tára:** Futtasd a terminálban a `./scripts/dev.sh` parancsot, nyisd meg a `http://127.0.0.1:5173/` oldalt, a jobb oldali panelen válts **`ESP32 SERIAL`** módra, válaszd ki a `/dev/cu.usbmodem...` portot és kattints a **`Connect`** gombra. **ÜRES asztallal** kattints a **`Zero Empty Table (Phase 0)`** gombra (felveszi a 5 szögű billentési tárát + a 72 pontos 3D mágneses háttérteret!), majd tedd rá a mérendő tárgyat és nyomd meg a **`Run Scan`** gombot!
