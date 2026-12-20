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

## 5. Választott Gyártási Stratégia (Spiral 5 CAD alapja)
- **3D nyomtatás:** **Craftbot FLOW IDEX** (`425×250×250 mm`) + **Craftbot FLOW XL** (`300×200×500 mm`), **PETG** (merevség + hőtűrés a NEMA17 motorok mellett), `0.4 mm` fúvóka, `0.2 mm` rétegmagasság, `0.25 mm` illesztési hézag, `3–4` fal, `25–30%` gyroid infill. Export formátumok: **`.stl` + `.3mf`** (CraftWare-hez) és **`.step`** (paraméteres CAD mesterfájl).
- **Lézervágás:** **Rainbow RBL4060** (`dxf` R14 + `svg`) a `Ø150 mm` × `3 mm` cserélhető **akril csúszólap** gyors és tökéletesen sík kivágásához!
