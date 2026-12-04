# Climkit (Local & Cloud) pour Home Assistant

Intégration personnalisée (compatible HACS) permettant de connecter Home Assistant **2024.9.0+** aux compteurs d'énergie et d'eau Climkit selon **deux modes indépendants**, utilisables seuls ou en parallèle :

1. **Mode Local (Gateway HTTP/JSON)** : interrogation directe de votre passerelle Climkit sur le réseau local (`http://<IP-PASSERELLE>:8080/api/v1/meter/{meter_type}/{meter_ad}/`).
2. **Mode Cloud (API officielle Climkit)** : interrogation de l'API `https://api.climkit.io/v1` avec authentification Bearer JWT.

Vous pouvez configurer **plusieurs instances indépendantes** dans Home Assistant (par exemple une passerelle locale et un ou plusieurs sites Cloud simultanément).

---

## Sécurité, lecture seule et conformité nLPD

- **Lecture seule uniquement** : l'intégration n'effectue que des requêtes `GET` pour lire les mesures (et `POST /v1/auth` uniquement pour obtenir le jeton d'accès en mode Cloud).
- **Minimisation des données (nLPD)** : lors de la configuration, **aucun compteur n'est pré-coché par défaut** (`default=[]`). Vous devez sélectionner explicitement les compteurs à importer ; la validation est bloquée si aucun compteur n'est sélectionné.

---

## Installation via HACS

1. Ouvrez **HACS** → **Intégrations** dans Home Assistant.
2. Cliquez sur le menu en haut à droite (**⋮**) puis sur **Dépôts personnalisés** (*Custom repositories*).
3. Ajoutez l'URL de ce dépôt GitHub avec la catégorie **Intégration**.
4. Installez **Climkit (Local & Cloud)** puis redémarrez Home Assistant.

---

## Configuration

Allez dans **Paramètres** → **Appareils et services** → **Ajouter une intégration** et recherchez **Climkit**.

Un menu vous propose de choisir le mode de connexion :

### 1. Passerelle locale sur le réseau (`local`)

Idéal pour des relevés rapides en local sans dépendance au Cloud.

| Paramètre | Description | Valeur par défaut |
| :--- | :--- | :--- |
| **Hôte ou adresse IP locale** | Nom d'hôte (ex. `ckt-<votre-gateway-id>.local`) ou IP locale de la passerelle | — |
| **Port HTTP** | Port d'écoute de la passerelle (modifiable, ex. si proxy inverse) | `8080` |
| **Modèle d'URL de l'endpoint** | Chemin avec variables `{meter_type}` et `{meter_ad}` | `/api/v1/meter/{meter_type}/{meter_ad}/` |
| **Intervalle d'interrogation** | Fréquence de rafraîchissement en secondes (10 à 3600 s) | `60` |
| **Plage d'adresses de bus** | Bornes de recherche lors de la découverte initiale | `1` à `25` |

À l'étape suivante, cochez explicitement les compteurs découverts à ajouter. Seuls les compteurs sélectionnés sont ensuite interrogés lors des mises à jour périodiques.

### 2. API Cloud Climkit (`cloud`)

Permet de récupérer la consommation globale du site ainsi que les compteurs sélectionnés via `https://api.climkit.io/v1`.

| Paramètre | Description | Valeur par défaut |
| :--- | :--- | :--- |
| **Nom d'utilisateur / E-mail** | Identifiant de votre compte Climkit | — |
| **Mot de passe** | Mot de passe du compte Climkit | — |
| **Identifiant du site (`site_id`)** | Identifiant numérique ou alphanumérique du site | — |
| **Intervalle d'interrogation** | Fréquence de rafraîchissement en secondes (60 à 3600 s) | `900` (15 min) |

À l'étape suivante, cochez explicitement les compteurs du site à exposer dans Home Assistant.

---

## Capteurs exposés

### Mode Local

Les entités sont créées dynamiquement selon les clés présentes dans la réponse JSON de chaque compteur sélectionné :

| Type de compteur | Clé JSON | Mesure | Unité | Classe HA |
| :--- | :--- | :--- | :--- | :--- |
| `electricity` | `total_W` | Puissance active totale | `W` | `power` (`measurement`) |
| `electricity` | `en_im` | Énergie importée | `kWh` | `energy` (`total_increasing`) |
| `electricity` | `en_ex` | Énergie exportée | `kWh` | `energy` (`total_increasing`) |
| `electricity` | `L1_a`, `L2_a`, `L3_a` | Courant par phase | `A` | `current` (`measurement`) |
| `heating` | `heat_energy_kwh` | Énergie thermique | `kWh` | `energy` (`total_increasing`) |
| `heating` | `power_kw` | Puissance thermique | `kW` | `power` (`measurement`) |
| `heating` | `flow_temp` | Température de départ | `°C` | `temperature` (`measurement`) |
| `heating` | `diff_temp` | Écart de température | `°C` | `measurement` |
| `heating` | `vol_flow_m3_h` | Débit volumique | `m³/h` | `volume_flow_rate` (`measurement`) |
| `hot_water` / `cold_water` | `vol_m3` | Volume cumulé | `m³` | `water` (`total_increasing`) |

### Mode Cloud

- **Capteur global du site** (`total_consumption`) : `kWh`, `energy` (`total_increasing`).
- **Compteurs sélectionnés** :
  - `electricity` & `heating` : `kWh`, `energy` (`total_increasing`).
  - `hot_water` & `cold_water` : `m³`, `water` (`total_increasing`).
