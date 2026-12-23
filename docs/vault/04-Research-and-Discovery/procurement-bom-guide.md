---
title: "BaryTwin — Részletes Beszerzési & Rendelési Útmutató (Magyar + Külföldi)"
status: active
last_updated: 2026-12-22
tags: [twinforge, bom, procurement, sourcing, sensors, budget]
---

# BaryTwin — Beszerzési & Rendelési Útmutató (Legolcsóbb, Szenzor-kompromisszum Nélkül!)

Vissza: [[00-MOC-Project-Hub]] | Bekötési rajz: [[wiring-diagram]] | FabLab Nyomtatás: `cad/PRINT_AND_ASSEMBLY_GUIDE.md`

---

## 1. Az Aranyszabály: Hol spórolj, és hol TILOS spórolni?

| Kategória | Stratégia | Indoklás |
| :--- | :---: | :--- |
| **MMC5983MA Magnetométer + LSM6DSO IMU** | **TILOS spórolni!** *(Eredeti SparkFun EU-ból)* | Olcsó kínai klónoknál hatalmas a hőmérséklet-drift és zaj → tönkreteszi a mágneses dipólus-lokalizációt és a $0^\circ\text{–}40^\circ$ dőlésmérést. **Botland.store** (EU/Lengyelország, nincs vám!) polcon tartja mindkettőt eredeti SparkFun minőségben! |
| **3× 1 kg Mérőcella + HX711** | **Eredeti/megbízható forrás** *(HEStore vagy jó értékelésű AliExpress Choice)* | A 3D súlypont (`CoM`) pontossága ezen múlik. Ha AliExpressről rendeled, nézd meg, hogy mind a 3 cella azonos gyártmány (`YZC-131` 1 kg) legyen! |
| **ESP32-S3, TMC2209, NEMA17, T8 orsó, LM8UU, 608ZZ, LED, endstop** | **ITT SPÓROLJ NAGYOT!** *(AliExpress Choice)* | Ugyanazok a gyárak gyártják, mint amit a hazai boltok 2× áron adnak tovább. **AliExpress Choice** csomagban az ÁFA már benne van, ~3 800 Ft fölött ingyenes a szállítás, és 7–12 nap alatt megérkezik! |
| **Alaplap + Csúszólapok + Szilikon + Szövet** | **Mobilis FabLab + konyhai alapanyag** | A `5 mm` rétegelt lemez alaplap és `3 mm` akril csúszólap lézervágva filléres, a szilikon betét pedig 1 db sima `1 mm` konyhai szilikon sütőlap (~1 000 Ft). |

---

## 2. Teljes Alkatrész-táblázat (Külföldi vs. Magyar Árak & Linkek)

*(Árfolyam becslés: `1 EUR ≈ 400 Ft`, az árak bruttó/ÁFA-s irányárak 2026-os webshop-adatok alapján.)*

| # | Alkatrész | Db | Legolcsóbb Külföldi (Ár + Link) | Legolcsóbb Magyar (Ár + Link) | Ajánlott választás |
| :-: | :--- | :-: | :--- | :--- | :--- |
| **1** | **MMC5983MA** 18-bit I2C magnetométer *(SparkFun Qwiic)* | 1 | **~8 200 Ft** (`20.50 €`) — [Botland.store](https://botland.store/search?s=MMC5983MA) *(vagy [Mouser](https://www.mouser.hu/c/?q=MMC5983MA) `~16.43 €` + ÁFA)* | Ritka / eMAG partner `~7 500–9 000 Ft` — [eMAG](https://www.emag.hu) | **Külföldi (Botland.store)** — eredeti SparkFun, EU, nincs vám! |
| **2** | **LSM6DSO** 6-axis I2C IMU *(SparkFun Qwiic)* | 1 | **~7 550 Ft** (`18.90 €`) — [Botland.store](https://botland.store/search?s=LSM6DSO) *(vagy [Mouser](https://www.mouser.hu/c/?q=LSM6DSO) `~15.05 €` + ÁFA)* | Csak nyers IC; *olcsóbb alternatíva:* **MPU6050 (GY-521)** `~1 500 Ft` — [Elektrobot](https://www.elektrobot.hu) / [Modulshop](https://modulshop.hu) | **Botland.store (LSM6DSO)** a legjobb minőséghez *(vagy MPU6050 ha −6 000 Ft kell)* |
| **3** | **ESP32-S3-DevKitC (N16R8 — 16MB Flash / 8MB PSRAM)** | 1 | **~1 900 – 2 500 Ft** (`4.5–6 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-ESP32-S3-N16R8-DevKitC.html) | **~4 450 Ft** — [HEStore.hu](https://www.hestore.hu/search.php?q=ESP32-S3) | **AliExpress Choice** (−2 200 Ft) vagy **HEStore** (1–2 nap) |
| **4** | **1 kg Mérőcella (`YZC-131`) + HX711 ADC modul** | 3 szett | **~2 400 – 3 300 Ft** (`3 × 2–2.7 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-HX711-1kg-load-cell.html) | **~5 550 Ft** (`3×1350 + 3×500 Ft`) — [HEStore.hu](https://www.hestore.hu/search.php?q=HX711) | **HEStore.hu** (garantáltan azonos `YZC-131` széria) vagy jó értékelésű AliExpress |
| **5** | **TMC2209 léptetőmotor driver** (hűtőbordával) | 3 | **~3 200 – 4 500 Ft** (`3 × 2.5–3.5 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-TMC2209-stepper-driver.html) | **~7 500 Ft** (`3 × 2500 Ft`) — [HEStore.hu](https://www.hestore.hu/search.php?q=TMC2209) / [Variometrum](https://variometrum.hu) | **AliExpress Choice** *(BIGTREETECH / MKS TMC2209 v1.2/v1.3 — eredeti és fele ár!)* |
| **6** | **NEMA 17 léptetőmotor** (`17HS4401` / `42HS40`, ~0.4 Nm) | 3 | **~9 500 – 11 500 Ft** (`3 × 8–9.5 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-NEMA17-17HS4401.html) | **~13 500 – 16 000 Ft** — [Variometrum](https://variometrum.hu) / [3DJake.hu](https://www.3djake.hu) | **AliExpress** *(vagy 2× NEMA17 + 1× `28BYJ-48` Z-re: −3 000 Ft)* |
| **7** | **T8 menetes orsó (`250 mm`, `8 mm lead` / 4-start!) + réz anya + `5×8 mm` kuplung** | 1 szett | **~1 500 – 2 200 Ft** (`4–5.5 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-T8-lead-screw-250mm-nut-coupler.html) | **~3 000 – 4 000 Ft** — [3DJake.hu](https://www.3djake.hu) / [Variometrum](https://variometrum.hu) | **AliExpress Choice** *(figyelj: `8 mm lead`!)* |
| **8** | **Ø8 mm × 250 mm lineáris acélrúd** (2× Z-sín + 1× alapanyag a 45 és 54 mm-es tengelycsonkokhoz) | 3 | **~2 000 – 2 800 Ft** (`5–7 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-8mm-linear-rod-250mm.html) | **~3 000 – 4 000 Ft** — CNC / 3D webshop | **AliExpress** *(vagy hazai CNC bolt, Dremellel vágva)* |
| **9** | **LM8UU lineáris csapágy** (2 db) + **608ZZ csapágy** (3 db) | 2+3 | **~1 000 Ft** (`2.5 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-LM8UU-608ZZ.html) | **~1 900 Ft** — [3DJake.hu](https://www.3djake.hu) / [Kofex.hu](https://www.kofex.hu) | **AliExpress Choice** |
| **9b** | **GT2 `20T` (5 mm) + `60T` (8 mm) szíjtárcsa + `GT2-200mm` zárt szíj** *(3:1 billentő hajtás)* + **`5 mm` alumínium karimás kuplung** *(forgóasztal)* + **`6× M4×12 mm` távtartó** | 1 szett | **~2 400 Ft** (`6 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-GT2-20T-60T-200mm-belt.html) | **~4 500 Ft** — [3DJake.hu](https://www.3djake.hu) / [Variometrum](https://variometrum.hu) | **AliExpress Choice** *(20T: 5 mm, 60T: 8 mm, 200 mm zárt szíj, `12 mm` távtartó — NEM 25 mm!)* |
| **10** | **`50 cm` WS2812B 5V LED szalag (60 LED/m = 30 LED)** + **2× Endstop** + **DuPont + 3× 100µF/25V kondi + 470Ω** | 1 szett | **~1 500 Ft** (`3.8 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-WS2812B-LED-strip-50cm-60led.html) | **~3 100 Ft** — [HEStore.hu](https://www.hestore.hu) | **AliExpress Choice** *(a 30-LED szalag pontosan körbeéri a `Ø164 mm`-es LED-gyűrűt!)* |
| **11** | **12V 5A (60W) tápegység + DC aljzat + LM2596-5V Buck** | 1 szett | **~3 500 Ft** (`9 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-12V-5A-power-supply-LM2596.html) | **~6 500 – 7 500 Ft** — [HEStore.hu](https://www.hestore.hu/search.php?q=LM2596) | **HEStore.hu** *(tápegységnél biztonságosabb a CE-s hazai táp!)* |
| **12** | **Lineáris polarizációs fólia** (öntapadós, min. 10×10 / 20×20 cm) | 1 | **~1 200 – 1 800 Ft** (`3–4.5 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-linear-polarizing-film-sheet.html) | **~2 500 – 6 500 Ft** — [Neomagnet.hu](https://www.neomagnet.hu) / [Fotoplus.hu](https://www.fotoplus.hu) | **AliExpress Choice** vagy **Neomagnet.hu** |
| **13** | **6×2 mm neodímium mágnes (6 db) + M3/M4 csavarok + `6× M4` alátét + `2× M3×25 mm` távtartó + NYLON M2.5/M3 csavarok** | 1 csomag | **~1 000 Ft** (`2.5 €`) — [AliExpress](https://www.aliexpress.com/w/wholesale-M3-nylon-screw-kit.html) | **~1 500 Ft** — Vasbolt / [Neomagnet.hu](https://www.neomagnet.hu) | **AliExpress** *(nylon csavar + távtartó szett)* + helyi vasbolt |
| **14** | **5 mm rétegelt lemez + 3 mm akril + 1 mm szilikon lap + szövet** | 1 szett | — | **~1 500 – 2 500 Ft** (Mobilis FabLab + konyhai szilikonlap) | **Helyben (FabLab + háztartási bolt)** |

---

## 3. Hogyan célszerű berendelned? (Az Optimális 3-Kosaras Stratégia)

Ez a kombináció adja a **legalacsonyabb összköltséget ÚGY, hogy a kritikus szenzorok 100%-ban eredeti, labor-minőségű SparkFun/ST/MEMSIC chipek maradnak**:

### 🛒 1. Kosár — **Botland.store** (EU / Lengyelország — ~3–5 munkanap, nincs vám!)
- `1×` **SparkFun Micro Magnetometer – MMC5983MA (Qwiic)** (`~20.50 €`)
- `1×` **SparkFun 6DoF Breakout – LSM6DSO (Qwiic)** (`~18.90 €`)
- `2×` **SparkFun Qwiic-to-Breadboard / DuPont kábel** *(JST-SH 4-pin → 4× DuPont, `~1.50 €/db`, hogy forrasztás nélkül tudd bekötni az ESP32-re!)*
- *Szállítás Magyarországra:* ~`5–7 €`
- **Kosár összesen:** **~19 000 Ft** *(Ha 7 500 Ft-ot spórolnál, az LSM6DSO-t kihagyhatod és vehetsz helyette 1 500 Ft-os MPU6050-et itthon — a firmware mindkettőt automatikusan felismeri!)*

### 🛒 2. Kosár — **AliExpress „Choice”** (7–12 nap, ingyenes szállítás, ÁFA benne van!)
Tedd egyetlen Choice kosárba az összes olcsó, szabványos elektronikai és mechanikai alkatrészt:
- `1×` ESP32-S3-DevKitC N16R8 (`~2 200 Ft`)
- `3×` BIGTREETECH/MKS TMC2209 driver hűtőbordával (`~3 800 Ft`)
- `3×` NEMA 17 (`17HS4401`) motor (`~10 000 Ft`)
- `1×` T8 `250 mm` orsó (**`8 mm lead` / 4-start**) + réz anya + `5×8 mm` kuplung (`~1 800 Ft`)
- `3×` Ø8 mm × 250 mm lineáris rúd (`~2 400 Ft`). Az egybefüggő billentőtengely ütközik a forgatómotorral. A harmadik rúdból készülnek a 45 és 54 mm-es csonkok.
- `2×` LM8UU + `3×` 608ZZ csapágy (`~1 000 Ft`)
- `1×` GT2 `20T` (5 mm) + `60T` (8 mm) szíjtárcsa + `GT2-200mm` zárt szíj + `5 mm` alumínium karimás kuplung + `6× M4×12 mm` távtartó (`~2 400 Ft`)
- `1×` `50 cm` WS2812B 5V LED szalag (60 LED/m) + `2×` endstop + DuPont kábelköteg (`~1 500 Ft`)
- `1×` Lineáris polarizációs fólia 20×20 cm (`~1 500 Ft`)
- `1×` M3 nylon csavar-szett + 6×2 mm mágnesek (`~1 000 Ft`)
- **Kosár összesen:** **~27 400 Ft** *(szállítással együtt!)*

A névleges szereléshez szükséges még egy Ø16 × 8 mm-es, Ø8 mm furatú tengelygyűrű. Ennek árát a becslés nem tartalmazza. A billentőmotorhoz a terv négy M3×14 csavart feltételez. A 10 mm-es tartón alátét nélkül 4 mm-rel nyúlnak túl. Rendelés előtt ellenőrizd a motor megengedett becsavarási mélységét és a szíjtárcsák méreteit a `cad/PRINT_AND_ASSEMBLY_GUIDE.md` alapján.

### 🛒 3. Kosár — **HEStore.hu** (Magyar — 1–2 nap) + Helyi bolt
- `3×` `YZC-131-SCL-1` (1 kg mérőcella) + `3×` `HX711-M` modul (`~5 550 Ft`) *(azonos, megbízható széria!)*
- `1×` CE-s **12V 5A tápegység** + `DC-21SC` aljzat + `LM2596-5V` Buck + `3× 100µF/25V` kondi + `470Ω` ellenállás (`~7 000 Ft`)
- Helyben: `1 mm` szilikon sütőlap + M3/M4 acélcsavarok + `6× M4` alátét + `2× M3×25 mm` távtartó (Z-Home endstophoz) (`~1 500 Ft`)
- **Kosár összesen:** **~14 000 Ft**

---

### Végső Költségösszesítő (Őszinte számok, rejtett költség nélkül)
- **Ajánlott „Zéró Szenzor-kompromisszum” csomag (Botland + AliExpress Choice + HEStore):** **~58 000 – 60 000 Ft** *(eredeti SparkFun MMC5983MA + LSM6DSO + CE-s 12V táp + azonos YZC-131 cellák + teljes GT2/kuplung hajtás!)*
- **Budget csomag (LSM6DSO helyett MPU6050 + HX711 & 12V táp is AliExpressről):** **~39 000 – 44 000 Ft** *(a magnetométer továbbra is eredeti SparkFun MMC5983MA marad!)*
- **Időzítés tipp:** Először az **AliExpress Choice** és a **Botland.store** kosarat rendeld meg (mivel ezek 1–2 hétig utaznak) — amíg úton vannak, a **Mobilis FabLabban** kényelmesen le tudod vágni a 2 lézerlapot és kinyomtatni az 5 rövid, 8 órán belüli 3D kört!
