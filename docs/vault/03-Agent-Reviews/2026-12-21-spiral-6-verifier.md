---
title: "Spiral 6 – Független szoftver- és mérési ellenőrzés"
status: active
last_updated: 2026-12-22
tags: [barytwin, spiral-6, verifier, qa]
---

# Spiral 6 – Stage C

Vissza a [[00-MOC-Project-Hub]] oldalra. A mérce a `docs/specs/spiral-6-evidence-audit.md`.

**Stage C PASS – 2026-12-22.** A hat elfogadási feltétel a hardver nélküli ellenőrzésre teljesült. A gyártás, a motoros mérés és a fizikai pontosság igazolása nyitott maradt.

Az első vizsgálat eredménye **FAIL** volt. Két sikeres válasz jelent meg azonos kapcsolaton, az első mérés közben kiadott második kérésre. A tartományon kívüli tömeg és a tárgyprofilon kívüli tömegközéppont is eredményt adott. A javítások után az ellenpróbákban már mindegyik hibás kérés elutasítást kapott.

## Záró ismétlés 2026-12-22

- `env -u GEMINI_API_KEY backend/.venv/bin/python -m pytest -q -ra backend/tests` → `130 passed, 1 warning in 9.82s`, kihagyás nélkül. A figyelmeztetés a Starlette TestClient és a httpx jövőbeli kompatibilitását érinti.
- `cd frontend && npm ls --depth=0 && npm test && npm run build -- --outDir /private/tmp/bary6-qa-vite3` → `19 passed (19)`. A TypeScript ellenőrzés és a Vite fordítás sikerült, 1588 modul, 2782,43 kB JavaScript. A Vite jelzi a nagy csomagot és a külön célkönyvtárat.
- A lent megadott két Clang-parancs UBSan mellett ismét 282/282 natív és 22/22 szimulált Arduino-ellenőrzést teljesített. Az opcionális AddressSanitizerre nincs értékelhető eredmény. A koordinátor üres kontrollprogramja is 134-es kóddal állt le.
- `/private/tmp/bary6-tools/bin/python cad/verify_exports.py --rebuild` → `43 rebuilt artifacts checked`, két további statikus előnézettel. A folyamatos tengely ütközését mindkét készleten kimutatta.
- A [[2026-12-22-devlog]] és a Hub a jelenlegi eredményeket és a fennmaradó fizikai korlátokat közli. Mind az öt HIGH és az egy MEDIUM észrevételhez tartozik javítás és ellenpróba. A Chrome-mérést a koordinátor végezte. A `scripts/check_browser.py` ellenőrzi a válasz, a kérés és a fájl azonosítóját, és egy szándékosan korábbi azonosítóval is próbálkozik.

## Elfogadási feltételek

| Feltétel | Eredmény | Bizonyíték |
| --- | --- | --- |
| AC-1 | PASS | Előírások, Hub, napi napló, specifikáció és státusz beolvasva. Induláskor 138 verziózott és 14 új, Gitből ki nem zárt fájl. Mindegyiket bájtszinten beolvastam. Mindkét Python-környezet és a frontend függőségellenőrzése sikerült. |
| AC-2 | PASS | Natív C++20 ellenőrzések, szimulált perifériahibák, Python–C++ folyamatközi NDJSON-próba és ESP32-S3 célfordítás. Tesztelt hibák többek között a hibás sebesség, a hiányos vektor, az álló időbélyeg, a beragadt végállás és a helyzettel összeegyeztethetetlen gyorsulás. |
| AC-3 | PASS | A hiányzó megfordítás, a módeltérés, a régi eredmény azonosítója és a sikertelen újrakalibrálás kezelése átment. Egyazon WebSocketen a foglalt állapotban adott újabb kérés immár elutasítást kapott. |
| AC-4 | PASS | Vitest, három valódi Rapier WASM-próba, statikus React-megjelenítés, TypeScript és Vite. Böngészős QA külön a koordinátornál. |
| AC-5 | PASS | A kilenc párosításon a teszt visszaolvassa az URDF XML-t, a GLB és STL geometriát. Az MJCF minden esetben 100 lépést fut külön talajsíkkal, ütközéskövetelménnyel és véges állapotvektorokkal. |
| AC-6 | PASS | A CAD visszaolvasását és újragenerálását, a dokumentációt, a Stage D megállapításait, a Vault hivatkozásait és a titokmintákat ellenőriztem. A feltárt gyártási korlátokat a szerelési útmutató is rögzíti. |

## Az első ellenőrzés parancsai és eredményei

- `env -u GEMINI_API_KEY backend/.venv/bin/python -m pytest -q -ra backend/tests` → `109 passed, 1 warning in 8.39s`. A Starlette TestClient jelzi a httpx használatának későbbi kivezetését. Nem volt kihagyott teszt.
- `cd frontend && npm ls --depth=0 && npm test && npm run build -- --outDir /private/tmp/bary6-qa-vite` → `13 passed (13)`, `1588 modules transformed`. A Vite a 2782 kB méretű JavaScript-csomagra figyelmeztetett.
- `clang++ -std=c++20 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all -DTWINFORGE_HOST_TEST -Ifirmware/include firmware/src/*.cpp firmware/test/test_firmware_host.cpp -o /tmp/bary6-qa-core && /tmp/bary6-qa-core` → `277/277 passed`.
- `clang++ -std=c++17 -Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all -DTWINFORGE_HOST_TEST -DARDUINO -Ifirmware/test/arduino -Ifirmware/include firmware/src/*.cpp firmware/test/arduino/test_peripherals.cpp -o /tmp/bary6-qa-peripherals && /tmp/bary6-qa-peripherals` → `18 simulated Arduino I/O checks passed`.
- `pio run -d firmware -j 4` külön, üres fordítási könyvtárral → `[SUCCESS] Took 11.93 seconds`, 21 136 bájt RAM és 327 477 bájt flash. Nem történt feltöltés vagy fizikai futtatás.
- `python cad/verify_exports.py` a CAD-környezetben → 12 alkatrész STEP-, STL- és 3MF-ellenőrzése, két R12 kontúr és az SVG furatkiosztások. 13 szilárdtest, 78 statikus pár, a kocsi és négy mozgó alkatrész vizsgálata 21 szögön, három magasságban. A névleges első érintkezés 133,50 mm-nél lenne, a szoftver határa 120 mm. Az újragenerált és a tárolt `cad_manifest.json` fájlok `cmp` eredménye 0.
- `python -m pip check` mindkét környezetben → `No broken requirements found.` A `bash -n scripts/dev.sh`, a `git diff --check` és a `git diff --cached --check` kilépési kódja 0.

## Független ellenpróbák

1. A `LoopbackEsp32Transport` üres állapotában a Fázis 0 HTTP 200 lett. Terhelés után azonos WebSocketen az első `start_scan` első telemetriakereténél újabb `start_scan` érkezett. Az eredmény két `HOME` és két `scan_complete` volt. Foglalt állapotban a második kérés nem juthat el a parancsküldésig.
2. Ugyanezzel a protokollal a 2 és az 1800 grammos eset is HTTP 200 választ kapott, a 245 grammos kontrollhoz hasonlóan. A 60 mm-es kocka 43 mm-es X súlyponttal is HTTP 200-at kapott, miközben az URDF export már 422-t. A 65 mm-es Z súlypontra a mérés 503-at adott, de előtte mind a 73 forgatási parancs lefutott. Indokolt az első lapos mérésnél a tömeg, majd a billentés végén a súlypont és a geometria összhangjának vizsgálata.
3. Három profil × három felület × három véletlenmag (`0`, `42`, `2147483647`) összesen 27 szintetikus mérés. A legnagyobb abszolút tömeghiba 0,053 g, a CoM-hiba 0,07291 mm, a megfordítási eltérés 0,2064 mm, a dipólus helyhibája 0,41746 mm, a görbe RMSE-je 0,9051 mm. A korábbi 0,9 mm alatti görbehiba más véletlenmagra már nem feltétlenül érvényes.

## Javítások utáni ismétlés

- A teljes backend tesztcsomag ugyanazzal a paranccsal `114 passed, 1 warning in 8.36s` eredményt adott, változatlan Starlette-figyelmeztetéssel.
- Ugyanabban a WebSocket-próbában az első telemetriakeretet egy `error` és egy `scan_complete` követte. A parancsnaplóban csak egy `HOME` szerepelt.
- A 2 és az 1800 grammos eset, valamint a 43 mm-es X és a 65 mm-es Z súlypont HTTP 503-mal, nulla `MOVE_ROTATE` paranccsal zárult. Mindkét súlyponthiba után 404 lett az URDF export. A 245 grammos kontroll sikeres maradt, HTTP 200 és 73 forgatási parancs mellett.
- A Python `flip_callback` külön ellenpróbájában a 300 g-os, (17, 8, 24) mm súlypontú tárgy megfordításának elutasításakor a második mérés üres maradt. Ha a visszahívás jóváhagyta, de a tárgy helyzete változatlan volt, az eltérés 19,9999 mm lett és a validáció megbukott. Helyes megfordításkor 0,0002 mm és sikeres validáció adódott. Ugyanilyen jó geometriai egyezés mellett 330 g-ra cserélt tömeggel megbukott az ellenőrzés.
- További ellenpróbában a `com_tilt_scan` első telemetriakeretének küldésével azonos eseményciklusban bontottam a WebSocketet. Az eredeti `asyncio.wait_for` mellett kétszer is végigfutott a forgatássorozat és megjelent az eredmény. Két milliszekundumos késleltetéssel már leállt. Az `asyncio.timeout` javítás után a közvetlen aszinkron próbában négyből négyszer, az explicit `ws.close()` próbában ötből ötször érkezett `STOP`. A kalibráció törlődött és a legutóbbi eredmény lekérése 404-et adott. A bővített tesztcsomag `121 passed, 1 warning in 7.93s`.
- A TestClient kontextusának azonnali bezárása külön eset. Tízből kétszer a `STOP` sem jutott el a szimulátorig, bár a következő mozgás mind a tíz próbában elmaradt, az eredmény és a kalibráció törlődött. Az azonnali `run_in_executor` és az `asyncio.shield` bevezetése után 50 alkalommal léptem ki a WebSocket kontextusából explicit `close()` nélkül, 30-szor a `com_tilt_scan`, 10-szer a `homing` és 10-szer a `magnetic_xray` első kereténél. Mind az 50 alkalommal az utolsó parancs `STOP`, a fényerő nulla, az alaphelyzet és a kalibráció érvénytelen, a műveleti zár szabad, a legutóbbi eredmény lekérése 404 volt. A közvetlen aszinkron próba ismét négyből négyszer sikerült. A teljes backend tesztcsomag `123 passed, 1 warning in 8.75s` eredményt adott.

## Közvetlen Python–C++ teljes mérési próba

A `test_firmware_wire.py` C++ folyamatát ideiglenes könyvtárban fordítottam. A beépített álló gyorsulásvektorral a kalibráció az első 8°-os billentésnél szabályosan leállt. A következő próbában a C++ szimulátor bemenetén a motorlépésekre kerekített α szögből képeztem a gyorsulást és a három nyers HX711-értéket. A középre tett 300 g-os tárgy és a mérőcellák síkja feletti 42 mm-es súlypont esetén az első cella terhelése `100 cos(α) + 112 sin(α)`, a másik kettőé egyenként `100 cos(α) − 56 sin(α)` gramm volt, 420 számlálás/gramm skálával.

Az API a tényleges C++ parancsfeldolgozón át 5 szög és 72 mágneses pont kalibrációját végezte el. A mérés 300,001 g-ot és az asztalsík felett 30,00 mm-t adott. Megfordítás és mágneses jel nélkül a validáció hamis, a dipólus üres maradt. A következő, terhelés nélküli mérés 503-at, a legutóbbi eredmény lekérése 404-et adott. Ez szoftveres egyezés, minden érzékelőadat szintetikus volt.

A rögzített és a helyzetfüggő gyorsulásvektor esete is bekerült a `backend/tests/test_firmware_wire.py` tesztbe. A teljes backend csomag újabb futása `125 passed, 1 warning in 8.54s`, kihagyás nélkül.

## Indítóprogram

A `scripts/dev.sh` ideiglenes másolatán a két alfolyamatot és a HTTP-válaszokat helyettesítettem. Idegen szolgáltatások HTTP 200 válaszaira a korábbi szkript kész állapotot jelzett. A javítás után a két idegen válasz és a helyes API-válasz melletti idegen weboldal esetén sem jelzett kész állapotot. Ha mindkét válasz megfelelt, az indítást jelezte, majd a 100 ms után hibával kilépő folyamatokra szabályosan 1-gyel leállt. Az előzetes portellenőrzésben az azonos, a 65 536-os és a nem számszerű port esetén egyaránt elmaradt az indítás. Ezekben a próbákban csak a bemenetek elutasítását és a válaszok felismerését ellenőriztem.

## További vizsgálatok a kritikai észrevételek után

A [[2026-12-21-spiral-6-critic]] észrevételeinek javítása után megismételtem a fenti C++ parancsokat. A natív teszt `282/282 passed`, az Arduino-szimuláció `22 simulated Arduino I/O checks passed`. Új üres PlatformIO könyvtárban az ESP32-S3 fordítás `[SUCCESS] Took 12.61 seconds` eredményt adott, 21 136 bájt RAM és 327 513 bájt flash mellett. A frontend ismét 13 tesztet teljesített. A TypeScript és a Vite sikeresen lefutott a korábbi csomagméret-figyelmeztetéssel.

A megismételt `cad/verify_exports.py` ellenőrzésben a névleges motor és a folyamatos billentőtengely átfedése 2126,2 mm³. Ez a tengely **nem használható** a vizsgált összeállításban. Két 42 mm-es tengelycsonk burkolóteste szabad volt, de a rögzítés, a csapágyak és a szíjtárcsa nincs igazolva.

Önállóan a 0–40°-os billentést kétfokos lépésekben, a négy mozgó elemet és a középső motor burkolótestét nyolc álló elemhez vizsgáltam. A 840 párból 42 igényelt geometriai metszetszámítást. Egyiknél sem volt térfogati ütközés. A szintezett forgótányért és betétjét 12 szögben, a kocsit kilenc Z-magasságban vizsgáltam, köztük a hat valódi parancsmagassággal (41,9–101,9 mm). Ezeknél sem volt átfedés. A köztes pozíciók, kötőelemek, kábelek és hasznos terhek külön vizsgálatot igényelnek.

A tárolt 45 export és a koordinátor tiszta generálásából származó 42 fájl összevetésekor mind a 13 STEP szilárdtestjeinek befoglaló méretei, felülete, térfogata, él- és lapszáma egyezett. A 12 STL és 12 3MF hálónál a befoglaló méretek, felületek, térfogatok, csúcs- és lapszámok, a két DXF-nél az entitások egyeztek. A két lézeres SVG és a JSON bájtszinten azonos. Az első generálásból hiányzott az összeállítás három külön tárolt állománya (`twinforge_assembly.stl`, `twinforge_assembly.svg`, `twinforge_assembly_views.png`), így a teljes fájlkészletet igénylő ellenőrző ezen a könyvtáron hibát jelzett.

Az új generátorral a `/private/tmp/bary6-tools/bin/python cad/verify_exports.py --rebuild` parancs sikeresen ellenőrizte a tárolt 45 és az újonnan előállított 43 fájlt. Két statikus előnézet (SVG és PNG) csak a tárolt készletben szerepel. A megismételt, független összevetésben a már korábban ellenőrzött 42 fájl azonos eredményt adott. A 43. fájl, az összeállítás STL-je más hálófelbontású. Mindkét modell 13 összefüggő testből áll. A teljes befoglaló méret azonos, a csúcsok száma 16 470 és 14 774, a térfogat eltérése 0,0224%, az egyes testek befoglaló méreteinél az észlelt legnagyobb határkoordináta-eltérés 0,1007 mm volt. A szoftver térfogati tűrése 0,3%. Az R12 DXF állományokban nincs `$INSUNITS`, a milliméteres beállítást a szerelési útmutató is kéri.

## Adatvédelem és korlátok

A titokminta-vizsgálat a teljes felsorolt fájlkészleten, valamint a Git munkafán és indexen privátkulcs-fejléceket, Google-, GitHub-, AWS-, Slack- és sk-formátumú kulcsokat, illetve hosszú értékkel kitöltött kulcsmezőket keresett. Nem volt találat. Kilenc tiltott elérési út és a megengedett `.env.example` szabálypróbája megfelelt. A mintaillesztés nem bizonyít teljes titokmentességet.

A záró leltárban 156 Gitből ki nem zárt fájl szerepelt. A titokmintákra a teljes munkafán, az indexben, a `git diff`, a `git diff --cached` és a `git status --short` kimenetében nulla találat volt. Az ellenőrzést a változtatások előkészítése után is elvégeztem. A `git diff --check` és a `git diff --cached --check` nulla kóddal zárult.

A kódblokkok és a soron belüli példák kizárása után 28 Vault-jegyzetben 28 érvényes YAML-fejléc és 107 érvényes belső hivatkozás szerepelt. A Hub minden jegyzetre hivatkozik. A 41 Markdown-fájl kilenc relatív fájlhivatkozása is érvényes.

Fizikai mérés, gyártási tűrések, valós érzékelőpontosság, teljes tartozékkészlet és terhelt ütközésvizsgálat nem történt. A névleges HX711 erősítést külön kell kalibrálni. Az USB-s STOP végrehajtása csak a folyamatban lévő parancs befejezése után kezdődhet.
