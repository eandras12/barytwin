---
title: "TwinForge 3D — Project Hub (MOC)"
status: active
last_updated: 2026-12-19
tags: [twinforge, moc, hub, status]
---

# TwinForge 3D — Project Hub (MOC)

## Aktuális Státusz
- **Aktív mérföldkő:** Spiral 3 (ESP32-S3 Serial Bridge + 120 fps OpenCV Optical Flow + Gemini AI Inspector) — **KÉSZ (PASS)** → Teljes V1.6 szoftveres stack kész; következő opcionális mérföldkő: Spiral 4 (valódi ESP32-S3 C++20 firmware driverek + fizikai hardveres integráció / V2 Metal 3DGS)
- **Specifikáció verzió:** V1.6 Bulletproof (`SPEC.md` a repó gyökerében)
- **Fejlesztési stratégia:** Mock-first Vertical Slice 1 → Spiral 2 (CoACD + MuJoCo + Export) → Spiral 3 (Serial + OpenCV + Gemini AI)
- **Aktuális fókusz:** A teljes TwinForge 3D V1.6 szoftver-architektúra végponttól-végpontig működik, tesztelve és dokumentálva (35/35 backend pytest, 3/3 frontend vitest, 0 hiba élő böngésző QA-n).

## Vault Térkép

### 01 — Stratégia & Architektúra
- [[architecture-overview]] — V1.6 szoftver-architektúra, ADR-001 (Prompt Looping döntések és macOS/CoACD/Dipólus pontosítások)

### 02 — Fejlesztési Naplók (Dev-Log)
- [[2026-12-20-devlog]] — Spiral 2 (CoACD, MuJoCo Sim2Real, Export) és Spiral 3 (ESP32-S3 Serial Bridge, OpenCV Optical Flow, Gemini AI Inspector) napló
- [[2026-12-19-devlog]] — Spiral 0 bootstrap és Spiral 1 (Vertical Slice 1) napló

### 03 — Agent Review Riportok (Stage C & Stage D)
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

### 05 — Prompt Library
- [[prompt-looping-template]] — Szabványos Stage A Prompt Looping sablon
- [[subagent-brief-template]] — Szabványos Stage B/C/D Subagent Brief sablon
