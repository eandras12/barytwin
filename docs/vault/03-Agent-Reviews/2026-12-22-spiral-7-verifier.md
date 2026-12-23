---
title: "Spiral 7 – Leállítás és szerelési geometria független ellenőrzése"
status: active
last_updated: 2026-12-23
tags: [barytwin, spiral-7, verification]
---

# Spiral 7 – Stage C

[[00-MOC-Project-Hub]] · [[2026-12-22-devlog]]

**Stage C PASS – 2026. december 23.** Az `f56959d` utáni munkafán a `docs/specs/spiral-7-stop-and-fit.md` mind az öt elfogadási feltétele teljesült. A következtetés a vizsgált szoftverre és a névleges modellekre vonatkozik. Hardver, feltöltés, külső AI és valós adatok nélkül dolgoztam.

## Záróellenőrzés

Az alábbi eredmények a köztes ellenőrzés után felmerült három magas súlyosságú hiba és a forgatómotor helyzetének javítását is tartalmazzák.

| Feltétel | Végleges eredmény |
|---|---|
| AC-1 | A Python híd és a szimulált Arduino összekapcsolt folyamatainál, a fő zár előtti és az írási zár előtti megszakításnál a WebSocket bontása után összesen 6/6 esetben csak STOP ment ki. A Z 20 lépésen maradt, a meghajtó tiltva. A JSON-kódolás előtt, már az írási zár birtokában megállított HOME sem ment ki. A 2-es STOP saját nyugtát kapott. |
| AC-2 | A leállító szál a korábbi üresállapot-vizsgálat helyett az új törlési jelző beállítása előtt állt meg. A kontrollban és az időzített esetben is az ötödik impulzusnál szakadt meg a HOME, mindkét sorszámra EMERGENCY_STOP érkezett. Az ismételt megszakítás, a hibás nyugta, nyolc párhuzamos STOP és a friss helyreállítás automatikus próbái sikerültek. |
| AC-3 | A lent részletezett Clang-beállításokkal a végleges futás 291/291 natív, 25/25 Arduino I/O és 48/48 setup és loop ellenőrzést teljesített. Külön újrafordítottam a két nyugta közé HOME-ot küldő próbát. A 2-es mozgás és a 3-as STOP EMERGENCY_STOP/FAULT, a 4-es HOME BUSY/FAULT választ kapott, Z=5 és a meghajtó tiltott maradt. A koordinátor üres kimeneti könyvtárban futtatott `pio run -d firmware` zárónaplóját ellenőriztem. Sikeres fordítás és linkelés, 21 352 bájt RAM és 328 497 bájt flash. |
| AC-4 | A megismételt `python -m unittest -v cad.test_drive_fit` 6/6 sikeres, a `python cad/verify_exports.py --rebuild` átment. A tárolt 45 export változatlan, 43 újraépült. A külön ellenpróbában a forgatómotor 0,25, 1 és 2 mm-es X eltolása egyaránt tengelyhibát adott. A kritikai vizsgálat hibás 3MF-másolatát a teljes tárolt készlet vizsgálatakor az első hiányzó Ø3,5 mm-es STEP-peremnél utasította el a kód. A regressziós próba a hozzá tartozó STL-módosítást is elutasította. |
| AC-5 | Az alábbi pytest parancsot megismételve 140 teszt sikerült kihagyás nélkül. Az eredeti változaton a koordinátor összehasonlító naplója szerint mind a nyolc új eset bukott. A frontend 19/19 próbát teljesített, a TypeScript és a Vite fordítás sikerült. A Starlette- és csomagméret-figyelmeztetés megmaradt. A két README, a kalibráció válasza és a `TelemetryPanel` egyaránt jelzi a mozgásmegszakítás lehetőségét és a tényleges időzítés bizonytalanságát. |

Az ellenpróbákban a kényszerített szálváltások konkrét sorrendekre adnak bizonyítékot. A fizikailag átadott parancs visszavonása, a valós leállítási idő, a csavarok és a szíj illeszkedése, a terhelt mozgás és a tényleges gyártási tűrések továbbra is nyitottak. A CAD ellenőrzése a háló kör alakú peremeire, méreteire, térfogatára, a vizsgált alkatrészpárokra és a mintavételezett helyzetekre terjed ki.

## Első független futás

| Terület | Parancs és megfigyelt eredmény |
|---|---|
| AC-1, AC-2 és AC-5 | `env -u GEMINI_API_KEY backend/.venv/bin/python -m pytest -ra -q backend/tests` – 139 sikeres teszt, 0 kihagyás, 1 Starlette TestClient figyelmeztetés. A koordinátor összehasonlító naplójában mind a hét új ellenőrzés megbukott az eredeti változaton. |
| AC-3 | Clang, `-Wall -Wextra -Werror -fsanitize=undefined -fno-sanitize-recover=all` mellett a három firmware-forrás és a tesztprogramok fordítása és futtatása sikerült. C++20, `TWINFORGE_HOST_TEST` mellett 291/291 natív ellenőrzés, C++17, `ARDUINO` és `TWINFORGE_HOST_TEST` mellett 25 Arduino I/O, C++20, csak `ARDUINO` mellett 40 valódi setup és loop útvonalat használó ellenőrzés teljesült. A koordinátor külön PlatformIO naplójában a `pio run -d firmware` sikeres, 21 352 bájt RAM és 328 477 bájt flash szerepel. |
| AC-4 | A CAD-környezetben `python -m unittest -v cad.test_drive_fit` – 5/5 sikeres. A `python cad/verify_exports.py --rebuild` 43 újraépített fájlt ellenőrzött. Az SVG és PNG előnézet csak a tárolt készletben szerepel. Az R12 DXF formátum egységjelölésére figyelmeztetés érkezett. |
| AC-5 | A frontend könyvtárban `npm run test` – 19/19 sikeres, 3 tesztfájl. Az `npm run build -- --outDir "$TMPDIR/vite"` külön üres könyvtárban sikeresen futtatta a TypeScript és a Vite fordítását. A JavaScript mérete 2782,50 kB, erre a Vite figyelmeztet. |

## Ellenpróbák

- Az előző audit szimulált GPIO-val és folyamatközi csövekkel összekapcsolt Python–C++ próbájánál a futó MOVE_Z az ötödik impulzusnál megállt. A fő zár előtt és az írási zár előtt megállított munkaszál esetén sem ment ki a régi HOME. Az ASGI WebSocket kapcsolatbontási próbában időzítésenként három futásból háromban csak STOP ment ki. A kiinduló Z=20 lépés megmaradt és a meghajtó tiltva maradt. A Python és a firmware valódi végrehajtási útvonalát használtam, az időzítés kényszerített.
- A megszüntetett üresállapot-vizsgálat helyett az írási zár elé tettem a STOP szál megállítását a korábbi ellenpróba ideiglenes másolatában. A kontrollban és a kényszerített esetben is az ötödik lépésnél szakadt meg a HOME. Mindkét hívó a saját sorszámához kapott EMERGENCY_STOP választ.
- A korábbi Arduino mérőprogramban a 0,12°/s fordulási próba a 33. impulzusnál érkező STOP után 1000 µs kódbeli várakozást jelzett. A 3-as mozgás és az 5-ös STOP hibaválaszát követte a 4-es kérés BUSY visszautasítása. A megszakítás bekötésének törlése ideiglenes forrásmásolatban a várt hibát adta, 5 helyett 44 000 impulzussal. A szimulált időből fizikai reakcióidő nem állapítható meg.
- Az eredeti két generátormutációval a teljes újraépítés mindkét esetben a várt helyen állt meg. A +2 mm motorfuratnál a motor központi furatát, a +0,10 mm bölcsőeltolásnál a negatív oldali fület jelölte hibásnak. További próbában a 4,5 mm-es motortengely, 7,99 mm-es csonk, 6 mm-es 20T furat és a vállról 10 mm-rel eltolódott csapágy is elutasítást kapott. A forgatómotor burkolatának külön +2 mm X eltolása azonban átment annak ellenére, hogy a 03-as tartó középfurata X=0 maradt. Jeleztem a koordinátornak.

## Adatvédelem és hivatkozások

Az első leltár 159 fájlt, az index 157 bejegyzést tartalmazott. A teljes munkafa, index, állapot és eltérések vizsgálatához privátkulcs-fejlécet, Google-, GitHub-, AWS-, Slack- és sk-formátumú kulcsot, továbbá hosszú értékkel kitöltött kulcsmezőket kerestem. Egyetlen jelölt volt a munkafán és az indexben is, a `backend/tests/test_spiral_3.py` mesterséges `fake_secret` tesztértéke. A fájl ellenőrzése alapján ez a helyi HTTP-szimulátor adatvédelmi próbájához tartozik. Kilenc kizárt út és a megengedett `.env.example` szabálypróbája megfelelt. A jelentés előtti leltárban 28 Vault-jegyzet, 107 érvényes belső és 9 érvényes relatív Markdown-hivatkozás szerepelt. A záró futásokban a 162 munkafájlban, az előkészítés előtti 157 és a részleges előkészítés utáni 161 indexbejegyzésben csak ugyanaz az ismert tesztadat szerepelt. Ellenőriztem a kiinduló commitban lévő értékkel való azonosságát. Ismeretlen titokmintát nem találtam. A `git diff --check` és a `git diff --cached --check` sikerült. A záró leltárban 31 érvényes YAML-fejléc, 120 belső és 9 relatív Markdown-hivatkozás szerepelt. A Hub minden jegyzetet elér, törött link nem volt.
