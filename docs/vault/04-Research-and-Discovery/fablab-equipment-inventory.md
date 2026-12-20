---
title: "FabLab Eszközpark & Gyártási Képességek"
status: active
last_updated: 2026-12-20
tags: [twinforge, fablab, manufacturing, 3d-printing, laser-cutting]
---

# FabLab Eszközpark & Gyártási Képességek

Vissza: [[00-MOC-Project-Hub]] | Hardver & Szenzorok: [[hardware-and-sensor-notes]]

Az alábbi géppark áll rendelkezésre a **TwinForge 3D** fizikai prototípusának legyártásához (a 2026-12-20-án feltöltött FabLab tájékoztató alapján):

---

## 1. 3D Nyomtatók

| Gép | Technológia | Nyomtatási térfogat (X×Y×Z) | Extruder / Felbontás | Támogatott anyagok | Slicer & Input fájlok | TwinForge 3D szerep |
| :--- | :---: | :---: | :---: | :--- | :--- | :--- |
| **Craftbot FLOW IDEX** | FDM / FFF | **425 × 250 × 250 mm** | 2 extruder (IDEX), **0.4 mm** fúvóka, 1.75 mm szál | PLA, PETG/CPE, ASA, ABS, CARBON, **PVA**, HIPS | **CraftWare** (`obj`, `stl`, `3mf`) | Fő szerkezeti elemek egyben (`base_frame`, `tilt_cradle`, `loadcell_spider`, `turntable_platter`), PVA oldható támasz bonyolult zsebekhez |
| **Craftbot FLOW XL** | FDM / FFF | **300 × 200 × 500 mm** | 1 extruder, **0.4 mm** fúvóka, 1.75 mm szál | PLA, PETG/CPE, ASA, ABS, CARBON, PVA, HIPS | **CraftWare** (`obj`, `stl`, `3mf`) | Magas alkatrészek egyben nyomtatása toldás nélkül (**Z-sín torony**, telefontartó állvány) |
| **Formlabs Form 3B+** | SLA (gyanta) | **145 × 145 × 185 mm** | **25 mikron** (biokompatibilis SLA) | Formlabs gyanták | PreForm (`stl`, `obj`) | Opcionális nagypontosságú alkatrészek (csigakerék/fogaskerék, MMC5983MA/LSM6DSO mikro-tartó) |

---

## 2. Lézervágók

| Gép | Lézer teljesítmény | Munkaasztal mérete | Ajánlott anyagok | Input fájlformátum | TwinForge 3D szerep |
| :--- | :---: | :---: | :--- | :---: | :--- |
| **Rainbow RBL4060** | CO2 **80W** | **580 × 400 mm** | 3–5 mm rétegelt lemez, akril, sörkartont stb. | **`svg`, `dxf` (R14)** | **Cserélhető 3 mm-es akril csúszólapok (`Ø150 mm`)**, alaplap-merevítés, precíz furatminták |
| **Makeblock Laserbox** | CO2 **40W** | **500 × 300 mm** | 3 mm rétegelt lemez | **`svg`** | Gyors prototípus-sablonok, burkolatpanelek |

---

## 3. Digitális Varró-, Hímző- és Interlock Gépek

| Gép | Főbb jellemzők | TwinForge 3D szerep |
| :--- | :--- | :--- |
| **Brother BQ25** | 25 varróprogram, egyenes/cikk-cakk, 4-lépéses gomblyuk, stretch, **overlock**, gumizó, rejtett öltés | Cserélhető **szövet csúszólap-betét** szegése, kábelköteg-hüvely |
| **Brother M280D** | 125 hímzésminta, 181 öltésminta, színes érintőkijelző, USB, automata tűbefűző & szálvágó | Egyedi TwinForge 3D szövet-betét / porvédő hímzése |

---

## 4. Hagyományos Műhelyeszközök & Szerszámok
- **Black+Decker BDCD8** akkus csavarozók
- **Dremel** csiszolókészlet *(utómunka, furatok sorjázása, tengelyvágás)*
- **Makita** bitkészlet
- **Bosch PST800PEL** dekopírfűrész
- **Bosch PKP18E** ragasztópisztolyok
- **Yato** szerszámkészlet
- Csavarhúzók, ollók, szikék, csipeszek, tűreszelők

---

## 5. Mobilis FabLab (Széchenyi István Egyetem) Szabályzat & Választott Gyártási Stratégia
- **KÖTELEZŐ KORLÁT:** **3D nyomtatás esetén max. 8 óra alatt elkészülő tárgyak** nyomtatását vállalják (hosszabb projektek több részletben).
- **Hibrid Megoldás (100% 8 órán belül!):**
  - **Rainbow RBL4060 CO2 80W lézervágó (~5 perc):** `01a_base_deck_laser_r12.dxf` (`330×236×5 mm` rétegelt lemez alaplap) + `05_slip_insert_laser_r12.dxf` (`Ø150×3 mm` akril csúszólapok).
  - **Craftbot FLOW IDEX / XL (5 db 3.8–6.5 órás kör, összesen ~650 g = 1 tekercs PETG!):** Minden egyes 3D-nyomtatott alkatrész `1.2 – 5.5 óra` között van (`01b_trunnion_post` ×2, `01c_tilt_motor_bracket`, `01d_electronics_tray`, `02_tilt_cradle`, `03_loadcell_spider`, `04_turntable_platter`, `06a_z_base_block`, `06c_z_top_cap`, `06b_mag_carriage`, `07_led_ring_and_phone_mount`).
