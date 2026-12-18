---
title: "Spiral 0 — Stage D Adversarial Critic Riport"
status: active
last_updated: 2026-12-19
tags: [twinforge, review, stage-d, critic, spiral-0]
---

# Spiral 0 — Stage D Adversarial Critic Riport

Vissza: [[00-MOC-Project-Hub]] | Dev-Log: [[2026-12-19-devlog]] | Architektúra: [[architecture-overview]] | Hardver & Fizika: [[hardware-and-sensor-notes]]

## Vezetői Összefoglaló (Ítélet)

- **Állapot:** **CONDITIONAL FAIL (1 CRITICAL, 3 HIGH, 2 MEDIUM, 1 LOW)**
- **Döntési szabály (`AGENTS.md` DoD):** A `CRITICAL` találat (`.gitignore` Vault-útvonal lyuk) javítása **kötelező a Spiral 0 commit előtt**. A 3 `HIGH` találat (fizikai egyenletek kétértelműségei és a Stage A interfész-fagyasztás hiánya) javítása **kötelező a Spiral 1 Stage B párhuzamos builderek indítása előtt**, különben a `mock_hardware.py`, `physics_com.py`, `magnetic_xray.py`, `grasp_synthesis.py` és a `frontend/` kódok garantáltan inkonzisztens egységekkel, tengelyekkel és JSON sémákkal fognak elkészülni.

| Súlyosság | Darabszám | Azonosítók |
| :--- | :---: | :--- |
| **CRITICAL** | 1 | `CRIT-01` |
| **HIGH** | 3 | `HIGH-01`, `HIGH-02`, `HIGH-03` |
| **MEDIUM** | 2 | `MED-01`, `MED-02` |
| **LOW** | 1 | `LOW-01` |

---

## Részletes Találatok

### [CRITICAL] CRIT-01 — `.gitignore` nem védi a `docs/vault/.obsidian/` mappát (és hiányos titok/artifact védelem)

- **Érintett fájlok:** `.gitignore`, `AGENT_PROTOCOL.md` (4. pont)
- **Tény / Bizonyíték:**
  - A `.gitignore` 16–19. sorai ezt tartalmazzák:
    ```gitignore
    .obsidian/workspace.json
    .obsidian/workspace-mobile.json
    .obsidian/workspace*.json
    .obsidian/cache
    ```
  - A Git `.gitignore` szabályai szerint minden olyan minta, amelyben a záró karakteren kívül `/` szerepel, **a repó gyökerére rögzül** (`/.obsidian/...`). Mivel az Obsidian Vault ténylegesen a `docs/vault/` mappában van, az Obsidian a `docs/vault/.obsidian/workspace.json` és `docs/vault/.obsidian/cache` fájlokat fogja létrehozni.
  - Empirikus ellenőrzés (`git check-ignore -v docs/vault/.obsidian/workspace.json docs/vault/.obsidian/workspace-mobile.json docs/vault/.obsidian/cache`): **0 találat — ezek a fájlok NEM ignoráltak**, így az első Obsidian-megnyitás után be fognak kerülni a `git status`-ba és commitba.
  - A 16–17. sor ráadásul redundáns a 18. sorral, és hiányoznak a gyakori titok- és teszt-artifact minták (`**/data/raw/`, `credentials.json`, `*service-account*.json`, `*.secret`, `.npmrc`, `.pypirc`, `coverage/`, `.coverage`, `htmlcov/`, `*.sqlite*`).
- **Kötelező javítás:**
  1. Cserélni a 16–19. sorokat erre:
     ```gitignore
     **/.obsidian/workspace*.json
     **/.obsidian/cache
     ```
  2. Hozzáadni: `**/data/raw/`, `credentials.json`, `*service-account*.json`, `*.secret`, `.npmrc`, `.pypirc`, `coverage/`, `.coverage`, `htmlcov/`, `*.db`, `*.sqlite*`.
  3. Újra igazolni: `git check-ignore -v docs/vault/.obsidian/workspace.json docs/vault/.obsidian/cache` adjon találatot a commit előtt.

---

### [HIGH] HIGH-01 — Hiányos és kétértelmű 3D CoM, súrlódási és Grasp fizikai modell (`hardware-and-sensor-notes.md`)

- **Érintett fájlok:** `docs/vault/04-Research-and-Discovery/hardware-and-sensor-notes.md` (21–25. sor), `SPEC.md` (7–10., 73–75., 81. sor)
- **Probléma:**
  1. **Hiányzó normálerő-skálázás és előjel-konvenció:** A jegyzet csak annyit ír, hogy $\Delta x(\theta) = z_{cm}\tan(\theta)$, de nem rögzíti, hogy billentéskor a mérőcellák normális irányú összegterhelése $\sum F_{n,i}(\theta) = M g \cos(\theta)$, így a vetített súlypont $x_{\text{app}}(\theta) = \frac{\sum x_i F_{n,i}}{\sum F_{n,i}}$. Ha egy Spiral 1 builder $Mg$-vel oszt $\sum F_{n,i}$ helyett, $\tan(\theta)$ helyett $\sin(\theta)$ jelenik meg — ez $\theta = 40^\circ$-nál **23% szisztematikus hibát** okoz ($\cos 40^\circ \approx 0.766$). A billentési tengely (X vagy Y) és a jobbsodrású előjel-konvenció szintén nincs definiálva.
  2. **Hiányzó $z = 0$ referenciasík és asztalvastagság ($z_{\text{offset}}$):** Nincs rögzítve, hogy $z = 0$ az asztallap teteje vagy a mérőcellák erőmérési síkja-e. A tényleges billentési erőkar $(z_{cm} + z_{\text{offset}})$, aminek elhagyása $5\text{--}15\text{ mm}$ állandó torzítást okoz. Emellett szögfüggő üres-asztal tára $F_{\text{tare},i}(\theta)$ is szükséges, mert az asztallap saját tömege is eltolódik $\theta > 0^\circ$-nál.
  3. **Megcsúszási korlát CoM mérés közben:** Ha a CoM billentés eléri a $\theta_{\text{slip}} = \arctan(\mu_s)$ szöget, a tárgy elcsúszik, és a $\Delta x(\theta)$ regresszió tönkremegy. Nincs rögzítve a biztonságos CoM billentési tartomány (pl. $0^\circ\text{--}15^\circ$ vagy slip-detekciós vágás).
  4. **Aluldefiniált Flip-and-Stitch $180^\circ$-os transzformáció:** Megfordításhoz szükséges a tárgy $H$ magassága ($z' = H - z_{cm}$), a forgatási tengely ($x' = -x$ vagy $y' = -y$), és a kézi visszahelyezésből fakadó $(dx, dy)$ eltolás kezelése.
  5. **Teljesen hiányzó súrlódási és Grasp egyenletek + 40°-os szilikon plafon:** A `SPEC.md` előírja a $\mu_s, \mu_k$ mérést (`FrictionLab.tsx`) és a Force-Closure 2-ujjas fogáspont-szintézist (`grasp_synthesis.py`), de a jegyzetben egyetlen képlet sincs rájuk ($\mu_s = \tan\theta_{\text{slip}}$, $\mu_k = \tan\theta - \frac{a}{g\cos\theta}$, súrlódási kúp $\alpha = \arctan\mu_s$, antipodális és CoM-nyomaték feltétel). Ráadásul a hardver max. billentése $40^\circ$ ($\tan 40^\circ \approx 0.839$), míg a szilikon robotujj-betét valós $\mu_s$ értéke gyakran $0.8\text{--}1.5$ — tehát **a szilikon betéten sok tárgy egyáltalán nem fog megcsúszni $40^\circ$-on sem!**
- **Kötelező javítás:**
  - Spiral 1 Stage A-ban kiegészíteni a [[hardware-and-sensor-notes]] dokumentumot: (a) egzakt Z-up tárgy-koordináta-rendszer, billentési tengely és előjel-konvenció, (b) explicit $x_{\text{app}}(\theta)$, $z_{\text{offset}}$ és $F_{\text{tare},i}(\theta)$ képletek, (c) Flip-and-Stitch paraméterek, (d) $\mu_s, \mu_k$ és 2-ujjas Force-Closure egyenletek, valamint (e) a $\theta_{\max} = 40^\circ$ cenzorált („nem csúszott meg $\Rightarrow \mu_s > 0.84$”) eset explicit kezelése a backendben és a `FrictionLab.tsx`-ben.

---

### [HIGH] HIGH-02 — Mágneses dipólus-lokalizáció koordináta- és modell-kétértelműségei (`hardware-and-sensor-notes.md`)

- **Érintett fájlok:** `docs/vault/04-Research-and-Discovery/hardware-and-sensor-notes.md` (27–31. sor), `SPEC.md` (9., 30–31., 74. sor)
- **Probléma:**
  1. **Labor- vs. tárgy-koordináta-rendszer forgatása hiányzik:** A `SPEC.md` szerint az asztal forog $\phi$ szöggel, a magnetométer pedig fix Z-sínen áll. A háttérmező-kivonás ($\Delta\mathbf{B}_{\text{lab}} = \mathbf{B}_{\text{mért}} - \mathbf{B}_{\text{háttér}}$) a **labor-rendszerben** érvényes, utána viszont a vektorokat $R_z(-\phi)$-vel be kell forgatni a **tárgy-rendszerbe**, mielőtt a statikus dipólus-egyenletet illesztjük. Enélkül a `mock_hardware.py` és `magnetic_xray.py` ellentétes konvenciót valósíthat meg.
  2. **Permanens vs. indukált dipólus keverése:** A `SPEC.md` „rejtett ferromágneses objektumokról” beszél. A 6 paraméteres statikus $\mathbf{m} = (m_x, m_y, m_z)$ modell csak **permanens/remanens dipólusra** egzakt (a tárggyal együtt forog). Lágy ferromágneses fémnél az indukált $\mathbf{m}$ a Föld mágneses terével párhuzamosan a labor-rendszerben maradna fix.
  3. **Mértékegység, szingularitás és lokális minimumok:** Nincs rögzítve az egységrendszer (SI: `m`, `T`, `A·m²` vs. `mm`, `µT`), a `bounds` szingularitás-védelme ($\sqrt{x_0^2+y_0^2} \le R_{\text{obj}} < R_s$, hogy $|\mathbf{r}| > 0$ mindig teljesüljön), az `x_scale='jac'` skálázás, a hotspot-alapú kezdeti becslés, sem az **1 domináns dipólus (V1 korlát)** (pl. gamer egér több mágneses forrásánál egy 1-dipólusos fit fals köztes pontra konvergál).
- **Kötelező javítás:**
  - Rögzíteni a [[hardware-and-sensor-notes]]-ban: SI belső számítás (`m`, `T`, `A·m²`), explicit labor $\to$ tárgy $R_z(-\phi)$ transzformáció, V1 modell-feltételezés (`single dominant remanent dipole`), kötelező `bounds` szigorúan $R_s$-en belül, `x_scale='jac'` és csúcs-anomália alapú `p0` inicializáció.

---

### [HIGH] HIGH-03 — Protokoll-kiskapuk, amelyek kisiklathatják a Spiral 1 párhuzamos Stage B végrehajtást

- **Érintett fájlok:** `AGENT_PROTOCOL.md`, `docs/vault/05-Prompt-Library/prompt-looping-template.md`, `SPEC.md` (4. fejezet)
- **Probléma:**
  1. **Hiányzik a Stage A „Shared Contract & Coordinate Freeze”:** A [[prompt-looping-template]] nem kér fagyasztott közös interfész-szerződést (REST/WebSocket JSON sémák, mezőnevek, SI/mm/deg egységek) és koordináta-transzformációt (**Backend/URDF/MJCF = Z-up** vs. **Frontend Three.js/Rapier.js = Y-up**). Ha a backend és frontend Stage B builderek párhuzamosan indulnak enélkül, a 3D viewportban $90^\circ$-kal elforgatva vagy rossz méretarányban jelenik meg a CoM, a dipólus és a grasp.
  2. **Hiányzó szintetikus 3D geometria-forrás Spiral 1-ben:** A `SPEC.md` 4. fejezete a `mesh/CoACD` modult későbbi Spiralba tolja, mégis Spiral 1-ben a `grasp_synthesis.py` és a `TwinViewport.tsx` 3D mesht igényel (Trükk-kocka, Gamer egér). Nincs definiálva, hogy Spiral 1-ben milyen közös szintetikus geometria-leírót (pl. parametrikus doboz/ellipszoid mesh JSON vagy `.glb` a `data/synthetic/` alatt) használnak.
  3. **Nincs szabályozva a közös glue-fájlok tulajdonlása, a Stage D utáni javító kör és a Coordinator Closeout:** Az `AGENT_PROTOCOL.md` tiltja Stage C-nek és D-nek a kódjavítást, és előírja a Vault-fájlok MOC-ba bekötését, de nem rögzíti a **Stage B-fix $\to$ Stage C re-verify $\to$ Coordinator Closeout** (MOC + Dev-Log frissítés + záró link/secret check $\to$ Git commit) sorrendet, sem azt, ki módosíthatja a közös `pyproject.toml`/`package.json`/`schemas.py` fájlokat.
- **Kötelező javítás:**
  - A [[prompt-looping-template]] kiegészítése `Shared Contracts, Units & Coordinate System` és `Synthetic Geometry Contract` blokkal.
  - Az `AGENT_PROTOCOL.md` 1. fejezetének kiegészítése a `Post-Review Fix (Stage B-fix)` és `Coordinator Closeout` lépéssel, valamint a közös séma/manifest fájlok Stage A-beli kijelölésével.

---

### [MEDIUM] MED-01 — ESP32-S3-DevKitC-1 v1.1 `GPIO 38` hardverütközés és hiányzó villamos megjegyzések

- **Érintett fájlok:** `SPEC.md` (38–48. sor), `docs/vault/04-Research-and-Discovery/hardware-and-sensor-notes.md` (12–19. sor)
- **Probléma:**
  - Mindkét dokumentum a `GPIO 38`-at jelöli ki a **Stepper 3 (Z-sín) STEP** lábának. Az **ESP32-S3-DevKitC-1 v1.1** (a jelenlegi 8MB PSRAM revízió) lapon a `GPIO 38` gyárilag a beépített WS2812 RGB LED-re van kötve — nagyfrekvenciás STEP impulzusokkal ütközik/villogtatja a LED-et és terheli a lábat.
  - Emellett nincs rögzítve, hogy a TMC2209 standalone (fix microstep jumper) vagy UART módban fut-e, illetve hogy a tipikus 5V-os HX711 breakout modulok `DOUT` kimenete 3.3V-os szintillesztést (vagy külön `VDD=3.3V` bemenetes HX711-et) igényel az ESP32-S3 károsodásának elkerüléséhez.
- **Kötelező javítás:**
  - Stepper 3 `STEP` áthelyezése konfliktusmentes GPIO-ra (pl. `GPIO 7` vagy `GPIO 41`), és a TMC2209 microstep-mód + HX711 3.3V logikai szint rögzítése mind a `SPEC.md`-ben, mind a [[hardware-and-sensor-notes]]-ban.

---

### [MEDIUM] MED-02 — Struktúra-, `.env.example`- és sablon-inkonzisztenciák

- **Érintett fájlok:** `SPEC.md` (4. fejezet), `.env.example`, `docs/vault/05-Prompt-Library/subagent-brief-template.md`, `AGENT_PROTOCOL.md` (4. pont)
- **Probléma:**
  1. `AGENTS.md` (4. pont) hivatkozik a `data/synthetic/` mappára, de a `SPEC.md` 4. fejezetének monorepo fájából hiányzik a `data/synthetic/` és a `tests/` (`backend/tests/`) mappa.
  2. `.env.example` nem tartalmazza a Spiral 1-ben szükséges frontend/CORS változókat (`VITE_API_BASE_URL`, `VITE_WS_URL`, `TWINFORGE_CORS_ORIGINS`).
  3. A [[subagent-brief-template]] Read-Before-Act listája kihagyja a `SPEC.md`-t és a `private/` státuszfájlt (eltérve az `AGENTS.md` 1. pontjától).
  4. Az `AGENT_PROTOCOL.md` 4. pontja nem ír elő automatizált secret-regex ellenőrzést (pl. `AIza`, `sk-`, `ghp_`, `BEGIN PRIVATE KEY`) a Stage C gate részeként.
- **Kötelező javítás:**
  - `SPEC.md` könyvtárfa kiegészítése `data/synthetic/` és `backend/tests/` mappákkal; `.env.example` bővítése Vite + CORS változókkal; [[subagent-brief-template]] szinkronizálása az `AGENTS.md`-vel; secret-regex ellenőrzés felvétele az `AGENT_PROTOCOL.md` 4. pontjába.

---

### [LOW] LOW-01 — Átmeneti zárási állapot és apró AC-1 szintaxis-eltérés

- **Érintett fájlok:** `docs/vault/02-Dev-Log/2026-12-19-devlog.md`, `docs/vault/00-MOC-Project-Hub.md`, `docs/specs/spiral-0-bootstrap.md`
- **Probléma:**
  - A [[2026-12-19-devlog]] Stage C és Stage D szekciói még `"Folyamatban"` állapotúak, a [[00-MOC-Project-Hub]] 03-as szekciója még nem linkeli a review riportokat (ez a párhuzamos futtatás miatt természetes, de a commit előtt kötelező lezárni).
  - A `docs/specs/spiral-0-bootstrap.md` AC-1 pontja `.env*`-ot említ, míg az `AGENT_PROTOCOL.md` és a `.gitignore` pontosabb `.env` + `.env.*` mintát használ.
- **Kötelező javítás:**
  - A Spiral 0 Coordinator Closeout során a MOC és a Dev-Log frissítése a végleges Stage C/D linkekkel és döntésekkel, valamint az AC-1 szövegének pontosítása (`.env`, `.env.*`).
