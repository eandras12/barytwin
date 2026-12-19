---
title: "TwinForge 3D — Project Hub (MOC)"
status: active
last_updated: 2026-12-19
tags: [twinforge, moc, hub, status]
---

# TwinForge 3D — Project Hub (MOC)

## Aktuális Státusz
- **Aktív mérföldkő:** Spiral 1 (Vertical Slice 1) — **KÉSZ (PASS)** → Következő: Spiral 2 (macOS vízzáró mesh + CoACD + MuJoCo Sim2Real / URDF-MJCF export)
- **Specifikáció verzió:** V1.6 Bulletproof (`SPEC.md` a repó gyökerében)
- **Fejlesztési stratégia:** Mock-first Vertical Slice 1 (1A, 2A, 3A, 4A)
- **Aktuális fókusz:** Vertical Slice 1 teljes végponttól-végpontig pipeline lezárva (firmware contract, mock hardver, 3D CoM + Flip-and-Stitch, mágneses dipólus-lokalizáció, Force-Closure grasp, FastAPI WS, React + Three.js + Rapier.js lejtő-szimulátor).

## Vault Térkép

### 01 — Stratégia & Architektúra
- [[architecture-overview]] — V1.6 szoftver-architektúra, ADR-001 (Prompt Looping döntések és macOS/CoACD/Dipólus pontosítások)

### 02 — Fejlesztési Naplók (Dev-Log)
- [[2026-12-19-devlog]] — Spiral 0 bootstrap és Spiral 1 (Vertical Slice 1) napló

### 03 — Agent Review Riportok (Stage C & Stage D)
- [[2026-12-19-spiral-0-verifier]] — Spiral 0 Stage C Verifier riport (PASS)
- [[2026-12-19-spiral-0-critic]] — Spiral 0 Stage D Adversarial Critic riport (1 CRITICAL + 3 HIGH javítva)
- [[2026-12-19-spiral-1-verifier]] — Spiral 1 Stage C Verifier & Live QA riport (PASS)
- [[2026-12-19-spiral-1-critic]] — Spiral 1 Stage D Adversarial Critic riport (2 CRITICAL + 6 HIGH javítva)

### 04 — Kutatás & Hardver Jegyzetek
- [[hardware-and-sensor-notes]] — BOM, biztonságos ESP32-S3 GPIO kiosztás, 3× HX711 CoM és mágneses dipólus fizikai modell

### 05 — Prompt Library
- [[prompt-looping-template]] — Szabványos Stage A Prompt Looping sablon
- [[subagent-brief-template]] — Szabványos Stage B/C/D Subagent Brief sablon
