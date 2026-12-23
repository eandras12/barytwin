---
title: "BaryTwin — Project Hub (MOC)"
status: active
last_updated: 2026-12-23
tags: [twinforge, moc, hub, status]
---

# BaryTwin — Project Hub (MOC)

## Aktuális állapot

**Spiral 7 – leállítás és a szerelési geometria ellenőrzése.** A BaryTwin V1.6 prototípus. Az aktuális feltételek a `docs/specs/spiral-7-stop-and-fit.md` fájlban, az eredmények és korlátok a [[2026-12-23-devlog]] oldalon olvashatók. A korábbi naplók saját időpontjuk állapotát rögzítik.

- A szoftver elkülöníti a szimulált, a protokollszimulátoros és az eszközről érkező adatokat. A geometria, az optikai képsor és a súrlódás soros módban is szintetikus. Megfordítási mérés nélkül a súlypont becslés marad.
- A megszakítás érvényteleníti a korábban ütemezett soros parancsokat. Az USB `STOP` reakcióidejét fizikai eszközön még nem mértük. A független leállítás és a kalibráció ellenőrzése nyitott.
- A névleges szerelési terv 45 és 54 mm-es Ø8 mm-es csonkokkal számol. A fészkek és a tengelyek ellenőrzése a modellekre vonatkozik. A valós rögzítés, tűrés, szíjfeszítés és terhelés alatti működés mérése még hátravan. A szerelési feltételeket a `cad/PRINT_AND_ASSEMBLY_GUIDE.md` részletezi.

## Vault Térkép

### 01 — Stratégia & Architektúra
- [[architecture-overview]] — V1.6 szoftver-architektúra, ADR-001 (Prompt Looping döntések és macOS/CoACD/Dipólus pontosítások)

### 02 — Fejlesztési Naplók (Dev-Log)
- [[2026-12-23-devlog]] — Spiral 7, a végleges kód és a nyomtatási hálók ellenőrzése
- [[2026-12-22-devlog]] — Spiral 6 és 7, eredmények és fennmaradó korlátok
- [[2026-12-21-devlog]] — A korábbi hét ellenőrzési kör története
- [[2026-12-20-devlog]] — Spiral 2, Spiral 3 és Spiral 4 (ESP32-S3 C++20 Firmware, Serial Orchestrator, README & `dev.sh`) napló
- [[2026-12-19-devlog]] — Spiral 0 bootstrap és Spiral 1 (Vertical Slice 1) napló

### 03 — Agent Review Riportok (Stage C & Stage D)
- [[2026-12-22-spiral-7-verifier]] — Megszakítás, firmware, CAD és kiadási ellenőrzések
- [[2026-12-22-spiral-7-critic]] — Időzítési ellenpróbák és eltolódott furatok a nyomtatási hálóban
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
