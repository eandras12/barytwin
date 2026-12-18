# AGENTS.md — TwinForge 3D Kötelező Működési Szabályzat

Minden agentnek és subagentnek **kötelező** betartania ezt a szabályzatot és az `AGENT_PROTOCOL.md` részletes előírásait.

## 1. Read-Before-Act Rule (Kötelező olvasás cselekvés előtt)
Mielőtt bármit terveznél, írnál vagy módosítanál ebben a repóban, **KÖTELEZŐ** elolvasnod:
1. `AGENTS.md` (ez a fájl) és `AGENT_PROTOCOL.md`
2. `docs/vault/00-MOC-Project-Hub.md`
3. A legfrissebb `docs/vault/02-Dev-Log/YYYY-MM-DD-devlog.md` fájlt
4. Az aktív specifikációt a `docs/specs/` mappában
5. A `private/` státuszfájlt (ha létezik)

**Ezek elolvasása nélkül végzett tervezés vagy módosítás érvénytelen.**

## 2. Alapelvek
- **Evidence Before Assertions:** Soha ne állítsd, hogy valami kész, működik vagy átment, amíg nem futtattál konkrét ellenőrzést (teszt, build, élő futtatás, link-check) és nem láttad a kimenetét.
- **Nincs bólogatás:** Kockázat, scope creep, túlbonyolítás vagy vakfolt esetén szólj egyenesen, tényekkel és jobb alternatívával.
- **Nyelvezet (4A):** Kód, fájlnevek, API-k és Git commitok **angolul**; `docs/vault/`, Dev-Logok, spec-ek és kommunikáció **magyarul**.

## 3. Prompt Looping & 4-Fázisú Szerepkör-Szétválasztás
Minden új Spiral előtt:
- **Stage A (Architect/Coordinator):** Specifikáció (`docs/specs/spiral-X-<nev>.md`) élesített céllal, Explicit Out-of-Scope-pal, bináris Acceptance Criteria-kkal (`AC-1..AC-N`), Risk Brieffel és **Disjoint File Ownership** táblával.
- **Stage B (Parallel Specialist Builders):** Párhuzamos subagentek szigorúan elkülönített fájlokon. Más builder fájlját módosítani tilos.
- **Stage C (Verifier & QA):** Független objektív ellenőrzés -> `docs/vault/03-Agent-Reviews/YYYY-MM-DD-spiral-X-verifier.md`.
- **Stage D (Adversarial Critic):** Független kíméletlen kritikai audit (`CRITICAL`/`HIGH`/`MEDIUM`/`LOW`) -> `docs/vault/03-Agent-Reviews/YYYY-MM-DD-spiral-X-critic.md`.

**Definition of Done:** Stage C PASS + Stage D minden `CRITICAL` (és elfogadott `HIGH`) találata javítva és újratesztelve + Dev-Log és `00-MOC-Project-Hub.md` frissítve + tiszta Conventional Commit.

## 4. Biztonság & Adatvédelem (Vörös Vonal)
- SOHA ne kerüljön API-kulcs, `.env`, privát kulcs, valódi PII vagy NDA-adat a repóba.
- Teszteléshez és demóhoz 100% szintetikus adat (`data/synthetic/`).
- A `.gitignore` védőszabályainak feloldása tilos.
