# BaryTwin — Részletes, Laikusbarát 3D Nyomtatási, Lézervágási & Összeszerelési Útmutató

## Mechanikai illesztés & gyártás előtti összefoglaló

A `python cad/verify_exports.py --rebuild` a tárolt és újraépített STEP-modellekből méri a tengelyeket, furatokat és vállakat. Az STL- és 3MF-hálókban a STEP teljes kör alakú peremeit is megkeresi, így az eltolódott motorfuratokat változatlan térfogat mellett is jelzi. A `python -m unittest -v cad.test_drive_fit` a névleges elrendezést és a szándékosan hibás szereléseket ellenőrzi. Mindkét parancs a projekt gyökeréből, a `cad/requirements.txt` szerinti környezetben fut.

- A két Ø8 mm-es tengelycsonk hossza 45 és 54 mm. A folytonos 250 mm-es tengely a középső motorba ütközne. A névleges szíjsík Y = +120,5 mm. A STEP-tengelyek összevetésénél alkalmazott 0,01 mm számítási küszöb. A nyomtatás és a megvásárolt alkatrészek tűréseit külön kell mérni.
- A statikus vizsgálat egyszerűsített motorburkolatokkal, a billentőmotor tengelyével, a két csonkkal, a csapágyakkal, a tengelygyűrűvel és a szíjtárcsákkal számol. A csavarok, alátétek, szíj, kábelezés és hasznos teher kimaradnak. A rögzítés teherbírását, a szíjfeszítést, a tényleges illeszkedést és a terhelt mozgást próbapadon kell ellenőrizni.
- **Z-sín & billentési tartomány:** A felső záróelem alja `247,0 mm`, a kocsi névleges felső síkja alaphelyzetben `114,0 mm` (`133,0 mm` érintkezésig → **`120 mm`** szoftveres felső határ). A kocsi és négy billenő elem `0–40°` között `2°`-os lépésekben, `100 / 106,9 / 120 mm` parkolásnál `0` ütközéssel ellenőrzött. A szerelési STL-ben csak a `01a` alaplap van `0,5 mm`-rel lejjebb tolva a vízzáró háló miatt, a felső szerkezet (`01b`–`07`) a valódi fizikai `Z` koordinátán ül.
- **Szeletelő & lézer:** A nyomtatási idő, az anyagigény és a támaszok előzetes becslések — a CraftWare szeletelőben ellenőrizd! Tíz különböző nyomtatott forma összesen **11 darabot** jelent a két torony miatt. Az R12 DXF megnyitásakor állítsd milliméterre az egységet, majd ellenőrizd a `330 × 300 mm`-es külső méretet és a `Ø150 mm`-es korongot.

## 0. Fájlok a pendrive-ra (Mobilis FabLab)

Másold fel egy **üres vagy tiszta pendrive-ra** a repó `cad/exports/` mappájából az alábbi fájlokat:

### Lézervágáshoz (Rainbow RBL4060 — 80W CO2 — összesen ~5 perc!):
- `01a_base_deck_laser_r12.dxf` *(vagy `.svg` — **330 × 300 mm** alaplap, **5 mm-es rétegelt lemezből**!)*
- `05_slip_insert_laser_r12.dxf` *(vagy `.svg` — **Ø150 mm** csúszólap, **3 mm-es akrilból**, 3 db!)*

### 3D Nyomtatáshoz (Craftbot FLOW IDEX / XL — szeletelőben ellenőrizendő időbecslés):
- `01b_trunnion_post.3mf` *(**2 db-ot nyomtass belőle!** — billentő csapágytorony, ~1.8 óra/db)*
- `01c_tilt_motor_bracket.3mf` *(billentő NEMA17 motortartó GT2-200mm szíjhoz, ~2.2 óra)*
- `01d_electronics_tray.3mf` *(ESP32-S3 + TMC2209 doboz, ~1.8 óra)*
- `02_tilt_cradle.3mf` *(billentő bölcső 3×2 YZC-131 furattal, ~5.5 óra)*
- `03_loadcell_spider.3mf` *(10 mm-es 3-ágú mérőcella-tartó csillag, ~2.2 óra)*
- `04_turntable_platter.3mf` *(forgóasztal korong, ~4.5 óra)*
- `06a_z_base_block.3mf` *(Z-sín 52 mm-es NEMA17 U-híd talapzat + 2× Ø8 mm rúdtartó, ~2.8 óra)*
- `06c_z_top_cap.3mf` *(Z-sín felső csapágy- és rúdtartó sapka, ~1.8 óra)*
- `06b_mag_carriage.3mf` *(magnetométer kocsi, lapos 0%-os túlnyúlású karral, ~1.8 óra)*
- `07_led_ring_and_phone_mount.3mf` *(LED-gyűrű + telefontartó kar, ~3.8 óra)*

*(Tipp: ha a CraftWare valamiért nem szereti a `.3mf`-et, ugyanezek a fájlok `.stl` formátumban is ott vannak ugyanabban a mappában — az `.stl` méretét és a milliméteres importot is ellenőrizd.)*

---

## 1. RÉSZ — 3D Nyomtatás a Mobilis FabLabban (5 tervezett kör)

Így tudod a legokosabban beadni a Mobilis FabLab „max. 8 órás” szabálya szerint (az időket ellenőrizd a gép saját szeletelőjében):

| Kör / Tálca | Fájlok a tálcán | Össz. idő | Hogyan feküdjenek az asztalon? | Kell Support? |
| :---: | :--- | :---: | :--- | :--- |
| **1. kör** | `01b_trunnion_post.3mf` (**2×**) + `01c_tilt_motor_bracket.3mf` + `01d_electronics_tray.3mf` | **~7.6 óra** | Mindegyik **lapjával lefelé** (a nagy talpukon) | **Nem kell** |
| **2. kör** | `02_tilt_cradle.3mf` | **~5.5 óra** | **Lapjával lefelé** (a két fül felfelé nézzen) | **Nem kell** |
| **3. kör** | `03_loadcell_spider.3mf` + `06a_z_base_block.3mf` + `06c_z_top_cap.3mf` | **~6.8 óra** | `03` és `06c` **lapjával lefelé**; **`06a_z_base_block` FEJJEL LEFELÉ (180° X-forgatás)**, hogy a 6 mm-es motorhíd feküdjön az asztalon! | **Nem kell!** |
| **4. kör** | `04_turntable_platter.3mf` + `06b_mag_carriage.3mf` | **~6.3 óra** | `04_turntable_platter`: süllyesztett tálca **felfelé**; `06b_mag_carriage`: **lapos aljával lefelé** (a 3 nagy lyuk függőlegesen, a kar végig az asztalon fekszik!) | **Nem kell!** (`0.0%` túlnyúlás!) |
| **5. kör** | `07_led_ring_and_phone_mount.3mf` | **~3.8 óra** | **Lapjával lefelé (felfelé álló U-bölcsővel — NE fordítsd fejjel lefelé!)** | **Nem kell!** (`0.0%` túlnyúlás!) |

### Mit jelentenek a CraftWare beállítások? (Pontosan ezeket írd be!)
Amikor megnyitod a **CraftWare** programot a FabLab gépén, válaszd ki a nyomtatót (**Craftbot FLOW IDEX** vagy **FLOW XL**), az anyagot (**PETG** ajánlott, mert bírja a motorok melegét; ha nincs PETG, jó a **PLA** is, csak a motorok `Vref` áramát tartsd alacsonyan!), és ellenőrizd ezeket a számokat:

- **Nozzle (Fúvóka):** `0.4 mm` *(ez van a gépekben)*
- **Layer Height (Rétegmagasság):** `0.20 mm` *(jó egyensúly a gyorsaság és a pontosság között; a `06b_mag_carriage`-nál lehet `0.15 mm`)*
- **Perimeters / Walls / Shell (Falszám):** `3` — kivéve a **`03_loadcell_spider`** és **`02_tilt_cradle`** esetén, ott legyen **`4`**, hogy sziklaszilárd legyen és ne hajoljon meg a súly alatt!
- **Top / Bottom Layers (Alsó/felső fedőréteg):** `5`
- **Infill (Kitöltés):** `25%` (minta: **Gyroid** vagy **Grid**) — a **`03_loadcell_spider`** és **`02_tilt_cradle`** esetén **`35%`**!
- **Brim (Karima az alja köré):** Kapcsold be (`5 mm`) a **`02_tilt_cradle`** és **`04_turntable_platter`** esetén, hogy a sarkok/szélek biztosan ne váljanak fel nyomtatás közben!

### Nyomtatás előtti 3 másodperces ellenőrzés (Soha ne hagyd ki!):
- [ ] Kattints a **Slice (Szeletelés)** gombra, és nézd meg a **Preview (Előnézet)** képet!
- [ ] A `06a_z_base_block` biztosan **fejjel lefelé** (a 6 mm-es motorhíddal lefelé), a `07_led_ring_and_phone_mount` pedig **lapjával lefelé** (sima aljával az asztalon, `0.0%` túlnyúlással) fekszik?
- [ ] Minden tálca becsült nyomtatási ideje szigorúan **8 óra alatt** van?
- [ ] Az első rétegnél (az első 5 percben) maradj a gép mellett: ha szépen, egyenletesen tapad az asztalra, akkor otthagyhatod!

---

## 2. RÉSZ — Lézervágás a Mobilis FabLabban (Rainbow RBL4060 — 80W CO2, ~5 perc!)

Két dolgot vágunk ki lézerrel, mindkettőnél **1. KÉK réteg (`CUT_INNER`) először**, **2. PIROS réteg (`CUT_OUTER`) másodszor**:

### A) Az alaplap kivágása (`01a_base_deck_laser_r12.dxf` — 2 perc!)
1. Kérj a FabLabban **5 mm vastag rétegelt lemezt** (min. `350 × 320 mm` — ez kifejezetten ajánlott anyag a Rainbow RBL4060-on!).
2. Nyisd meg a `01a_base_deck_laser_r12.dxf` (vagy `.svg`) fájlt, és ellenőrizd a külső téglalap méretét: pontosan **`330.0 × 300.0 mm`** legyen!
3. Vágási sorrend: **1. KÉK (összes csavarlyuk)** → **2. PIROS (külső téglalap)**.

### B) A 3 cserélhető csúszólap kivágása (`05_slip_insert_laser_r12.dxf` — 3 perc!)
1. Kérj **3 mm vastag akril (plexi) lapot** (min. `170 × 170 mm`, 3 koronghoz `500 × 170 mm`).
2. Nyisd meg a `05_slip_insert_laser_r12.dxf` (vagy `.svg`) fájlt, és ellenőrizd: a nagy kör pontosan **`150.0 × 150.0 mm`** legyen!
3. Vágási sorrend: **1. KÉK (`CUT_INNER` — középső jelölőlyuk)** → **2. PIROS (`CUT_OUTER` — `Ø150 mm` egybefüggő külső kör az integrált ujj-bevágással, dupla-vágás nélkül!)**. Vágj ki **3 db**-ot, majd húzd le a védőfóliát!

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

### 1. Lépés: Alaplap (`01a_base_deck_laser`) + Csapágytornyok (`01b`) + Motortartó (`01c`) + Elektronika-tálca (`01d`)
1. Csavarozd fel a **2 db `01b_trunnion_post`** csapágytornyot, a **`01c_tilt_motor_bracket`** billentő motortartót (`+X/+Y` sarok) és a **`01d_electronics_tray`** tálcát (`-X/-Y` sarok, 90°-kal elforgatva!) az `5 mm`-es lézervágott alaplapra `M4×16 mm` csavarokkal + anyákkal.
2. Mindkét `01b` torony Ø22,25 × 7,50 mm-es csapágyfészke a +Y oldal felé nyílik. A −Y torony nyílása így a bölcső felé néz. A 7 mm széles `608ZZ` külső gyűrűje a vállra feküdjön. A homloklap a nyílásnál névlegesen 0,5 mm-rel beljebb kerül. A 0,25 mm átmérőkülönbség mellett ellenőrizd az oldalirányú játékot és a kicsúszás elleni rögzítést is.
3. A billentő NEMA17 motor teste kifelé (+Y), a tengelye befelé (−Y) nézzen. A 10 mm vastag `01c` tartón a négy M3×14 mm-es csavar alátét nélkül névlegesen 4 mm-rel nyúlik túl. A kiválasztott motor adatlapja alapján ellenőrizd a megengedett becsavarási mélységet.
4. Csavarozd fel a **Billentés Home végálláskapcsolót** (`2× M3`, `9.5 mm` osztás) a **`-Y` oldali `01b_trunnion_post` csapágytorony belső oldalán lévő két integrált `M3` furatra** (`Z = 61.5 mm` — közvetlenül a billentő bölcső `-X` pereme alatt, így pontosan `0°`-nál kattan be!), majd alul a 4 sarokba tekerj `M4` gumilábakat.
- [ ] **Ellenőrzés:** A két `608ZZ` csapágy stabilan ül, nem esik ki, és a belső gyűrűje szabadon forog.

### 2. Lépés: Billentő Bölcső (`02_tilt_cradle`), GT2 3:1 Hajtás & IMU beszerelése
1. Helyezd a **LSM6DSO** (vagy **MPU6050**) gyorsulásmérő modult laposan a bölcső `-X/-Y` sarkában lévő `26×26 mm`-es zsebbe. **KRITIKUS IRÁNYÍTÁS (előjel!):** a NYÁK-ra szitázott **`+X` nyíl a `-X` oldal (a Z-torony, azaz a „felfelé emelkedő” oldal) felé**, a **`+Z` tengely pedig FELFELÉ** nézzen! Így `+30°`-os billentésnél valóban `+30.0°`-ot mér (nem `-30°`-ot!). Rögzítsd `M3` csavarral vagy kétoldalas szivacsos ragasztóval, hogy ne billegjen.
2. Az Ø8 × 250 mm-es acélrúdból készíts két csonkot. A pozíciók az összeállítás Y koordinátái mm-ben.
   - Tegyél `2-2 db` szabványos `M8` alátétet (`~3.2 mm`) a `02` bölcsőfül és a `01b` torony belső oldala közé, dugd be mindkét tengelycsonkot a `608ZZ` csapágyon át a `02` bölcsőfülbe, reszelj egy kis lapolást a csonkokra a csavar alá, és rögzítsd felülről **2 db `M3×12 mm` rögzítőcsavarral**!
   - A 45 mm-es csonk Y = −123…−78 mm között fusson. A toronyból 12 mm nyúlik ki. A Ø16 × 8 mm-es, Ø8 mm furatú tengelygyűrű és a torony között 1,5 mm a hézag, a csonk vége 2,5 mm-rel túlnyúlik a gyűrűn.
   - Az 54 mm-es csonk Y = +79…+133 mm között fusson. A külső vége 22 mm-rel nyúlik túl a torony külső síkján. Az Ø8 mm furatú 60T tárcsát 5 mm hézaggal állítsd be (Y = +116…+133 mm). A tárcsa +Y felé néző 8 mm-es agyának külső síkja a csonk végével egy síkba kerüljön. A forgó részek ne súrolják a tornyot.
   - Az Ø5 mm furatú 20T tárcsa névleges helye Y = +116…+132 mm, az agy a motor felé néz. A modell 22 mm hosszú motortengellyel számol. Mindkét tárcsánál a szíjpálya szélessége 9 mm, középvonala Y = +120,5 mm. A tényleges tengelyhossz, rögzítőcsavar-helyzet és tárcsaméret alapján ellenőrizd az agyak felfekvését és a szíj síkját. A GT2-200 mm zárt szíjhoz a névleges tengelytáv 58,52 mm.
- [ ] **Ellenőrzés:** A bölcső simán, akadás nélkül tud billenni $0^\circ$ és $40^\circ$ között (`+15 mm` légrés marad az alaplap fölött teljes `40°`-nál is!), és $0^\circ$-nál pontosan megnyomja a billentés végálláskapcsolót!

### 3. Lépés: 3× Álló, Tangenciális YZC-131 Mérőcella (`02` → `03`) & Szabadon Forgó Asztal (`04`)
> ⚠️ **KRITIKUS SZABÁLY A MÉRŐCELLÁKNÁL & A FORGATÁSNÁL!**
> Nézd meg a 3 db alumínium `75×12.7×12.7 mm` YZC-131 mérőcella oldalát: mindegyiken van egy **kis gravírozott nyíl** és az `1 kg` felirat.
> - A **nyílnak LEFELÉ** (a föld felé) kell mutatnia!
> - Mindegyik mérőcellán **2×2 db M4 furat** van (`15 mm` osztással, a két vég középpontja `55 mm`-re egymástól). A 3 cella **tangenciálisan** áll a `02_tilt_cradle` és a `03_loadcell_spider` között: a rögzített végük (`2× M4`, `12 mm` távtartóval) a `02_tilt_cradle`-re, a lebegő mérővégük (`2× M4`) pedig a `03_loadcell_spider` 3 padjára (`0°, 120°, 240°`, pontosan `R = 75.0 mm`) csavarozódik!
> - A **`04_turntable_platter`** forgóasztal **KIZÁRÓLAG középen** csatlakozik a forgató NEMA17 motor `5 mm`-es karimás kuplungjához (`4× M3`, `16 mm` furatkör) — **SEHOL nem ér hozzá a csillaghoz**, így **360°-ban szabadon forog (1:1 direkt hajtás)**, miközben a 3 mérőcella végig állva marad!

1. Csavarozd fel a **3 db `1 kg` YZC-131 mérőcellát** a `02_tilt_cradle` 3 db `2× M4` rögzítési pontjára (`6× M4` csavarral + `12 mm` távtartókkal), majd a mérővégeikre csavarozd rá a **`03_loadcell_spider`** csillagot (`6× M4` csavarral + **`6× M4` vékony alátéttel**, hogy a mérőcella közepén lévő hajlékony szilikon nyúlásmérő zóna biztosan szabadon hajolhasson!).
2. Csavarozd be a **Forgató NEMA17 motort** a `10 mm`-es `03_loadcell_spider` aljára **4 db `M3×14 mm`** csavarral (tengellyel **felfelé**! A bölcső `Ø64 mm`-es középső kivágása bőven elengedi a motor alját).
3. Rögzítsd az `5 mm`-es alumínium karimás tengelykuplungot a `04_turntable_platter` **aljára** (a `Ø10 mm`-es csonkkal **lefelé** nézve!) **4 db `M3×10 mm`** imbuszcsavarral felülről a **`Ø6.2 × 3.5 mm`-es süllyesztett fészkekbe** *(így a csavarfejek `0.5 mm`-rel a csúszólap síkja ALATT ülnek — az akril korong 100%-ban simán fekszik!)*, majd húzd rá a forgató NEMA17 tengelyére — a `03` és `04` közötti **`13 mm`-es nyitott légrésben** imbuszkulccsal kényelmesen meghúzható a hernyócsavar, és a `22–24 mm`-es tengely 100%-ban felfekszik!
4. Ragaszd be a **6 db `Ø6×2 mm` neodímium mágnest** a forgóasztal 6 kis kerek zsebébe (mindegyik ugyanazzal a pólussal felfelé, pillanatragasztóval).
- [ ] **Ellenőrzés:** A forgóasztal kézzel megforgatva **360°-ban akadálytalanul forog**, és ha lenyomod a szélét, a teljes terhelést a 3 mérőcella veszi fel anélkül, hogy bármi leérne a bölcsőhöz!

### 4. Lépés: Z-sín Mágneses Röntgen Torony (`06a_z_base_block` + `06c_z_top_cap` + `06b_mag_carriage`)
1. Nyomj be **2 db `LM8UU` lineáris csapágyat** a `06b_mag_carriage` két szélső kerek lyukába (`60 mm` tengelytáv), és csavarozd rá középre a **T8 réz anyát** a **4 db `M3×12 mm`** csavarral (`Ø16 mm` furatkör).
2. **FONTOS (MÁGNESES HIGIÉNIA & TENGELYIRÁNY!):** Helyezd az **MMC5983MA magnetométer** panelt a `06b_mag_carriage` kinyúló karjának végén lévő zsebbe (pontosan `R_s = 95.0 mm` sugáron!) úgy, hogy a NYÁK **`+X` nyila a forgóasztal közepe (`+X`) felé**, **`+Y` a billentőmotor (`+Y`) felé**, **`+Z` pedig FELFELÉ** mutasson — és rögzítsd **KIZÁRÓLAG MŰANYAG (NYLON) CSAVARRAL** vagy egy pötty meleg ragasztóval! *(Acélcsavar meghamisítaná a mágneses mérést!)*
3. Csúsztasd be a Z-tengely NEMA17 motorját a `06a_z_base_block` nyitott `46×46 mm`-es alsó motoröblébe (tengellyel **felfelé**, a 60 mm-re lévő acélrudak között `4.85 mm/oldal` légréssel!), és csavarozd fel felülről a 6 mm-es hídra **4 db `M3×10 mm`** csavarral. Tedd rá az **`5×8 mm` kuplungot**, fűzd be a **`250 mm` T8 (`8 mm lead`) menetes orsót** és a **2 db `Ø8 mm × 250 mm` sima acélrudat** *(a rúd és az orsó beépítési hosszát külön ellenőrizni kell)* a `06b_mag_carriage`-on keresztül a `06c_z_top_cap` `608ZZ` csapágyába.
4. Csavarozd fel a **Z-Home végálláskapcsolót** a **`06a_z_base_block` tetején (helyi `+Y`, beépítve `−Y` szárny) lévő két integrált `M3` furatra** (`9.5 mm` osztás) **2 db `M3×25 mm` távtartón** keresztül! Így a `06b_mag_carriage` pontosan **`Z_alj = 88.0 mm`** magasságban (`+4 mm`-rel az `5×8 mm`-es kuplung felett!) megnyomja a kapcsolót — a backend valódi USB soros módban **automatikusan** alkalmazza a hozzá tartozó **`36.9 mm`**-es `BARYTWIN_Z_HOME_OFFSET_MM` és **`41.25 mm`**-es `BARYTWIN_LOAD_CELL_Z_OFFSET_M` névleges CAD-eltolást, és minden billentés előtt automatikusan felparkolja a kocsit!
5. Csavarozd fel a `06a_z_base_block`-ot a `01a` alaplap **`-X` oldalára** (a billentési lejtővel ellentétes oldalra — a fenti mintavételes vizsgálat szerint) **4 db `M4×16 mm`** csavarral a felső `Ø9 mm`-es kulcsnyílásokon keresztül.
- [ ] **Ellenőrzés:** Kézzel megforgatva a T8 orsót, a magnetométer-kocsi simán, akadás nélkül jár fel-le, a kar vége `1.5 mm` légrést tart a forgóasztal szélétől, a szenzor pontosan `R_s = 95.0 mm`-re áll (`X = -95.0 mm`, `180°` azimut), és a T8 orsó teteje akadálytalanul elfér a `07` híd mellett!

### 5. Lépés: LED-gyűrű & Telefontartó (`07_led_ring_and_phone_mount`)
1. Csavarozd fel a `07_led_ring_and_phone_mount`-ot a `06c_z_top_cap` tetejére **2 db `M4×16 mm`** csavarral.
2. Ragaszd körbe az **`50 cm` WS2812B 5V LED szalagot** (~30 LED) a `Ø164 mm`-es gyűrű belső peremére, majd ragassz a gyűrű alsó sima peremére kör alakú **lineáris polarizációs fóliát**.
3. Vágj egy kis `20×20 mm`-es négyzetet a polarizációs fóliából, és tedd a telefonod kamerája elé **90°-kal elforgatva** a LED-gyűrű fóliájához képest! A `07` kar végén lévő nyitott **`46 × 12 mm`-es U-bölcsőbe** bármely `70–85 mm` széles okostelefon tokkal együtt becsúsztatható *(vagy az alatta lévő `Ø6.6 mm`-es `1/4"-20` fotós furatba csavart kis gömbfejjel ~35°-kal lefelé döntve közvetlenül a LED-gyűrű alatt rálát a forgóasztalon lévő tárgyra!)*. *(Teszt: nézz át a kis fólián a LED felé, és forgasd addig, amíg a LED fénye a legsötétebb — ekkor eltűnnek a csillogások!)*

**Átvétel előtt** ellenőrizni kell a fenti nyitott mechanikai kérdéseket, a végállásokat és a terhelt mozgástartományt. A 32°-os súlypontméréshez elmozdulás ellen rögzített tárgyat feltételezünk. A befogó az üres tárázáskor is legyen jelen, változatlan helyzetben. A villamos terv a `docs/vault/04-Research-and-Discovery/wiring-diagram.md` fájlban található.
