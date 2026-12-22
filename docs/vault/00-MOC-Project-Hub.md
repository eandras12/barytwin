---
title: "BaryTwin — Project Hub (MOC)"
status: active
last_updated: 2026-12-22
tags: [twinforge, moc, hub, status]
---

# BaryTwin — Project Hub (MOC)

## Aktuális állapot

**Spiral 6 – hardver nélküli ellenőrzés.** A BaryTwin V1.6 prototípus. Az aktuális szerződést a `docs/specs/spiral-6-evidence-audit.md`, az indítást és az eredmények jelentését a `README.md` rögzíti. A korábbi naplók és tervdokumentumok a saját dátumuk szerinti állapotot írják le.

- A szoftver elkülöníti a szimulált, a protokollszimulátoros és az eszközről érkező adatokat. A geometria, az optikai képsor és a súrlódás soros módban is szintetikus. Megfordítási mérés nélkül a súlypont becslés marad.
- A koordinátori futásban **131 Python-teszt** (köztük nem blokkoló párhuzamos USB `STOP`), 19 frontendteszt, **291 natív firmware-ellenőrzés**, **25 szimulált Arduino-ellenőrzés** és **7 valódi `setup()`/`loop()` USB `STOP` bekötési próba** sikerült (1 lépéses megszakítási határon + mutációs próbával igazolva). Az ESP32-S3 célfordítás, a böngészős próba és a CAD-visszaolvasás részletei a [[2026-12-22-devlog]] oldalon találhatók.
- **Mechanika gyártásra kész, fizikai bench próba nyitott.** Az átmenő billentőtengely kiváltva két osztott `Ø8 mm` tengelycsonkra (`-Y`: `45 mm` + `Ø16×8 mm` tengelygyűrű, `+Y`: `54 mm` + koplanáris `60T`/`20T` GT2 szíjsík `Y = +120,50 mm`-en) + pontos `7,50 mm` koaxiális `608ZZ` csapágyfészekre (`cad/verify_exports.py --rebuild`: `0,0 mm³` ütközés + pozitív mechanikai felfekvés + mutációs próba PASS!). A valós fizikai pontosság, `HX711` kalibrációs tényező, fizikai 12V vészleállító és okostelefonos fotogrammetria (V1.7) az első összeépítés után ellenőrizendő.

## Vault Térkép

### 01 — Stratégia & Architektúra
- [[architecture-overview]] — V1.6 szoftver-architektúra, ADR-001 (Prompt Looping döntések és macOS/CoACD/Dipólus pontosítások)

### 02 — Fejlesztési Naplók (Dev-Log)
- [[2026-12-22-devlog]] — Spiral 6, eredmények és fennmaradó korlátok
- [[2026-12-21-devlog]] — A korábbi hét ellenőrzési kör története
- [[2026-12-20-devlog]] — Spiral 2, Spiral 3 és Spiral 4 (ESP32-S3 C++20 Firmware, Serial Orchestrator, README & `dev.sh`) napló
- [[2026-12-19-devlog]] — Spiral 0 bootstrap és Spiral 1 (Vertical Slice 1) napló

### 03 — Agent Review Riportok (Stage C & Stage D)
- [[2026-12-21-spiral-6-verifier]] — Független ellenőrzés, parancsok, ellenpróbák
- [[2026-12-21-spiral-6-critic]] — Öt HIGH és egy MEDIUM megállapítás visszaellenőrzése
- [[2026-12-21-full-system-audit-r7]] — Történeti jelentés a Spiral 6 előtti állapotról
- [[2026-12-20-spiral-4-verifier]] — Spiral 4 Stage C Verifier riport (PASS — 108 C++20 + 38 pytest + 3 vitest)
- [[2026-12-20-spiral-4-critic]] — Spiral 4 Stage D Adversarial Critic riport (CRITICAL/HIGH javítva, fizikai bench kockázatok naplózva)
- [[2026-12-20-spiral-3-verifier]] — Spiral 3 Stage C Verifier & Live QA riport (PASS)
- [[2026-12-20-spiral-3-critic]] — Spiral 3 Stage D Adversarial Critic riport (2 CRITICAL + 4 HIGH javítva)
- [[2026-12-20-spiral-2-verifier]] — Spiral 2 Stage C Verifier & Live QA riport (PASS)
- [[2026-12-20-spiral-2-critic]] — Spiral 2 Stage D Adversarial Critic riport (2 CRITICAL + 4 HIGH javítva)
- [[2026-12-19-spiral-1-verifier]] — Spiral 1 Stage C Verifier & Live QA riport (PASS)
- [[2026-12-19-spiral-1-critic]] — Spiral 1 Stage D Adversarial Critic riport (2 CRITICAL + 6 HIGH javítva)
- [[2026-12-19-spiral-0-verifier]] — Spiral 0 Stage C Verifier riport (PASS)
- [[2026-12-19-spiral-0-critic]] — Spiral 0 Stage D Adversarial Critic riport (1 CRITICAL + 3 HIGH javítva)

### 04 — Kutatás & Hardver Jegyzetek
- [[hardware-and-sensor-notes]] — BOM, biztonságos ESP32-S3 GPIO kiosztás, 3× HX711 CoM és mágneses dipólus fizikai modell
- [[fablab-equipment-inventory]] — FabLab géppark leltár (Craftbot FLOW IDEX/XL, Formlabs Form 3B+, Rainbow RBL4060, Makeblock Laserbox, Brother BQ25/M280D, kéziszerszámok)
- [[wiring-diagram]] — Bekötési terv, átvétel előtti ellenőrzések
- [[procurement-bom-guide]] — Teljes beszerzési & rendelési útmutató (legolcsóbb külföldi + magyar árak, linkek, 3-kosaras stratégia szenzor-kompromisszum nélkül)
- [[sze-pitch-onepager-and-outreach]] — Korábbi bemutatkozó és demóterv
- [[crash-course-core-concepts]] — 10 perces konyhanyelvű gyorstalpaló az 5 fő technológiáról (3D CoM, CoACD, MuJoCo/URDF súrlódás, mágneses dipólus, robot grasp)
- [[barytwin-deep-dive-master-guide]] — Archivált műszaki áttekintés

### 05 — Prompt Library
- [[prompt-looping-template]] — Szabványos Stage A Prompt Looping sablon
- [[subagent-brief-template]] — Szabványos Stage B/C/D Subagent Brief sablon
