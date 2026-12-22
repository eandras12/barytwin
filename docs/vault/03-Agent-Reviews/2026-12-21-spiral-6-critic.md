---
title: "Spiral 6 – Független kritikai vizsgálat"
status: active
last_updated: 2026-12-21
tags: [barytwin, spiral-6, critic, stage-d, firmware, serial]
---

# Spiral 6 – Stage D

[[00-MOC-Project-Hub]] · [[2026-12-21-devlog]] · [[2026-12-21-spiral-6-verifier]]

## Mit mutattak az ellenpróbák?

Az első körben **öt HIGH és egy MEDIUM** hibát sikerült reprodukálni. A megvizsgált szoftverutakon külön CRITICAL vagy LOW hibát nem találtam. A kísérleteket a `docs/specs/spiral-6-evidence-audit.md` AC-2 és AC-3 feltételeihez végeztem.

Önálló FastAPI `TestClient` futásokat indítottam a projekt Python-környezetében, külső AI-kulcs nélkül. A `serial` módú kezelőhöz valódi `SerialHardwareBridge` és mögé `LoopbackEsp32Transport` került. A `POST /api/hardware/calibrate` kezdetén üres, a `POST /api/scan/run` kezdetén terhelt asztalt állítottam be, a mérési kérésben `expected_mode=serial` szerepelt. A módosítást a szimulált szenzornál, a keretezés és kiértékelés előtt alkalmaztam. A válaszokat és a parancstörténetet külön ellenőriztem.

A hibamentes, 245 g-os kontroll HTTP 200 / 200 eredményt adott. A válaszban `source=loopback` és `geometry_source=synthetic` szerepelt. Az alábbi öt hiba mindegyikére ugyancsak HTTP 200 / 200 és `calibrated=true` érkezett az első reprodukáláskor.

| Azonosító | Ellenpélda és következmény | Ellenőrzés a javítás után |
| --- | --- | --- |
| HIGH-1 | Az első forgatáskor a terhelt tárgy eltűnt. A tömeg és a mágneses jel különböző állapotokhoz tartozott. | A mágneses minták összterhelésének összevetése a vízszintes referenciával a mérésben HTTP 503-at adott. |
| HIGH-2 | A `MOVE_Z` nulla célján a visszajelzett `endstop_z_home=false` ellenére sikeres volt a parkolás. | Ha már a kalibráláskor nyitott, HTTP 503, majd a mérés 409. Ha csak a terhelt parkoláskor nyitott, a mérés HTTP 503. |
| HIGH-3 | Minden `(x,0,z)` gyorsulásvektort `(x,0.8z,0.6z)` váltott fel. A vektor hossza és a számított előrebillenés azonos maradt, oldalra mégis 53,13°-ot dőlt az érzékelő. | Az oldalirány ellenőrzésével a kalibrálás HTTP 503, a következő mérés 409. |
| HIGH-4 | `mass_kg=1.49`, `com_m=(0.021,0,0.05)` mellett az egyik névlegesen 1 kg-os cella 1092,214 g-ig jutott. | Az első túllépésnél, 1041,809 g-nál HTTP 503. A mágneses mérés alatt a változatlan összegű `[1001,-378,-378]` g minta is 503-at eredményezett. |
| HIGH-5 | Már a Phase 0 első pozitív Z-n végzett `MOVE_ROTATE` parancsakor a felhasználó felteszi a tárgyat. A saját mágneses jele bekerül az üres háttérbe. | A mágneses kalibrálás alatt az üres referencia tömegétől való eltérés HTTP 503-at okozott. A következő mérés HTTP 409-et adott. |

Az öt javítás után minden hibás művelet utolsó parancsa `STOP` volt, a kalibráltság hamis lett. Ez a kérést igazolja. A fizikai megállás erőtani és időbeli hatása itt nem mérhető.

**MEDIUM-1 – Korábbi eredmény és kalibráltság váratlan kivétel után.** Sikeres kalibrálást és mérést követően a szimulált adatforrás `OSError` kivételt dobott. A második mérés HTTP 500-zal tért vissza, a `GET /api/twin/latest` mégis 200-at adott, a kezelő kalibráltnak látszott. Ez a próba az API kivételkezelését vizsgálta. Az éles soros illesztő a szokásos I/O-hibák jelentős részét már önállóan átalakítja.

Az újrapróbán az API általános HTTP 503 hibát adott, a korábbi eredményt lekérve HTTP 404 érkezett és `calibrated=false` lett. A hibás adatforrás a `STOP` visszaigazolását is megakadályozta.

**Az öt HIGH és az egy MEDIUM ellenpróba az API-szinten lezárva.** A célzott regressziós futás `env -u GEMINI_API_KEY backend/.venv/bin/python -m pytest -q -ra backend/tests/test_acquisition_audit.py` eredménye 50 sikeres teszt, kihagyás nélkül. A Starlette TestClient a httpx használatának későbbi kivezetésére figyelmeztetett.

## Önálló firmware-ellenpróba

A HIGH-3 esetet a backend kihagyásával is ellenőriztem. A `TWINFORGE_HOST_TEST` kapcsolóval fordított C++20 vezérlőben az `init()` után a `set_simulated_accel_mps2({0, 0.8f*g, 0.6f*g})` bemenetre a `HOME` kezdetben `OK/IDLE` választ adott, engedélyezett motorokkal. Az újrafordított, javított vezérlő ugyanerre `SENSOR_FAULT/FAULT`, `home_sensor_preflight_failed` választ adott. A motorengedélyezés kikapcsolt állapotban maradt. A firmware ellenpróbája is sikerült.

## A bizonyíték határai

- A tárázott terhelésből az ismeretlen abszolút előterhelés nem állapítható meg. A névleges 420 számlálás/gramm csatornánként ellenőrizendő. Az üres kalibrálás az érzékenységet nem határozza meg.
- Az azonos tömegű tárgycsere és a már a tárázás előtt fennálló ismeretlen terhelés külön referencia nélkül rejtve maradhat. A terepi méréshez üres asztal és felügyelt tárgykezelés szükséges.
- A szimulált végállás és lépésszám nem igazolja a Z és a forgás tényleges helyzetét. A CAD szerelhetősége, a kapcsolók tűrése és a fizikai biztonság külön vizsgálatot igényel.
