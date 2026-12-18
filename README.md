# S05 — Jumeau numérique intelligent d'un four industriel

**Sujet 7 · Groupe G3 · poste `four` · ESP32 / MQTT / Node-RED / Jumeau 3D · Version `v1.0`**

Ce dépôt contient l'ensemble du code et de la documentation technique du projet IoT 2ACI Industriel (S05 — Sujet 7 : « Jumeau numérique d'un four industriel »). Le système mesure trois grandeurs (`temp`, `hum`, `porte`), publie les trames JSON sur MQTT, surveille les seuils et l'interverrouillage dans Node-RED, visualise le poste en 3D temps réel, confirme les commandes `START`/`STOP` et historise les mesures en CSV.

## Équipe — Groupe G3

| Rôle | Membre | Brique principale |
|---|---|---|
| Chef de projet / intégrateur | **Abdasamad** | Coordination, intégration bout en bout, dépôt GitHub `v1.0`, recette E1–E8 |
| Responsable nœud & capteurs | **Youssef** | Firmware ESP32 (`noeud_jumeau_g3.ino`), simulateur Python, câblage |
| Responsable réseau & MQTT | **Reda** | Broker, contrat de topics, LWT, commandes/ACK, tests `tests_s05.py` |
| Responsable traitement Node-RED | **Merym** | Flux Node-RED (`flux_s05_four_g3.json`), alertes métier, sécurité, CSV |
| Responsable jumeau numérique 3D | **Abdlehadi** | Interface opérateur Three.js (`jumeau_3d/index.html`, `twin.js`) |

## Arborescence du dépôt

```text
iot-indus-g3-sujet7/
├── README.md                              # Documentation complète (ce fichier)
├── START_HERE.txt                         # Guide de démarrage rapide
├── requirements.txt                       # Dépendances Python (paho-mqtt)
├── tests_s05.py                           # Script de tests MQTT (commande, latence, journal, injection)
├── noeud/
│   ├── noeud_jumeau_g3/
│   │   └── noeud_jumeau_g3.ino            # Firmware ESP32 (MAX6675 + DHT22 + porte + LED + LWT)
│   ├── esp32_simule.py                    # Simulateur logiciel ESP32 (TCP 1883 ou --ws WSS 8884)
│   ├── schema_cablage_s05.png             # Schéma de câblage S05 (PNG)
│   └── schema_cablage_s05.svg             # Schéma de câblage S05 (SVG)
├── nodered/
│   └── flux_s05_four_g3.json              # Flux Node-RED exporté (validation, alertes, STOP, CSV)
├── jumeau_3d/
│   ├── index.html                         # Interface opérateur du jumeau 3D
│   ├── twin.js                            # Logique MQTT WSS & scène Three.js
│   └── lib/README.txt                     # Note sur les bibliothèques locales facultatives
└── docs/
    ├── Notice_S05_Sujet7_four.md          # Notice technique S05
    ├── VALIDATION_S05.md                  # Contrôle technique et points de validation
    └── reference_S04/                     # Archive historique du TP S04
```

> **Limite matérielle essentielle :** le DHT22 ne peut pas mesurer 230 °C (sa plage de température est limitée). Le montage utilise donc une sonde thermocouple type K avec un module MAX6675 pour la température du four. Le DHT22 est conservé uniquement pour l'humidité. Sans ce matériel, utiliser le simulateur logiciel fourni.

> **Sécurité :** START/STOP met à jour un état logique de démonstration et une LED d'état GPIO2. Ce code ne commande pas une résistance chauffante, un contacteur de puissance ou un vrai brûleur. Ne raccordez aucun appareil de chauffage à un GPIO ESP32.

## 1. Correspondance avec les exigences S05

| Exigence | Réalisation dans ce dossier | Fichier / preuve |
|---|---|---|
| E1 — 3 grandeurs dont une propre au poste | température du four, humidité, porte ouverte/fermée | firmware, simulateur, topics `/temp`, `/hum`, `/porte` |
| E2 — Trame JSON du module | `groupe`, `grandeur`, `valeur`, `unite`, `ts_ms`, `seq` | firmware et simulateur |
| E3 — Topics normalisés | `mundiapolis/2aci/indus/g3/four/...` | firmware, page 3D, Node-RED |
| E4 — online/offline + testament | `/etat` retenu et LWT `offline` | firmware, simulateur |
| E5 — 2 alertes métier | surchauffe > 230 °C et porte ouverte pendant la cuisson ; publication sur `/alerte/temp` et `/alerte/porte` | flux Node-RED |
| E6 — supervision | jumeau numérique 3D du four | `jumeau_3d/index.html`, `twin.js` |
| E7 — commande et retour confirmé | `/cmd` START/STOP ; confirmation `/marche` et détail `/cmd/ack` | firmware, simulateur, jumeau 3D |
| E8 — historisation ≥ 10 min | Node-RED ajoute chaque mesure validée à `historique_four_s05.csv` | `nodered/flux_s05_four_g3.json` |

Le journal CSV généré doit être réellement enregistré pendant au moins 10 minutes pendant les essais. Le fichier n'est pas prérempli avec des mesures fictives.

## 2. Architecture cible

1. **Perception :** thermocouple K + MAX6675 pour la température, DHT22 pour l'humidité, contact magnétique pour la porte.
2. **Nœud :** ESP32 ou simulateur Python ; trames JSON horodatées avec numéro de séquence.
3. **Réseau :** broker MQTT, racine de topics normalisée.
4. **Traitement :** Node-RED valide les trames, détecte les seuils, publie les alertes, demande un arrêt de sécurité et écrit les lignes CSV.
5. **Application :** jumeau 3D avec mesures, état du four, état de porte, alertes et boutons de commande.

## 3. Câblage proposé

Voir `noeud/schema_cablage_s05.png` ou `noeud/schema_cablage_s05.svg`.

| Élément | ESP32 | Fonction |
|---|---|---|
| MAX6675 SCK | GPIO18 | horloge de lecture thermocouple |
| MAX6675 CS | GPIO5 | sélection du module |
| MAX6675 SO | GPIO19 | donnée du convertisseur |
| MAX6675 VCC / GND | 3V3 / GND | alimentation du module compatible 3,3 V |
| DHT22 DATA | GPIO4 | humidité ambiante |
| Contact de porte | GPIO21 et GND | entrée `INPUT_PULLUP` |
| LED + résistance 220 Ω | GPIO2 et GND | état logique de marche |

Avec `INPUT_PULLUP`, contact fermé = niveau bas = porte fermée (`porte=0`), contact ouvert = niveau haut = porte ouverte (`porte=1`). Vérifier le fonctionnement du contact avec un multimètre avant la démonstration. Relier toutes les masses. Débrancher l'USB avant tout câblage. Vérifier la compatibilité électrique du module MAX6675 avec les niveaux 3,3 V de l'ESP32.

## 4. Contrat MQTT S05

Racine de l'exemple :

```text
mundiapolis/2aci/indus/g3/four
```

| Topic | Sens | Payload / utilisation |
|---|---|---|
| `/temp` | ESP32 → supervision | JSON température en °C, plage MAX6675 0–1024 °C |
| `/hum` | ESP32 → supervision | JSON humidité en %, plage 0–100 |
| `/porte` | ESP32 → supervision | JSON booléen numérique : 0 fermée, 1 ouverte ; unité `bool` |
| `/etat` | ESP32 → supervision | `online` / `offline`, retenu ; testament MQTT |
| `/marche` | ESP32 → supervision | `ON` / `OFF`, retenu ; confirmation de l'état du four |
| `/cmd` | supervision → ESP32 | `START` / `STOP` ; `FREEZE` / `RUN` pour les essais de fraîcheur |
| `/cmd/ack` | ESP32 → supervision | JSON avec commande, accepté/refusé, état et raison |
| `/alerte/temp` | Node-RED → supervision | `ALERTE` lorsque T > 230 °C, `RETOUR_NORMAL` quand T ≤ 230 °C |
| `/alerte/porte` | Node-RED → supervision | `ALERTE` si porte ouverte en cuisson ; retour normal après fermeture |
| `/ping`, `/pong` | test de latence | jeton renvoyé à l'identique |

Exemple de trame température :

```json
{"groupe":"G3","grandeur":"temp","valeur":231.25,"unite":"C","ts_ms":12000,"seq":6}
```

Exemple de trame porte :

```json
{"groupe":"G3","grandeur":"porte","valeur":1,"unite":"bool","ts_ms":12000,"seq":6}
```

Les trames de mesure utilisent le même contrat JSON. `seq` augmente à chaque cycle d'acquisition. Les mesures ne sont pas retenues ; les états `/etat` et `/marche` le sont.

## 5. Règles d'alerte et interverrouillage

- **Surchauffe :** température strictement supérieure à 230 °C. Node-RED publie une alerte sur `/alerte/temp`. Le retour à la normale est publié lorsque la température revient à 230 °C ou moins.
- **Porte :** la porte ouverte vaut 1. Si le four est en marche (`/marche = ON`) au moment où la porte s'ouvre, Node-RED publie une alerte sur `/alerte/porte`. L'alerte reste mémorisée jusqu'à la fermeture de la porte.
- **Arrêt de sécurité :** le firmware possède un interverrouillage local qui arrête l'état logique du four si la porte s'ouvre pendant la marche ou si la température dépasse 230 °C. Node-RED publie également `STOP` comme deuxième niveau de sécurité.
- **Démarrage refusé :** `START` est refusé si la porte est ouverte ou si la température est déjà supérieure à 230 °C. Le refus est expliqué dans `/cmd/ack`.

## 6. Démarrage du simulateur

Installer les dépendances :

```bash
python -m pip install -r requirements.txt
```

Lancer le simulateur :

```bash
python noeud/esp32_simule.py --groupe g3 --poste four
```

> Si le port TCP `1883` est bloqué sur le réseau de l'école, ajouter `--ws` pour passer en MQTT over WebSocket TLS (port `8884`) :
> `python noeud/esp32_simule.py --groupe g3 --poste four --ws`

Commandes clavier disponibles dans la fenêtre du simulateur :

```text
t 245             # faire monter la température simulée au-dessus du seuil
t 180             # faire redescendre la température
h 50              # régler la cible d'humidité
porte ouverte     # contact de porte à 1
porte fermee      # contact de porte à 0
start             # test local de START
stop              # test local de STOP
freeze            # suspendre les mesures, mais garder MQTT en ligne
run               # reprendre les mesures
panne temp        # défaut de la sonde thermocouple
panne hum         # défaut DHT22
ok                # effacer les défauts
status            # afficher l'état courant du simulateur
help              # afficher l'aide des commandes
q                 # arrêt propre (publie offline)
```

`START` sur le jumeau ou depuis MQTT ne peut pas être accepté si la porte est ouverte ou la température dépasse 230 °C. Pour tester l'alerte porte « pendant cuisson », démarrer d'abord le four avec la porte fermée puis saisir `porte ouverte`.

Ne pas lancer simultanément le firmware matériel et `esp32_simule.py` sur la même racine MQTT : les deux producteurs mélangeraient leurs mesures.

## 7. Jumeau numérique 3D

Depuis le dossier `jumeau_3d` :

```bash
python -m http.server 8000
```

Ouvrir :

```text
http://localhost:8000/?groupe=g3&poste=four
```

Cliquer sur **Connecter**. La page utilise MQTT over WebSocket TLS sur `wss://broker.hivemq.com:8884/mqtt`.

Le modèle 3D représente le corps du four, la porte articulée, la chambre interne, les résistances décoratives et le voyant d'état. La position de la porte suit `/porte`. Le voyant et l'état de marche suivent `/marche` ; la page ne considère pas une commande comme réussie avant d'avoir reçu le retour d'état.

Les bibliothèques Three.js et MQTT.js sont chargées par CDN. Une connexion Internet est nécessaire, sauf si les bibliothèques locales facultatives du cours sont disponibles dans `jumeau_3d/lib/`.

## 8. Import du flux Node-RED et historisation

1. Installer Node.js LTS puis Node-RED :

   ```bash
   npm install -g node-red
   node-red
   ```

2. Ouvrir `http://127.0.0.1:1880`.
3. Menu ☰ → Import → sélectionner `nodered/flux_s05_four_g3.json`.
4. Vérifier que le broker configuré est `broker.hivemq.com:1883`, puis cliquer sur **Deploy**.
5. Le nœud MQTT IN écoute `mundiapolis/2aci/indus/g3/four/#`.
6. Le nœud Function valide `/temp`, `/hum` et `/porte`, publie les alertes sur `/alerte/temp` et `/alerte/porte`, et envoie `/cmd = STOP` si un risque apparaît pendant la marche.
7. Le nœud File ajoute les lignes dans `historique_four_s05.csv` (répertoire de travail Node-RED ; souvent le répertoire utilisateur `.node-red`).
8. Laisser le producteur et Node-RED actifs pendant **au moins 10 minutes**. Vérifier que le CSV contient un en-tête puis des lignes horodatées pour `temp`, `hum` et `porte`.

Si votre groupe ou le nom du poste change, modifier les deux références dans le flux : le topic du nœud MQTT IN et les constantes `BASE` / `GROUPE` dans le nœud Function. Le sketch, le simulateur, le jumeau 3D et Node-RED doivent employer la même racine.

Le broker HiveMQ public est adapté à la démonstration pédagogique, pas à une installation industrielle : les topics publics ne doivent pas transporter de données confidentielles. Pour une installation réelle, employer un broker privé avec authentification, chiffrement et ACL.

## 9. Campagne de tests

```bash
python tests_s05.py commande START --groupe g3 --poste four
python tests_s05.py commande STOP --groupe g3 --poste four
python tests_s05.py latence --groupe g3 --poste four -n 20
python tests_s05.py journal --groupe g3 --poste four -d 600
python tests_s05.py injection --groupe g3 --poste four
```

| Test | Procédure | Résultat attendu |
|---|---|---|
| Température normale | `t 180` | valeur affichée, aucune alerte surchauffe |
| Surchauffe | `t 245` | `ALERTE` sur `/alerte/temp`, état de marche coupé si le four était ON |
| Porte ouverte pendant cuisson | démarrer, puis `porte ouverte` | alerte `/alerte/porte`, arrêt automatique, porte ouverte en 3D |
| Démarrage refusé | laisser porte ouverte puis `START` | `/cmd/ack` indique `accepte:false`, raison `porte_ouverte` |
| Confirmation commande | START puis STOP porte fermée et température normale | `/marche` confirme ON puis OFF |
| Nœud hors ligne | quitter le simulateur avec `q` ou interrompre brutalement | `/etat` passe à `offline` via LWT |
| Données périmées | `freeze`, attendre plus de 6 s, puis `run` | le jumeau signale les données périmées puis reprend |
| Historisation | garder Node-RED actif 10 min | CSV avec en-tête et lignes de mesures des trois grandeurs |
| Trames invalides | `python tests_s05.py injection ...` | trames rejetées par le flux Node-RED / compteur de refus du jumeau |

## 10. Limites et éléments à valider sur le banc

- Le projet contient le code et les configurations, mais les mesures matérielles, captures réelles et verdicts de tests doivent être collectés pendant l'essai du banc.
- Le MAX6675 exige un thermocouple type K raccordé correctement. Le test à 230 °C doit être fait avec le simulateur ou dans un environnement d'essai adapté, jamais en chauffant une maquette non prévue pour cela.
- Le fonctionnement réel du contact de porte doit être vérifié : l'état électrique doit donner 0 porte fermée et 1 porte ouverte.
- Les bibliothèques locales Three.js/MQTT.js ne sont pas incluses dans le ZIP ; les versions CDN sont utilisées par défaut.
- Les anciens documents du TP S04 sont conservés sous `docs/reference_S04/` uniquement comme référence historique. Ils ne décrivent pas les modifications S05.

