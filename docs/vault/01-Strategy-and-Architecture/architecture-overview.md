---
title: "TwinForge 3D — Architektúra Áttekintés & ADR-001 (V1.6)"
status: active
last_updated: 2026-12-19
tags: [twinforge, architecture, adr, v1.6]
---

# Architektúra Áttekintés & ADR-001 (V1.6)

Vissza a központi térképre: [[00-MOC-Project-Hub]]

## ADR-001: V1.6 Architektúra Döntések (2026-12-19)

| Téma | Döntés | Indoklás |
| :--- | :--- | :--- |
| **Fejlesztési sorrend (1A)** | Mock-first Vertical Slice 1 | Gyors, determinisztikus végponttól-végpontig validáció fizikai hardver nélkül; a `firmware/` egyelőre csak interfész-szerződést tartalmaz. |
| **3D Geometria & CoACD (2A)** | macOS-natív vízzáró mesh + `CoACD`; CUDA 3DGS törölve | macOS-en nincs CUDA; a CoACD vízzáró mesht igényel (Apple Object Capture CLI / Python Visual Hull + Poisson fallback). Metal/WebGPU 3DGS (`OpenSplat`/`Brush`) csak opcionális V2 modul. |
| **Mágneses X-Ray modell** | Hengeres anomália-hőtérkép + SciPy `least_squares` dipólus-lokalizáció | Egyetlen 3-tengelyes magnetométerrel a teljes 3D tomográfia alulhatározott; a dipólus-illesztés pontos $(x, y, z)$ koordinátát és dipólusmomentumot ad rejtett ferromágneses elemekre. |
| **Sim2Real & AI (3A)** | Backend: MuJoCo (natív macOS), Frontend: Rapier.js (WASM), Gemini opcionális | Összhang az MJCF exporttal, élő 60fps böngészős fizika, 100% offline tesztelhetőség API-kulcs nélkül. |
| **Nyelvezet (4A)** | Hibrid | Kód, API, fájlnevek, commitok angolul; Vault, spec-ek, Dev-Log magyarul. |

## Kapcsolódó jegyzetek
- [[hardware-and-sensor-notes]]
- [[2026-12-19-devlog]]
