# Spiral 6 — Hardver nélküli ellenőrzés és bizonyítható mérési eredet

## Cél
A teljes verziózott projekt leltározása és ellenőrzése. A hamis sikerjelzések megszüntetése az eszköz, az API, az export és a kezelőfelület határain. A reprodukálható hibákhoz negatív kontroll kell.

## Határok
Kizárt a fizikai üzembe helyezés, gyártás, eszközmozgatás, külső AI szolgáltatás hívása, valódi adatok és kulcsok használata. Függőségek, gyorsítótárak, személyes fájlok és korábbi történeti naplók nem szoftverforrások. A hardver, a fotogrammetria, a gyártási tűrések és a valós pontosság igazolása nyitott marad.

## Közös szerződés, mértékegységek, koordináták
Marad a jobbkezes Z-felfelé, SI, a dróton fok/mm/g/µT, 1024 bájt NDJSON és a nyolc parancs. A CAD felső határa miatt a Z parancstartomány 0–120 mm, pozitív billentéshez Z ≥ 100 mm kell. Értékelhetetlen jel esetén magnetic_xray.dipole = null. A válasz teljes, véges snapshotot tartalmaz. A DigitalTwinResult új mezői: source = mock | loopback | serial, scan_id (egyedi string). A geometry, súrlódás, optikai és Sim2Real referencia minden módban szintetikus. A physics_com.com_flipped_m és cross_validation_error_mm null, passed_validation false, ha nincs második mérés. A sim2real.slipped=false jelzi, hogy nincs kinetikus illesztés. ScanRequest.expected_mode = mock | serial (alapból mock), REST és WS azonos. A latest és export üres soros állapotban 404, exporthoz opcionális scan_id lekérdezési paraméter, eltéréskor 409.

## Elfogadás
- AC-1: A kötelező olvasás, fájlleltár, függőség-ellenőrzés és az elérhető tesztcélok eredménye dokumentált. Kihagyott célhoz nincs PASS.
- AC-2: Hibás parancs vagy hiányos szenzorválasz nem eredményezhet sikeres mérést. A firmware gazdagépes regressziói átmennek.
- AC-3: Nincs önmagából előállított flip PASS, rejtett mock váltás vagy lejárt kalibráció újrafelhasználása. A foglalt művelet, az eltérő mód és a régi export azonosító elutasítása tesztelt.
- AC-4: A felület jelzi az eredetet, a hiányzó validációt és az illesztés hiányát, soros művelet csak tudatos indítással történik. TypeScript, build és Vitest sikeres.
- AC-5: A fizikai illesztések degenerált bemeneteire negatív tesztek vannak. Mind a 9 profil–felület kombináció XML, háló és MuJoCo futtatása ellenőrzött.
- AC-6: A CAD fájlok gépi ellenőrzése, a dokumentáció és a kód eltérései, fennmaradó korlátok, Stage C és D, linkek és titokminta-ellenőrzés dokumentáltak.

## Kockázatok
A loopback közös modellből származó hibáit kézi ellenpéldákkal, a versenyhelyzeteket párhuzamos kérésekkel, az eltérő firmware ágakat elérhető fordítókkal vizsgáljuk. Nem állítunk valódi pontosságot szintetikus RMSE alapján.

## Kizárólagos fájlfelelősség
| Szerep | Fájlok |
| --- | --- |
| Firmware builder | firmware/** |
| UI builder | frontend/src/**, frontend/package-lock.json |
| Fizika builder | backend/pipeline/{sim2real_cal,magnetic_xray,vision_mesh,grasp_synthesis,friction_tracker,exporter}.py, backend/hardware/camera_client.py, backend/tests/test_physics_audit.py |
| Koordinátor | minden más kód, teszt, spec, dokumentáció és integráció |
| Független C és D | kizárólag a saját 2026-12-21-spiral-6-verifier és -critic Vault riport |
