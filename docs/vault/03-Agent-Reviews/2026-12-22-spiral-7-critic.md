---
title: "Spiral 7 – Független kritikai vizsgálat"
status: active
last_updated: 2026-12-23
tags: [twinforge, spiral-7, critic, stop, cad]
---

# Spiral 7 – Független kritikai vizsgálat

[[00-MOC-Project-Hub]] · [[2026-12-22-devlog]]

Az `f56959d` utáni munkapéldányt a `docs/specs/spiral-7-stop-and-fit.md` alapján vizsgáltam. Az alábbi ellenpróbákban az üzemi kódon kívül, szimulált bemenettel szabályoztam az érkezési időt. A CAD-próba az exportok ideiglenes másolatán futott.

## HIGH 1 – A leállítás nyugtázása előtt beérkező HOME

A `firmware/src/main.cpp` az első változatban a mozgásválasz kiírása előtt egyszer olvasta ki a várakozó bájtok számát. Az ötödik Z-lépésnél STOP-ot adtam be. A szimulált soros port az első megszakítási válasz kiírása közben, még a STOP saját nyugtája előtt kapta a teljes HOME keretet. A 2-es és 3-as válasz `EMERGENCY_STOP/FAULT`, majd a 4-es `OK/IDLE` lett. Z öt lépésről nullára ment, a meghajtó engedélyeződött. A próba közvetlenül a firmware bemenetét vizsgálta.

**Javítva és újramérve.** A firmware a nyugta kiírásának végén ismét beolvassa a pufferben váró bájtok számát. Ugyanaz a próbaprogram és bemenet újrafordítva a 4-es keretre `BUSY/FAULT` választ adott, Z öt lépésen maradt, a meghajtó tiltva maradt. A `test_usb_stop_wiring.cpp` C++20, UBSan és `-Werror` mellett 48 ellenőrzést teljesített, köztük a két darabban érkező HOME próbáját.

## HIGH 2 – Megszakítás a HOME kódolása közben

A `backend/hardware/serial_bridge.py` első javítása a törlési jelzőt még a JSON előállítása előtt vizsgálta. Az `_acquisition` munkaszálát a kódolás előtt, már az írási zár birtokában megállítottam, megszakítottam az aszinkron feladatot, majd a `stop()` belépése után folytattam a munkaszálat. A csöveken keresztül összekapcsolt Python híd és szimulált Arduino az 1-es HOME után küldte a 2-es STOP-ot. Z húsz lépésről nullára ment, a végállapot tiltott lett. A mozgás a megszakítás kezdeményezése és a STOP nyugtázása között történt.

**Javítva és újramérve.** A híd a megszakítási jelzőt az írási döntésnél, a kódolás után vizsgálja. A STOP már az írási zár felvétele előtt érvényteleníti a korábbi kéréseket. A változatlan időzítési próbában az 1-es HOME kimaradt, csak a 2-es STOP ment ki. Z húsz lépésen maradt, a meghajtó tiltva maradt. A `test_acquisition_audit.py` és `test_firmware_wire.py` fájlokban a `cancel or stop or disconnect` szűrővel 15 teszt sikerült. A már megkezdett fizikai írás visszavonhatóságát a szoftver nem garantálja.

## HIGH 3 – Eltolt furatok kizárólag a nyomtatási fájlban

Az `01c_tilt_motor_bracket.3mf` másolatában az összes `Z > 30` és `abs(X) < 18` feltételű csúcsot 2 mm-rel eltolva X irányban a központi és a négy csavarfurat együtt mozdult. A STEP és a generátor változatlan volt. Az eredeti és hibás háló mérete 52 × 24 × 92 mm, térfogata 47 622,52055 mm³, mindkettő vízzáró. A `cad/verify_exports.py --rebuild` az első javítás után mind a tárolt, mind az újraépített készletet elfogadta.

**Javítva és újramérve.** A vizsgáló a STEP zárt köréleihez keresi a háromszögháló megfelelő peremeit. A változatlan hibás 3MF másolaton a teljes `--rebuild` már az első eltolt Ø3,5 mm-es furatnál leállt. December 23-án a külön 3MF és STL ellenpróbát is megismételtem. Az eredeti két hálót elfogadta, a két vízzáró, 2 mm-rel eltolt furatú hálót a hiányzó Ø3,5 mm-es perem miatt elutasította. A perem eredeti helye az alkatrész helyi koordinátáiban X = −15,5, Y = 12 és Z = 51,5 mm.

## Záró döntés

Mindhárom HIGH találatot javították és az eredeti ellenpéldákkal visszaellenőriztem. A vizsgált hatókörben nem maradt nyitott CRITICAL vagy HIGH hiba. A névleges `python cad/verify_exports.py --rebuild` mind a 43 újraépített fájlt ellenőrizte. A `python -m unittest -v cad.test_drive_fit` hat tesztje átment. A peremvizsgálat a teljes STEP-körélekre terjed ki, a háló minden felületének azonosságát nem igazolja. A fizikai illeszkedést és a tényleges leállítási időt csak hardverrel lehet ellenőrizni.
