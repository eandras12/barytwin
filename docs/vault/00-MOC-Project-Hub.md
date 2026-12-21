---
title: "BaryTwin — Project Hub (MOC)"
status: active
last_updated: 2026-12-21
tags: [twinforge, moc, hub, status]
---

# BaryTwin — Project Hub (MOC)

## Aktuális Státusz
- **Aktív mérföldkő:** **BaryTwin V1.6.0 — Spiral 0..5 + Beszerzés + SZE Pitch & Outreach TELJESEN KÉSZ**
  - **Szoftver & Firmware:** 216/216 C++20 firmware teszt (+ 3/3 `#ifdef ARDUINO` fordítás) + 44/44 pytest + 3/3 vitest + 84/84 élő Python↔C++20 NDJSON wire keret + 9/9 élő 100-lépéses MuJoCo export (max Sim2Real RMSE `0.88 mm`) + élő böngésző QA PASS (0 konzol- és oldalhiba; 7 teljes audit-körben összesen **47 valós hardver/fizika/CAD/firmware/UI/BOM találat javítva**).
  - **Hardver CAD (Mobilis 8 órás hibrid, `0..40°` zéró-ütközés & teljes COTS-illeszkedés):** 13 komponens (`cad/build_twinforge_cad.py` → 2 db Rainbow RBL4060 lézer `.DXF`/`.SVG` [`330×300 mm` alaplap + egybefüggő 2-ARC `Ø150 mm` akril] + 10 db egyenként 1.8–5.5 óra alatt támasz nélkül nyomtatható `.3mf`/`.stl`/`.step` PETG alkatrész, integrált Tilt-Home (`01b`) és Z-Home (`06a` `M3×25` távtartó, `36.9 mm` auto-offset) endstop furatokkal, `04` süllyesztett M3 kuplung-fészkekkel (`13 mm` rés, `41.25 mm` `z_offset`), `07` állva nyomtatható `0.0%` túlnyúlással, `-X` Z-toronnyal és `GT2-200mm` 3:1 hajtással; `gemcad_check_step`: 13/13 valid, 0 ütközés, 0 `blatant_defect`, 0 `heuristic_violation`, 0 SAT `0..40°` ütközés).
  - **Beszerzés & Összeszerelés:** 3-kosaras ~58 000 – 60 000 Ft (budget ~39–44k Ft) BOM (`procurement-bom-guide`), laikusbarát nyomtatási/összeszerelési (`cad/PRINT_AND_ASSEMBLY_GUIDE.md`) és bekötési útmutató (`wiring-diagram`).
  - **Finanszírozás & SZE Outreach:** SZE konzulens-shortlist, One-Pager, 2 e-mail sablon, 3 perces élő demó-forgatókönyv (`sze-pitch-onepager-and-outreach`), 10 perces műszaki gyorstalpaló (`crash-course-core-concepts`), valamint privát CRM/határidő-napló (`private/outreach-tracker.md`, Gitből kizárva).
- **Specifikáció verzió:** V1.6 Bulletproof (`SPEC.md` a repó gyökerében)
- **Aktuális fókusz:** SZE konzulens- és inkubátor-megkeresések elindítása (`private/outreach-tracker.md` követésével), Mobilis FabLab nyomtatás/lézervágás még a tavaszi félévben, majd az alkatrészek megrendelése és az első fizikai prototípus összeépítése.

## Vault Térkép

### 01 — Stratégia & Architektúra
- [[architecture-overview]] — V1.6 szoftver-architektúra, ADR-001 (Prompt Looping döntések és macOS/CoACD/Dipólus pontosítások)

### 02 — Fejlesztési Naplók (Dev-Log)
- [[2026-12-21-devlog]] — 7-Körös Teljes Hardver/Firmware/UI/CAD/Fizika Hardening Audit (47 valós hiba javítása: integrált Tilt/Z-Home endstopok, `07` állva `0.0%` túlnyúlás, rámpás Z-homing, 0-drift step counter, MuJoCo `0.56 mm` RMSE, serial UI biztonsági zárak) & Teljes Rendszer-Kézikönyv
- [[2026-12-20-devlog]] — Spiral 2, Spiral 3 és Spiral 4 (ESP32-S3 C++20 Firmware, Serial Orchestrator, README & `dev.sh`) napló
- [[2026-12-19-devlog]] — Spiral 0 bootstrap és Spiral 1 (Vertical Slice 1) napló

### 03 — Agent Review Riportok (Stage C & Stage D)
- [[2026-12-21-full-system-audit-r7]] — Teljes Rendszer-Audit & Verifikációs Riport (1–7. kör, 47 javított hiba, reprodukálható parancsok, 216 C++20 + 44 pytest + 9× MuJoCo + 13/13 CAD PASS)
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
- [[wiring-diagram]] — Teljes 12V/5V/3.3V táp-architektúra, 18-lábas ESP32-S3 bekötési táblázat, TMC2209/HX711 védelem és 5-lépéses füstmentes indítási teszt
- [[procurement-bom-guide]] — Teljes beszerzési & rendelési útmutató (legolcsóbb külföldi + magyar árak, linkek, 3-kosaras stratégia szenzor-kompromisszum nélkül)
- [[sze-pitch-onepager-and-outreach]] — SZE konzulens-shortlist (Dr. Monek Gergő Dávid, Dr. Ballagi Áron, Dr. Pozna Claudiu Radu), HSUP alumni stratégia, 1 oldalas pitch, 2 e-mail sablon és 3 perces élő demó-forgatókönyv
- [[crash-course-core-concepts]] — 10 perces konyhanyelvű gyorstalpaló az 5 fő technológiáról (3D CoM, CoACD, MuJoCo/URDF súrlódás, mágneses dipólus, robot grasp)
- [[barytwin-deep-dive-master-guide]] — Teljes rendszer-kézikönyv A-tól Z-ig (firmware, 7 fázisú backend, frontend, Mermaid ábrák, pontos kódsorok, 47 javított „szintetikusan zöld” audit-találat és 10 Dr. Monek villámkérdés)

### 05 — Prompt Library
- [[prompt-looping-template]] — Szabványos Stage A Prompt Looping sablon
- [[subagent-brief-template]] — Szabványos Stage B/C/D Subagent Brief sablon
