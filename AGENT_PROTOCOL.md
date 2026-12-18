# AGENT_PROTOCOL.md — Részletes Működési Kézikönyv

Ez a dokumentum rögzíti a **TwinForge 3D** projekt AI-First fejlesztési protokollját minden Lead Coordinator és subagent számára.

## 1. Stage A–D Szerepkör-Mátrix & Zárási Folyamat

| Fázis | Szerepkör | Kötelező kimenet | Tiltott tevékenység |
| :--- | :--- | :--- | :--- |
| **Stage A** | Architect / Coordinator | `docs/specs/spiral-X-<nev>.md` (AC-k, Out-of-Scope, Risk Brief, **Shared Contract / Units / Coordinate System Freeze**, Disjoint File Ownership) | Nem implementálja egyedül a teljes Spiralt review nélkül. |
| **Stage B** | Parallel Specialist Builders | Kód + unit tesztek a saját kijelölt fájljain (közös glue-fájlok tulajdonosa mindig a Coordinator vagy 1 kijelölt builder) | Nem módosíthat más builder fájljait; nincs scope creep. |
| **Stage C** | Verifier & QA | `docs/vault/03-Agent-Reviews/YYYY-MM-DD-spiral-X-verifier.md` (PASS/FAIL + futtatott parancsok kimenete + secret regex check) | Nem hagyhat jóvá bukó tesztet vagy törött `[[wikilink]]`-et; nem javítgat sunyiban. |
| **Stage D** | Adversarial Critic | `docs/vault/03-Agent-Reviews/YYYY-MM-DD-spiral-X-critic.md` (`CRITICAL`/`HIGH`/`MEDIUM`/`LOW` + javítási javaslat) | Nem dicsérget; minden kritikához konkrét javítási irány kötelező. |
| **Closeout** | Coordinator | `CRITICAL`/elfogadott `HIGH` javítások + újratesztelés + `00-MOC-Project-Hub.md` és `Dev-Log` frissítés + Conventional Commit | Nem commitolhat bukó ellenőrzéssel. |

## 2. Obsidian Vault Szabályok (`docs/vault/`)
- Minden Vault-jegyzet elején kötelező a YAML frontmatter:
  ```yaml
  ---
  title: "..."
  status: active | draft | archived
  last_updated: YYYY-MM-DD
  tags: [twinforge, ...]
  ---
  ```
- `[[wikilink]]` hivatkozások **CSAK létező** Vault-fájlokra mutathatnak (0 törött link — Stage C ellenőrzi).
- Minden új Vault-fájlt be kell kötni a `00-MOC-Project-Hub.md`-be.

## 3. Napi Dev-Log & Git Checkpoint Fegyelem
- Minden lezárt Spiral után kötelező bejegyzés a `docs/vault/02-Dev-Log/YYYY-MM-DD-devlog.md` fájlba:
  1. Mi változott
  2. Érintett fájlok
  3. Stage C teszteredmények
  4. Stage D döntések és nyitott kockázatok
  5. Következő lépés
- Git commit formátum: **Conventional Commits** (`chore(spiral-0): ...`, `feat(spiral-1): ...`, `fix(...): ...`, `docs(...): ...`).

## 4. Biztonsági Ellenőrzőlista (Stage C kötelező gate)
- `.gitignore` tartalmazza: `.env`, `.env.*`, `!.env.example`, `secrets/`, `*.pem`, `*.key`, `private/`, `data/raw/`, `.obsidian/workspace*.json`.
- `git status` és `git diff --cached` nem tartalmaz API-kulcsot, tokent vagy privát adatot.
