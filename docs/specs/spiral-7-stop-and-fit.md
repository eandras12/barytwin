# Spiral 7 – Leállítás és a szerelési geometria ellenőrzése

## Cél

Az f56959d ellenpróbáinak javítása. A megszakított mérésből nem indulhat újabb mozgás. Az ellenőrzés akkor jelezzen hibát, ha maga az újraépített alkatrész változik vagy a névleges szerelési modell nem illeszkedik.

## Határok és közös szerződés

A Spiral 6 mértékegységei, jobbkezes Z-felfelé rendszer, az NDJSON kérésformátum és a motorok mozgáshatárai maradnak. A soros válasz a kérés sorszámát viszi. Mozgás közbeni váratlan, érvényes kérésre visszautasítás jár. A STOP megszakít, később külön kezdeményezett HOME helyreállíthat. A CAD méretei mm-ben értendők. Nincs külső szolgáltatás, fizikai eszköz, feltöltés, gyártás, valós adatos mérés vagy gyártási jóváhagyás. Csak szintetikus tesztbemenet használható.

## Elfogadás

- AC-1. A mérés kezdetén elküldés előtt két ponton megállított HOME sem megy ki megszakítás után. A WebSocket-bontás, ismételt megszakítás és későbbi önálló helyreállítás automatikus próbát kap.
- AC-2. A STOP írása nem várhat egy korábbi mozgás válaszára. A küldés és az olvasási sorrend egyértelmű. A régi üresállapot-vizsgálati rés megszűnik. Párhuzamos hívások sem cserélnek választ.
- AC-3. A firmware a mozgás közben érkező érvényes egyéb parancsot nem hajtja végre és sorszámmal elutasítja. A STOP prioritása megmarad. Lassú lépés várakozása alatt is legyen megszakítási lehetőség. Host, Arduino, bekötési próba és ESP32-S3 fordítás sikeres.
- AC-4. A STEP-furatok és vállak a tényleges összeállításból mérhetők. A +2 mm motorfurat és a +0,10 mm bölcsőeltolás megbukik. A korábbi öt eltolás, a fészekből kikerült csapágy, az alulméretes tengely és a túlméretes tárcsafurat is megbukik. A névleges modell és az újraépítés átmegy. A rögzítés korlátai szerepelnek a leírásban.
- AC-5. A teljes backend- és frontendteszt, típusellenőrzés és build sikeres. A felület, a válaszok és a leírások egységesen ismertetik a STOP határait. A link- és titokminta-ellenőrzés, független ellenőrzés és kritika dokumentált.

A független ellenpróbák alapján az AC-3 a megszakított mozgás válasza alatt, a STOP visszaigazolása előtt pufferbe kerülő HOME elutasítását is tartalmazza. Az AC-4 része a hibás nyomtatási háló elutasítása változatlan STEP mellett, valamint a forgatómotor és a tartó furatának illeszkedése.

## Kockázatok

A munkaszál a hívó megszakítása után is futhat. A lassú vagy kieső eszköz késleltetheti a visszaigazolást. A szoftveres STOP és a szimulált időzítés nem bizonyít fizikai leállást. A modell ellenőrzése nem bizonyít anyagszilárdságot, valós gyártási tűrést vagy rögzítési teherbírást.

## Kizárólagos fájlfelelősség

| Felelős | Fájlok |
|---|---|
| CAD builder | cad/** |
| Firmware builder | firmware/** |
| Koordinátor | backend/**, frontend/**, README.md, docs/specs/**, Hub, Dev-Log, bekötési és beszerzési leírás, integráció |
| Független ellenőr | docs/vault/03-Agent-Reviews/2026-12-22-spiral-7-verifier.md |
| Független kritikus | docs/vault/03-Agent-Reviews/2026-12-22-spiral-7-critic.md |
