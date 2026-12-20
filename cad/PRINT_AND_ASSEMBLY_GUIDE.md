# TwinForge 3D — Részletes, Laikusbarát 3D Nyomtatási, Lézervágási & Összeszerelési Útmutató

> **Cél:** Ez az útmutató úgy lett megírva, hogy **akkor is hibátlanul meg tudd építeni a gépet**, ha most először használsz 3D nyomtatót vagy lézervágót a FabLabban. Minden lépés végén találsz egy **Ellenőrző pipát** — csak akkor lépj tovább, ha az rendben van!

---

## 0. Mielőtt bemész a Mobilis FabLabba (Pendrive előkészítése)

> **Mobilis FabLab 8 órás szabály (100%-ban betartva!):** A tervezést átalakítottuk úgy, hogy **EGYETLEN 3D-nyomtatott alkatrész sem haladja meg az 5.5–6 órát**, a nagy alaplapot pedig **2 perc alatt lézervágod ki 5 mm-es rétegelt lemezből**! Így az egész gép **1 tekercs (~650 g) PETG-ből** kijön!

Másold fel egy **üres vagy tiszta pendrive-ra** a repó `cad/exports/` mappájából az alábbi fájlokat:

### Lézervágáshoz (Rainbow RBL4060 — 80W CO2 — összesen ~5 perc!):
- `01a_base_deck_laser_r12.dxf` *(vagy `.svg` — **330 × 236 mm** alaplap, **5 mm-es rétegelt lemezből**!)*
- `05_slip_insert_laser_r12.dxf` *(vagy `.svg` — **Ø150 mm** csúszólap, **3 mm-es akrilból**, 3 db!)*

### 3D Nyomtatáshoz (Craftbot FLOW IDEX / XL — minden darab bőven 8 óra ALATT!):
- `01b_trunnion_post.3mf` *(**2 db-ot nyomtass belőle!** — billentő csapágytorony, ~1.2 óra/db)*
- `01c_tilt_motor_bracket.3mf` *(billentő NEMA17 motortartó, ~1.5 óra)*
- `01d_electronics_tray.3mf` *(ESP32-S3 + TMC2209 doboz, ~1.8 óra)*
- `02_tilt_cradle.3mf` *(billentő bölcső, ~5.5 óra)*
- `03_loadcell_spider.3mf` *(3-ágú mérőcella-tartó csillag, ~2.8 óra)*
- `04_turntable_platter.3mf` *(forgóasztal korong, ~4.5 óra)*
- `06a_z_base_block.3mf` *(Z-sín alsó motor- és rúdtartó, ~2.2 óra)*
- `06c_z_top_cap.3mf` *(Z-sín felső csapágy- és rúdtartó sapka, ~1.5 óra)*
- `06b_mag_carriage.3mf` *(magnetométer kocsi, ~1.5 óra)*
- `07_led_ring_and_phone_mount.3mf` *(LED-gyűrű + telefontartó kar, ~3.8 óra)*

*(Tipp: ha a CraftWare valamiért nem szereti a `.3mf`-et, ugyanezek a fájlok `.stl` formátumban is ott vannak ugyanabban a mappában — az `.stl` 100%-ban ugyanaz a 3D modell!)*

---

## 1. RÉSZ — 3D Nyomtatás a Mobilis FabLabban (4 rövid, 8 órán belüli kör!)

Így tudod a legokosabban beadni a Mobilis FabLab „max. 8 órás” szabálya szerint (minden tálca **4–6 óra** alatt lefut egyetlen **Craftbot FLOW IDEX**-en!):

| Kör / Tálca | Fájlok a tálcán | Össz. idő | Hogyan feküdjenek az asztalon? | Kell Support? |
| :---: | :--- | :---: | :--- | :--- |
| **1. kör** | `01b_trunnion_post.3mf` (**2×**) + `01c_tilt_motor_bracket.3mf` + `01d_electronics_tray.3mf` | **~5.5 óra** | Mindegyik **lapjával lefelé** (a nagy talpukon) | **Nem kell** |
| **2. kör** | `02_tilt_cradle.3mf` | **~5.5 óra** | **Lapjával lefelé** (a két fül felfelé nézzen) | **Nem kell** |
| **3. kör** | `03_loadcell_spider.3mf` + `06a_z_base_block.3mf` + `06c_z_top_cap.3mf` | **~6.5 óra** | Mindegyik **lapjával lefelé** | **Nem kell** |
| **4. kör** | `04_turntable_platter.3mf` + `06b_mag_carriage.3mf` | **~6.0 óra** | `04_turntable_platter`: süllyesztett tálca **felfelé**; `06b_mag_carriage`: 3 nagy lyuk függőlegesen | Csak `06b_mag_carriage` kinyúló karja alá (PVA/sima) |
| **5. kör** | `07_led_ring_and_phone_mount.3mf` | **~3.8 óra** | **FORDÍTSD FEJJEL LEFELÉ (180° X-forgatás)!** Így a sima teteje fekszik az asztalon! | **Nem kell** (ha fejjel lefelé fordítottad!) |

### Mit jelentenek a CraftWare beállítások? (Pontosan ezeket írd be!)
Amikor megnyitod a **CraftWare** programot a FabLab gépén, válaszd ki a nyomtatót (**Craftbot FLOW IDEX** vagy **FLOW XL**), az anyagot (**PETG** ajánlott, mert bírja a motorok melegét; ha nincs PETG, jó a **PLA** is, csak a motorok `Vref` áramát tartsd alacsonyan!), és ellenőrizd ezeket a számokat:

- **Nozzle (Fúvóka):** `0.4 mm` *(ez van a gépekben)*
- **Layer Height (Rétegmagasság):** `0.20 mm` *(jó egyensúly a gyorsaság és a pontosság között; a `06b_mag_carriage`-nál lehet `0.15 mm`)*
- **Perimeters / Walls / Shell (Falszám):** `3` — kivéve a **`03_loadcell_spider`** és **`01_base_frame`** esetén, ott legyen **`4`**, hogy sziklaszilárd legyen és ne hajoljon meg a súly alatt!
- **Top / Bottom Layers (Alsó/felső fedőréteg):** `5`
- **Infill (Kitöltés):** `25%` (minta: **Gyroid** vagy **Grid**) — a **`03_loadcell_spider`** és **`02_tilt_cradle`** esetén **`35%`**!
- **Brim (Karima az alja köré):** Kapcsold be (`5 mm`) a **`01_base_frame`** és **`06a_z_rail_tower`** esetén, hogy a sarkok biztosan ne váljanak fel nyomtatás közben!

### Nyomtatás előtti 3 másodperces ellenőrzés (Soha ne hagyd ki!):
- [ ] Kattints a **Slice (Szeletelés)** gombra, és nézd meg a **Preview (Előnézet)** képet!
- [ ] A `07_led_ring_and_phone_mount` biztosan **fejjel lefelé** (sima felével lefelé) fekszik?
- [ ] A `06a_z_rail_tower` biztosan a **Craftbot FLOW XL**-re (300×200×500 mm) van szeletelve?
- [ ] Az első rétegnél (az első 5 percben) maradj a gép mellett: ha szépen, egyenletesen tapad az asztalra, akkor otthagyhatod!

---

## 2. RÉSZ — Lézervágás a Mobilis FabLabban (Rainbow RBL4060 — 80W CO2, ~5 perc!)

Két dolgot vágunk ki lézerrel, mindkettőnél **1. KÉK réteg (`CUT_INNER`) először**, **2. PIROS réteg (`CUT_OUTER`) másodszor**:

### A) Az alaplap kivágása (`01a_base_deck_laser_r12.dxf` — 2 perc!)
1. Kérj a FabLabban **5 mm vastag rétegelt lemezt** (min. `350 × 260 mm` — ez kifejezetten ajánlott anyag a Rainbow RBL4060-on!).
2. Nyisd meg a `01a_base_deck_laser_r12.dxf` (vagy `.svg`) fájlt, és ellenőrizd a külső téglalap méretét: pontosan **`330.0 × 236.0 mm`** legyen!
3. Vágási sorrend: **1. KÉK (összes csavarlyuk)** → **2. PIROS (külső téglalap)**.

### B) A 3 cserélhető csúszólap kivágása (`05_slip_insert_laser_r12.dxf` — 3 perc!)
1. Kérj **3 mm vastag akril (plexi) lapot** (min. `170 × 170 mm`, 3 koronghoz `500 × 170 mm`).
2. Nyisd meg a `05_slip_insert_laser_r12.dxf` (vagy `.svg`) fájlt, és ellenőrizd: a nagy kör pontosan **`150.0 × 150.0 mm`** legyen!
3. Vágási sorrend: **1. KÉK (`CUT_INNER` — középső jelölőlyuk + ujj-bevágás)** → **2. PIROS (`CUT_OUTER` — `Ø150 mm` kör)**. Vágj ki **3 db**-ot, majd húzd le a védőfóliát!

### A 3 cserélhető csúszólap elkészítése:
- **1. korong (Akril):** Kész is! Töröld le alkoholos kendővel, hogy tiszta, tükörsima legyen.
- **2. korong (Szilikon robotujj-felület):** Vágj ki egy `Ø148 mm`-es kört vékony (`1 mm`) szilikon sütőlapból, és ragaszd fel az egyik akril korong tetejére (kétoldalas ragasztószalaggal vagy vékonyan elkent ragasztóval, buborékmentesen!).
- **3. korong (Szövet felület):** Vágj ki egy `Ø160 mm`-es kört pamut/vászon szövetből, a **Brother BQ25** varrógépen egy gyors overlock/cikk-cakk öltéssel szegd el a szélét, hogy ne foszoljon, majd feszítsd rá és ragaszd a 3. akril korong hátoldalára a **Bosch PKP18E** ragasztópisztollyal!

- [ ] **Ellenőrzés:** Mindhárom `Ø150 mm`-es korong simán, szorulás nélkül becsúszik a kinyomtatott `04_turntable_platter` tálcájába?

---

## 3. RÉSZ — Utómunka & Mechanikai Összeszerelés (Lépésről-lépésre)

### Mielőtt csavaroznál — gyors utómunka (5 perc):
- Szedd le a 3D nyomtatott alátámasztásokat (csípőfogóval / kézzel; ha PVA támaszt használtál az IDEX-en, áztasd langyos vízbe 30 percre, amíg teljesen feloldódik!).
- Ha valamelyik csavarlyukba vagy csapágyfészekbe egy kis műanyag sorja lóg, a FabLab **tűreszelőjével** vagy **Dremel** csiszolójával óvatosan tisztítsd ki. **Ne erőltesd be a csapágyat kalapáccsal**, mert elrepedhet a nyomat — finoman, kézzel vagy satuval/szorítóval nyomd a helyére!

---

### 1. Lépés: Alapváz (`01_base_frame`) előkészítése
1. Nyomj be **2 db `608ZZ` csapágyat** az alapváz két oldalán álló torony nagy kerek lyukaiba.
2. Csavarozd fel a **Billentő NEMA17 motort** a külső oldali motortartó lemezre **4 db `M3×10 mm`** csavarral.
3. Csavarozd fel a **Billentés Home végálláskapcsolót** a `-X` oldali kis bakra **2 db `M2.5 / M3`** csavarral (vagy kis darab ragasztóval rögzítsd stabilan).
4. Alul a 4 sarokba tekerj `M4` csavarokat / ragassz 4 kis gumilábat, hogy ne csúszkáljon az asztalon.
- [ ] **Ellenőrzés:** A két `608ZZ` csapágy stabilan ül, nem esik ki, és a belső gyűrűje szabadon forog.

### 2. Lépés: Billentő Bölcső (`02_tilt_cradle`) & IMU beszerelése
1. Helyezd a **LSM6DSO** (vagy **MPU6050**) gyorsulásmérő modult laposan a bölcső `+X` oldalán lévő téglalap alakú zsebbe. Rögzítsd `M3` csavarral vagy kétoldalas szivacsos ragasztóval — **fontos, hogy párhuzamos legyen a bölcső élével és ne billegjen!**
2. Tedd be a bölcsőt az alapváz két csapágytornya közé, és dugd át a **`Ø8 mm × 200 mm` acéltengelyt** az egyik csapágyon → bölcső fülén → másik csapágyon keresztül.
- [ ] **Ellenőrzés:** A bölcső simán, akadás nélkül tud billenni $0^\circ$ és $40^\circ$ között, és $0^\circ$-nál (vízszintesen) pontosan megnyomja a billentés végálláskapcsolót!

### 3. Lépés: 3× Mérőcella (`03_loadcell_spider`) & Forgóasztal (`04_turntable_platter`)
> ⚠️ **KRITIKUS SZABÁLY A MÉRŐCELLÁKNÁL!**
> Nézd meg a 3 db alumínium mérőcella oldalát: mindegyiken van egy **kis gravírozott nyíl** és az `1 kg` felirat.
> - A **nyílnak LEFELÉ** (a föld felé) kell mutatnia!
> - A mérőcella egyik vége (a vezeték felőli) a **`03_loadcell_spider`** csillaghoz csavarozódik, a másik vége (a nyíl alatti) a **`04_turntable_platter`** forgóasztalhoz — és a **két alkatrész közt maradnia kell ~2–3 mm légrésnek**, hogy a mérőcella szabadon tudjon hajlani! (Használj 2-2 alátétet távtartónak, ha hozzáérne!)

1. Csavarozd a **Forgató NEMA17 motort** a `03_loadcell_spider` közepébe **4 db `M3×10 mm`** csavarral.
2. Csavarozd a `03_loadcell_spider`-t a `02_tilt_cradle` tetejére **3 db `M4×16 mm`** csavarral.
3. Szereld fel a **3 db `1 kg` mérőcellát** a 3 ágra (`0°, 120°, 240°`, pontosan `R = 75.0 mm` sugáron!), majd csavarozd rá a **`04_turntable_platter`** forgóasztalt.
4. Ragaszd be a **6 db `Ø6×2 mm` neodímium mágnest** a forgóasztal 6 kis kerek zsebébe (mindegyik ugyanazzal a pólussal felfelé, pillanatragasztóval).
- [ ] **Ellenőrzés:** Ha az ujjaddal megnyomod a forgóasztal szélét, érzed, hogy csak a 3 mérőcella tartja, sehol nem ér le a műanyaghoz!

### 4. Lépés: Z-sín Mágneses Röntgen Torony (`06a_z_rail_tower` + `06b_mag_carriage`)
1. Nyomj be **2 db `LM8UU` lineáris csapágyat** a `06b_mag_carriage` két szélső kerek lyukába, és csavarozd rá középre a **T8 réz anyát**.
2. **FONTOS (MÁGNESES HIGIÉNIA!):** Helyezd az **MMC5983MA magnetométer** panelt a `06b_mag_carriage` kinyúló karjának végén lévő zsebbe, és rögzítsd **KIZÁRÓLAG MŰANYAG (NYLON) CSAVARRAL** vagy egy pötty meleg ragasztóval! *(Acélcsavar meghamisítaná a mágneses mérést!)*
3. Szereld alulra a Z-tengely motorját, tedd rá az **`5×8 mm` kuplungot**, fűzd be a **T8 menetes orsót** és a **2 db `Ø8 mm × 210 mm` sima acélrudat** a `06b_mag_carriage`-on keresztül a torony felső `608ZZ` csapágyába.
4. Rögzítsd a Z-Home végálláskapcsolót a torony aljára úgy, hogy a kocsi alsó végállásban megnyomja.
5. Csavarozd fel a kész tornyot a `01_base_frame` `+X` oldalára **4 db `M4×16 mm`** csavarral.
- [ ] **Ellenőrzés:** Kézzel megforgatva a T8 orsót, a magnetométer-kocsi simán, akadás nélkül jár fel-le, és a szenzor pontosan `~14 mm`-re áll a forgóasztal szélétől (`R_s = 95 mm` a középponttól)!

### 5. Lépés: LED-gyűrű & Telefontartó (`07_led_ring_and_phone_mount`)
1. Csavarozd fel a `07_led_ring_and_phone_mount`-ot a Z-torony tetejére **2 db `M4×16 mm`** csavarral.
2. Ragassz egy kör alakú **lineáris polarizációs fóliát** a `WS2812B` LED-gyűrű aljára, és pattintsd/ragaszd be a gyűrűt a házba.
3. Vágj egy kis `20×20 mm`-es négyzetet a polarizációs fóliából, és tedd a telefonod kamerája elé **90°-kal elforgatva** a LED-gyűrű fóliájához képest! *(Teszt: nézz át rajta a LED felé, és forgasd addig a kis négyzetet, amíg a LED fénye a legsötétebbnek tűnik — ekkor tökéletes a kereszt-polarizáció, eltűnnek a csillogások!)*

**Gratulálok — a teljes mechanika készen áll!** Következő lépés az elektronika összekötése: nyisd meg a `docs/vault/04-Research-and-Discovery/wiring-diagram.md` útmutatót!
