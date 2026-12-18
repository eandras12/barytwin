---
title: "Hardver, Szenzor és Fizikai Modell Jegyzetek"
status: active
last_updated: 2026-12-19
tags: [twinforge, hardware, esp32-s3, sensors, physics]
---

# Hardver, Szenzor és Fizikai Modell Jegyzetek

Vissza: [[00-MOC-Project-Hub]] | Architektúra: [[architecture-overview]]

## 1. Biztonságos ESP32-S3 GPIO Összefoglaló
Kerülendő pinek: Strapping (`0, 3, 45, 46`), Natív USB (`19, 20`), Octal PSRAM/Flash (`26–37`).
- **I2C 0 (LSM6DSO IMU):** SDA `8`, SCL `9`
- **I2C 1 (MMC5983MA Magnetométer):** SDA `10`, SCL `11`
- **3× HX711:** Közös SCK `12`, DOUT `13, 14, 15`
- **Stepperek (TMC2209):** Forgatás (`16/17`), Billentés (`18/21`), Z-sín (`38/39`), Közös ENABLE `40`
- **Endstopok:** Billentés Home `4`, Z-sín Home `5`
- **WS2812B LED:** `6`

## 2. 3D Tömegközéppont (CoM) & Súrlódási Modell (SI egységrendszer, Z-up)
- **Koordinátarendszer (Backend / Fizika):** Jobbsodrású **Z-up** (méterben, kg-ban, rad-ban). A frontend Three.js / Rapier.js **Y-up** rendszerébe való átalakítás az API-határon történik: $(x_{\text{three}}, y_{\text{three}}, z_{\text{three}}) = (x, z, -y)$.
- **3× HX711 mérőcella:** $R$ sugarú körön, $120^\circ$-onként elhelyezve ($\phi_i \in \{0^\circ, 120^\circ, 240^\circ\}$), az asztal normál irányú reakcióerejét ($F_{n,i}$) mérik, szögfüggő üres-asztal tára kivonása után.
- **Tömeg & síkbeli CoM ($\theta = 0^\circ$):** $M = \frac{1}{g}\sum_{i=1}^3 F_{n,i}$, $(x_{cm}, y_{cm}) = \frac{\sum F_{n,i} \mathbf{p}_i}{\sum F_{n,i}}$.
- **Billentett mérés ($\theta > 0^\circ$, $+Y$ tengely körüli billentés, tehát $+X$ lefelé billen):**
  - A normálerők összege $\sum F_{n,i}(\theta) = M g \cos\theta$ (a $\cos\theta$ skálázás kötelező, enélkül $40^\circ$-on ~23% hiba keletkezik).
  - A vetített $x$-irányú súlypont eltolódása: $x_{\text{proj}}(\theta) = x_{cm} + (z_{cm} + z_{\text{offset}})\tan\theta$, ahol $z_{\text{offset}}$ az asztallap és a mérőcella-sík közötti távolság. Lineáris regresszióval $\tan\theta$ függvényében adódik $z_{cm}$.
- **Flip-and-Stitch kereszt-validáció:** A tárgyat $180^\circ$-kal az $X$ tengely körül megfordítva (ismert $H$ befoglaló magassággal) a várt átfordított súlypont $(x_{cm}, -y_{cm}, H - z_{cm})$, amiből a 3D Euklideszi eltérés mm-ben ellenőrizhető.
- **Lejtős súrlódásmérés ($0^\circ \to 40^\circ$):**
  - Statikus súrlódás: $\mu_s = \tan\theta_{\text{slip}}$. *(Figyelem: $40^\circ$ max. dőlésnél a mérhető plafon $\mu_s \le \tan 40^\circ \approx 0.839$; nagy tapadású szilikon esetén a tárgy borulhat vagy nem csúszik meg — ezt a rendszer `no_slip_or_tip_over` flaggel jelzi.)*
  - Dinamikus súrlódás: adott $\theta > \theta_{\text{slip}}$ szögön mért $a$ gyorsulásból $\mu_k = \tan\theta - \frac{a}{g\cos\theta}$.
- **Force-Closure 2-ujjas robot-fogáspont szintézis:** Két ellentétes felületi pont ($\mathbf{c}_1, \mathbf{c}_2$) normálvektoraival ($\mathbf{n}_1, \mathbf{n}_2$) és szilikon $\mu_s$-sel akkor teljesít 2D/3D Coulomb súrlódási kúp (Force-Closure) feltételt, ha a két pontot összekötő egyenes mindkét érintkezési pontban a $\alpha = \arctan(\mu_s)$ félnyílásszögű súrlódási kúpon belül esik, és a fogási tengely minimális nyomatékkarral ($d_{\perp}$) halad el a CoM mellett.

## 3. Hengeres Mágneses Anomália + Dipólus-lokalizáció (SI egységek)
- **Mintavételezés & Kerettranszformáció:** A labor-koordinátarendszerben (fix Z-sínen, $R_s$ sugáron) mért vektorból először kivonjuk a szög/magasság-függő háttérteret ($\Delta \mathbf{B}_{\text{lab}} = \mathbf{B}_{\text{mért}} - \mathbf{B}_{\text{tára}}$), majd a tárgy koordinátarendszerébe forgatjuk: $\Delta \mathbf{B}_{\text{body}} = R_z(-\phi)\,\Delta \mathbf{B}_{\text{lab}}$.
- **V1 modell (1 remanens/permanens mágneses dipólus):** $\mathbf{r} = \mathbf{p}_{\text{szenzor,body}} - \mathbf{p}_0$ vektorra (méter, Tesla, $\mu_0 / 4\pi = 10^{-7}\text{ T}\cdot\text{m/A}$):
  $$\mathbf{B}(\mathbf{r}) = \frac{\mu_0}{4\pi} \left( \frac{3(\mathbf{m}\cdot\mathbf{r})\mathbf{r}}{|\mathbf{r}|^5} - \frac{\mathbf{m}}{|\mathbf{r}|^3} \right)$$
- **Inverzió:** `scipy.optimize.least_squares` (`method='trf'`, `x_scale='jac'`), szingularitás-védett korlátokkal ($|\mathbf{p}_0|_{xy} < 0.85 R_s$), a maximális $|\Delta \mathbf{B}|$ anomália-hotspotból inicializálva. Kimenet: becsült $(x_0, y_0, z_0)$, dipólusmomentum $(m_x, m_y, m_z)$, $R^2$ / RMSE illesztési minőség.
- **ESP32-S3 hardver megjegyzés (MED-01):** `GPIO 38` egyes DevKitC-1 v1.1 paneleken a beépített WS2812 RGB LED-del osztozhat (V2 hardver-revízióban szabad `GPIO 41/42`-re mozgatható), a HX711 pedig 3.3V-os táplálással vagy szintillesztővel illesztendő.
