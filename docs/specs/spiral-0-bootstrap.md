# Spiral 0 — Repository Bootstrap, Protocol, SPEC V1.6 & Obsidian Vault

## 1. Élesített Cél
Felépíteni a **TwinForge 3D** repó teljes, önmagát dokumentáló, hibabiztos AI-First munkakörnyezetét:
- Git repó (`main` branch) + szigorú `.gitignore` és `.env.example`
- `AGENTS.md` és `AGENT_PROTOCOL.md` (kötelező Read-Before-Act, Stage A–D, DoD)
- Frissített `SPEC.md` (V1.6 Bulletproof: macOS-natív mesh/CoACD, CUDA 3DGS törölve, mágneses anomália-hőtérkép + SciPy dipólus-lokalizáció, Mock-first Vertical Slice 1)
- Teljes Obsidian Vault (`docs/vault/`) valid YAML frontmatterrel és 0 törött `[[wikilink]]`-kel.

## 2. Explicit Out-of-Scope
- Nincs alkalmazáskód (firmware, backend, frontend) a Spiral 0-ban — ezek a Spiral 1 (Vertical Slice 1) részei.
- Nincs valódi API-kulcs, `.env` vagy privát adat.

## 3. Acceptance Criteria (AC)
- **AC-1:** A Git repó inicializálva van (`main` branch), és a `.gitignore` tartalmazza a kötelező védőmintákat (`.env*`, `!.env.example`, `secrets/`, `*.pem`, `*.key`, `private/`, `data/raw/`, `.obsidian/workspace*.json`).
- **AC-2:** Az `AGENTS.md` és `AGENT_PROTOCOL.md` létezik és tartalmazza a Read-Before-Act, Prompt Looping, Stage A–D, DoD és adatvédelmi szabályokat.
- **AC-3:** A `SPEC.md` tartalmazza a V1.6 pontosításokat (macOS-natív vízzáró mesh + CoACD, CUDA 3DGS törölve, mágneses anomália-hőtérkép + SciPy `least_squares` dipólus-lokalizáció, 1A/2A/3A/4A döntések).
- **AC-4:** A `docs/vault/` tartalmazza a `00-MOC-Project-Hub.md`, `01-Strategy-and-Architecture/architecture-overview.md`, `02-Dev-Log/2026-12-19-devlog.md`, `04-Research-and-Discovery/hardware-and-sensor-notes.md`, `05-Prompt-Library/prompt-looping-template.md`, `05-Prompt-Library/subagent-brief-template.md` fájlokat.
- **AC-5:** Minden Obsidian Vault `.md` fájl érvényes YAML frontmatterrel kezdődik (`title`, `status`, `last_updated`, `tags`).
- **AC-6:** 0 törött `[[wikilink]]` a teljes `docs/vault/` mappában.
- **AC-7:** Stage C Verifier (PASS) és Stage D Adversarial Critic riport elkészült a `docs/vault/03-Agent-Reviews/` mappában, majd tiszta Conventional Commit zárja a Spiralt.

## 4. Risk Brief
- **Kockázat:** Törött wikilinkek vagy hiányzó `.gitignore` minták -> **Mitigáció:** Stage C Python scripttel ellenőrzi az összes `[[...]]` hivatkozást és a `.gitignore` sorait.

## 5. Disjoint File Ownership
- **Bootstrap Coordinator (Stage A/B):** Gyökér protokoll fájlok, `SPEC.md`, `docs/specs/spiral-0-bootstrap.md`, `docs/vault/` kezdeti fájlok.
- **Stage C Verifier:** Csak `docs/vault/03-Agent-Reviews/2026-12-19-spiral-0-verifier.md`.
- **Stage D Critic:** Csak `docs/vault/03-Agent-Reviews/2026-12-19-spiral-0-critic.md`.
