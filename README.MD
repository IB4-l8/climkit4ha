# Climkit (Local & Cloud) pour Home Assistant

Intégration personnalisée (compatible HACS) permettant de connecter Home Assistant **2024.9.0+** aux compteurs d'énergie et d'eau Climkit selon **deux modes indépendants**, utilisables seuls ou en parallèle :

1. **Mode Local (Gateway HTTP/JSON)** : interrogation directe de votre passerelle Climkit sur le réseau local (`http://<IP-PASSERELLE>:8080/api/v1/meter/{meter_type}/{meter_ad}/` ou en repli `/api/v1/meter/{meter_ad}/`).
2. **Mode Cloud (API officielle Climkit)** : interrogation de l'API développeur `https://api.climkit.io/api/v1` avec authentification Bearer JWT (jeton mis en cache 15 minutes et limitation automatique à 1 req/s).

Vous pouvez configurer **plusieurs instances indépendantes** dans Home Assistant (par exemple une passerelle locale et un ou plusieurs sites Cloud simultanément).

---

## Sécurité, lecture seule et conformité nLPD

- **Lecture seule uniquement** : l'intégration ne modifie aucune donnée sur la passerelle ni dans le Cloud. En mode Cloud, les requêtes `POST` sont utilisées uniquement pour l'authentification (`/auth`) et la lecture des séries temporelles officielles Climkit (`/site_data`, `/meter_data_raw`, `/meter_data`).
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
| **Hôte ou adresse IP locale** | Nom d'hôte (ex. `ckt-<votre-gateway-id>.local`), IP locale ou URL complète (`http://192.168.1.50:8080`) | — |
| **Port HTTP** | Port d'écoute de la passerelle (modifiable, ex. si proxy inverse) | `8080` |
| **Modèle d'URL de l'endpoint** | Chemin avec variables `{meter_type}`, `{meter_ad}` ou `{prim_ad}` | `/api/v1/meter/{meter_type}/{meter_ad}/` |
| **Intervalle d'interrogation** | Fréquence de rafraîchissement en secondes (10 à 3600 s) | `60` |
| **Plage d'adresses de bus** | Bornes de recherche lors de la découverte initiale | `1` à `25` |

Si aucun compteur n'est détecté sur `/api/v1/meter/{meter_type}/{meter_ad}/` mais que la passerelle répond, l'intégration tente automatiquement un repli sur `/api/v1/meter/{meter_ad}/` (valeurs instantanées des compteurs électriques). Les réponses marquées `{"valid": false}` ou sans mesure numérique reconnue sont ignorées.

À l'étape suivante, cochez explicitement les compteurs découverts à ajouter. Seuls les compteurs sélectionnés sont ensuite interrogés lors des mises à jour périodiques.

### 2. API Cloud Climkit (`cloud`)

Interroge l'API développeur officielle `https://api.climkit.io/api/v1` avec :
- **Mise en cache du jeton JWT** (durée de validité 15 minutes, renouvellement automatique sur expiration ou HTTP 401).
- **Limitation de débit intégrée** (au moins `1,05 s` entre chaque requête pour respecter la limite de `1 req/s` de Climkit, avec retry automatique sur HTTP 429).
- **Identifiants API dédiés** : l'API Cloud nécessite des identifiants développeur distincts du portail web Climkit, à demander auprès du propriétaire de l'installation et de Climkit SA (`service@climkit.io`).

| Paramètre | Description | Valeur par défaut |
| :--- | :--- | :--- |
| **Nom d'utilisateur API** | Identifiant API développeur Climkit | — |
| **Mot de passe API** | Mot de passe API développeur Climkit | — |
| **Identifiant ou référence du site (`site_id`)** | **Optionnel.** Laissez vide pour lister automatiquement vos sites autorisés via `GET /all_installations`, ou saisissez un `site_id` / `site_ref`. | — |
| **Intervalle d'interrogation** | Fréquence de rafraîchissement en secondes (60 à 3600 s) | `900` (15 min) |

Endpoints interrogés par le mode Cloud :
- `POST /auth` : obtention du JWT (`access_token`, `valid_until`).
- `GET /all_installations` : liste des sites autorisés (découverte ou résolution d'une `site_ref`).
- `GET /installation_infos/<site_id>` : métadonnées du site (mises en cache).
- `GET /meter_info/<site_id>` : liste et type des compteurs du site (compatibilité `id`, `_id`, `$oid`).
- `POST /site_data/<site_id>/electricity` : bilans énergétiques validés du site (`conso_total`, `prod_total`, `from_ext`, `to_ext`, `self`).
- `POST /meter_data_raw/<site_id>/<meter_id>` : index bruts pour les compteurs physiques (`en_im`, `en_ex`, `heat_energy_kwh`, `vol_m3`).
- `POST /meter_data/<site_id>/<meter_id>` : consommation validée (`total`) pour les compteurs virtuels (`is_rule_meter`) ou en repli.

À l'étape finale, cochez explicitement les compteurs du site à exposer dans Home Assistant.

---

## Capteurs exposés

### Mode Local

Les entités sont créées dynamiquement selon les clés présentes dans la réponse JSON de chaque compteur sélectionné (et marquées indisponibles si la passerelle renvoie `"valid": false`) :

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

- **Capteurs globaux du site** (issu de `POST /site_data/<site_id>/electricity`, fréquence annuelle `Y`) :
  - `total_consumption` (`conso_total`) : consommation totale du site, `kWh`, `energy` (`total_increasing`).
  - `prod_total` : production solaire PV, `kWh`, `energy` (`total_increasing`) *(si présent)*.
  - `from_ext` : énergie importée du réseau, `kWh`, `energy` (`total_increasing`) *(si présent)*.
  - `to_ext` : énergie exportée vers le réseau, `kWh`, `energy` (`total_increasing`) *(si présent)*.
  - `self` : autoconsommation, `kWh`, `energy` (`total_increasing`) *(si présent)*.
- **Compteurs sélectionnés** (index bruts via `/meter_data_raw` pour les compteurs physiques, ou valeur validée `total` via `/meter_data` pour les compteurs virtuels `is_rule_meter` / en repli) :
  - `electricity`, `heating`, `cooling` : `kWh`, `energy` (`total_increasing`).
  - `hot_water`, `cold_water` : `m³`, `water` (`total_increasing`).
