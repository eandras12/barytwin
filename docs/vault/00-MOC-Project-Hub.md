---
title: "TwinForge 3D — Project Hub (MOC)"
status: active
last_updated: 2026-12-19
tags: [twinforge, moc, hub, status]
---

# TwinForge 3D — Project Hub (MOC)

## Aktuális Státusz
- **Aktív mérföldkő:** **TwinForge 3D V1.6.0 — Spiral 0..5 TELJESEN KÉSZ (PASS)** (Szoftver: 108 C++20 + 38 pytest + 3 vitest + élő QA; Hardver CAD: 8 paraméteres Build123d `.STEP`/`.STL`/`.3MF` + Rainbow RBL4060 lézer `.DXF`/`.SVG` + FabLab gyártási útmutató).
- **Specifikáció verzió:** V1.6 Bulletproof (`SPEC.md` a repó gyökerében)
- **Fejlesztési stratégia:** Spiral 0–4 teljes szoftveres & firmware stack → Spiral 5 FabLab-optimalizált paraméteres 3D CAD & lézervágó csomag
- **Aktuális fókusz:** A teljes digitális és nyomtatható gyártási csomag kész — következő lépés a FabLabban történő 3D nyomtatás (Craftbot FLOW IDEX / XL), lézervágás (Rainbow RBL4060) és az első fizikai összeszerelés.

## Vault Térkép

### 01 — Stratégia & Architektúra
- [[architecture-overview]] — V1.6 szoftver-architektúra, ADR-001 (Prompt Looping döntések és macOS/CoACD/Dipólus pontosítások)

### 02 — Fejlesztési Naplók (Dev-Log)
- [[2026-12-20-devlog]] — Spiral 2, Spiral 3 és Spiral 4 (ESP32-S3 C++20 Firmware, Serial Orchestrator, README & `dev.sh`) napló
- [[2026-12-19-devlog]] — Spiral 0 bootstrap és Spiral 1 (Vertical Slice 1) napló

### 03 — Agent Review Riportok (Stage C & Stage D)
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
- [[sze-pitch-onepager-and-outreach]] — SZE konzulens-shortlist (Dr. Monek Gergő Dávid, Dr. Ballagi Áron, Dr. Pozna Claudiu Radu), HSUP alumni stratégia, 1 oldalas pitch és küldésre kész e-mail sablonok

### 05 — Prompt Library
- [[prompt-looping-template]] — Szabványos Stage A Prompt Looping sablon
- [[subagent-brief-template]] — Szabványos Stage B/C/D Subagent Brief sablon
