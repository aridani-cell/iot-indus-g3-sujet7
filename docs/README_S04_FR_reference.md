# S04 — Réalisation complète du jumeau numérique ESP32

**Exemple paramétré : groupe G3 · poste `four` · contrat MQTT v1.1**

Ce dossier contient le firmware ESP32 corrigé, le simulateur ESP32 virtuel, l'outil de campagne de tests, une page 3D de remplacement et le schéma de câblage. Le PDF S04 fourni reste la référence pédagogique. Les essais matériels T1 à T8 doivent être réalisés et mesurés sur le banc ; aucune valeur réelle n'est inventée dans ce dossier.

## 1. Contenu du dossier

- `noeud_jumeau_g3.ino` : firmware ESP32 complété (TODO 0 à 4).
- `esp32_simule.py` : ESP32 virtuel sans carte et sans Wokwi.
- `tests_jumeau.py` : T3 latence, T5/T6 journal, T7 injection, T8 commande confirmée.
- `jumeau_3d/index.html` et `jumeau_3d/twin.js` : jumeau 3D autonome de remplacement (TODO 1 à 5 réalisés).
- `schema_cablage.svg` et `schema_cablage.png` : câblage DHT22 / ESP32 / LED.
- `requirements.txt` : dépendances Python.
- `docs/Rapport_S04_G3_four.docx` et `.pdf` : dossier de réalisation et rapport à compléter avec les mesures observées.

## 2. Configuration à vérifier avant de lancer

L'exemple du TP A1 utilise :

```text
Groupe : G3
Poste  : four
Racine : mundiapolis/2aci/indus/g3/four
GROUPE dans les payloads JSON : G3
Broker MQTT : broker.hivemq.com
ESP32 MQTT : TCP 1883
Page 3D    : WSS wss://broker.hivemq.com:8884/mqtt
Mesure     : toutes les 2 s
Périmé     : après 6 s sans mesure
Keepalive  : 15 s (testament offline après perte de session)
Seuil      : température > 35 °C pendant 3 mesures consécutives
Commande   : non confirmée si aucune valeur /led reçue en 3 s
```

**Si votre groupe/poste est différent**, changez les éléments suivants pour employer exactement la même racine partout :

1. Dans `noeud_jumeau_g3.ino` : `GROUPE`, `GROUPE_ID` et `POSTE_ID`.
2. Dans la ligne de commande Python : `--groupe` et `--poste`.
3. Dans la page Web : champs Groupe et Poste, ou les paramètres de l'URL.

Exemple pour le groupe g3 et le poste four :

```text
http://localhost:8000/?groupe=g3&poste=four&seuil=35
```

Ne changez pas la casse de `GROUPE` dans le JSON : `G3` est en majuscules. Le segment du topic `g3` reste en minuscules.

## 3. Schéma de câblage

Voir `schema_cablage.png` ou `schema_cablage.svg`.

| ESP32 DevKit | Élément | Connexion |
|---|---|---|
| 3V3 | DHT22 VCC | alimentation 3,3 V |
| GPIO4 | DHT22 DATA | signal de mesure |
| GND | DHT22 GND | masse commune |
| GPIO2 | Résistance 220 Ω puis LED | commande de sortie |
| GND | Cathode LED | retour à la masse |
| NC | DHT22 | ne rien connecter |

Pour un DHT22 nu à 4 broches, ajouter une résistance de pull-up de 4,7 à 10 kΩ entre VCC et DATA. Un module DHT22 comporte souvent déjà cette résistance. Une LED intégrée à la carte peut remplacer la LED externe.

**Sécurité S04 :** retirer le câble USB avant de câbler ou décâbler, y compris pour le test T7. Alimenter le capteur en 3,3 V uniquement. Ne jamais appliquer 5 V sur un GPIO. Les injections et commandes se font uniquement sur la racine de votre groupe. La coupure T6 est déclenchée par le professeur pour toute la salle.

## 4. Contrat de données v1.1

### 4.1 Mesures

Une trame est publiée sur `/temp` et une autre sur `/hum`, toutes les deux secondes. Les six clés des mesures valides sont :

```json
{"groupe":"G3","grandeur":"temp","valeur":24.30,"unite":"C","ts_ms":40012,"seq":20}
```

| Clé | Type | Règle |
|---|---|---|
| `groupe` | texte | `G3` en majuscules |
| `grandeur` | texte | `temp` sur `/temp`, `hum` sur `/hum` |
| `valeur` | nombre | température -40 à 80 ; humidité 0 à 100 |
| `unite` | texte | `C` pour température ; `%` pour humidité |
| `ts_ms` | entier | `millis()` au moment de la mesure |
| `seq` | entier | +1 à chaque cycle de mesure |

En cas de défaut du DHT22, le nœud envoie sur `/temp` :

```json
{"groupe":"G3","erreur":"lecture_capteur","seq":21}
```

Une trame invalide est refusée et n'écrase jamais la dernière bonne valeur.

### 4.2 Topics

| Topic | Sens | QoS | Retain | Payload / fonction |
|---|---|---:|---|---|
| `/temp`, `/hum` | ESP32 → jumeau | 0 | non | trames JSON |
| `/etat` | ESP32/broker → jumeau | 1 | oui | `online` / `offline` (testament LWT) |
| `/led` | ESP32 → jumeau | 0 | oui | `ON` / `OFF`, état réel confirmé |
| `/cmd` | jumeau → ESP32 | 1 | non | `ON`, `OFF`, `TOGGLE`, `FREEZE`, `RUN` |
| `/ping` | jumeau → ESP32 | 0 | non | jeton à renvoyer à l'identique |
| `/pong` | ESP32 → jumeau | 0 | non | écho du jeton reçu sur `/ping` |

### 4.3 États et durées

Priorité, du plus grave au moins grave : JUMEAU DÉCONNECTÉ → HORS LIGNE → PÉRIMÉ → DÉFAUT CAPTEUR → ALERTE → EN LIGNE.

- **JUMEAU DÉCONNECTÉ** : le PC n'est plus connecté au broker.
- **HORS LIGNE** : `/etat` vaut `offline` (testament MQTT).
- **PÉRIMÉ** : aucune mesure reçue depuis plus de 6 secondes.
- **DÉFAUT CAPTEUR** : trame rejetée ou `lecture_capteur`.
- **ALERTE** : température supérieure au seuil trois fois de suite.
- **EN LIGNE** : données fraîches et conformes.

`seq` détecte les pertes (par exemple 41 puis 45 = 3 mesures manquantes). Si `seq` repart en arrière après un redémarrage, il faut signaler « ESP32 redémarré » et ne pas compter cela comme une perte.

## 5. TODO complétés

### Firmware ESP32

| TODO | Solution intégrée |
|---|---|
| 0 | configuration `GROUPE`, `GROUPE_ID`, `POSTE_ID`, puis construction de `BASE` |
| 1 | ajout de la sixième clé `seq` dans le JSON publié |
| 2 | abonnement `mqtt.subscribe(tPing, 0)` |
| 3 | si le topic reçu est `/ping`, renvoyer exactement les octets du payload sur `/pong`, puis `return` |
| 4 | appel de `publishLed()` après chaque commande acceptée |

### Page 3D

| TODO | Solution intégrée |
|---|---|
| 1 | abonnement MQTT à `BASE + "/#"`, QoS 1 |
| 2 | analyse JSON par `JSON.parse()` avec traitement des erreurs |
| 3 | vitesse hélice `map(T, 20, 45, 0.5, 9)` rad/s |
| 4 | niveau cuve `clamp(humidité / 100, 0, 1)` |
| 5 | si âge de la dernière mesure > 6000 ms, état `PÉRIMÉ` et arrêt de l'hélice |

La page affiche aussi les refus, les pertes de séquence, la dernière mesure, l'état `/etat`, la confirmation `/led`, le résultat des 20 pings, le journal MQTT et son export CSV.

## 6. Installation logicielle

### 6.1 Arduino IDE / Wokwi

Installer dans Arduino IDE :

- ESP32 by Espressif Systems (core ESP32) ;
- bibliothèque `PubSubClient` ;
- bibliothèque `DHT sensor library` (Adafruit) et ses dépendances proposées par l'IDE.

Ouvrir `noeud_jumeau_g3.ino`. Pour Wokwi, laisser `USE_WOKWI 1`, SSID `Wokwi-GUEST`, mot de passe vide. Remplacer le programme de votre projet S03, sauvegarder une copie S04 et lancer la simulation.

### 6.2 Python

Dans le dossier racine du projet :

```bash
python -m pip install -r requirements.txt
```

Vérifier l'installation :

```bash
python esp32_simule.py --help
python tests_jumeau.py --help
```

### 6.3 Lancer la page 3D

Ouvrir un terminal **dans le dossier `jumeau_3d`** puis :

```bash
python -m http.server 8000
```

Laisser ce terminal ouvert. Ouvrir Chrome ou Edge à l'adresse :

```text
http://localhost:8000/?groupe=g3&poste=four&seuil=35
```

Cliquer sur **Connecter**. Par défaut, les bibliothèques Three.js et MQTT.js sont chargées par CDN : Internet est nécessaire pour cette variante. Si le kit enseignant fournit les deux bibliothèques locales, les copier dans `jumeau_3d/lib/` sous les noms `three.min.js` et `mqtt.min.js`, puis ouvrir l'adresse avec `&lib=local` (ex. `http://localhost:8000/?groupe=g3&poste=four&seuil=35&lib=local`). Ces bibliothèques ne font pas partie des pièces jointes reçues.

### 6.4 Lancer le simulateur PC (Plan C)

Utiliser ce repli seulement si Wokwi est indisponible et qu'aucune carte n'est disponible, conformément à l'annexe du TP :

```bash
python esp32_simule.py --groupe g3 --poste four
```

Saisir dans le terminal du simulateur :

```text
t 45     # faire monter progressivement la température vers 45 °C
panne    # simuler un défaut du capteur
ok       # simuler la réparation du capteur
q        # quitter proprement et publier /etat = offline
```

`Ctrl+C` simule un arrêt brutal : le broker doit publier le testament LWT `offline` après expiration du keepalive.

## 7. Exécution complète du TP

### P0 — Démarrage

1. Attribuer les rôles CP, HW, FW, DOC. À trois membres, CP et DOC sont fusionnés.
2. Vérifier le matériel, le câble USB data, le DHT22, la résistance 220 Ω et les fils Dupont.
3. Lire les consignes de sécurité et ne pas déposer le vrai mot de passe Wi-Fi dans le projet.

### A — Contrat

1. Confirmer le groupe, le poste, la racine MQTT, les unités et les plages.
2. Signer le contrat par FW et CP.
3. Lire la carte d'identité du jumeau : température → vitesse et couleur du moteur ; humidité → niveau de cuve ; `/led` → boule jaune confirmée.

### B — Simulation Wokwi

1. Dans Wokwi, sauvegarder une copie du projet S03 sous `S04_Indus_g3`.
2. Charger le firmware fourni, laisser `USE_WOKWI 1` et vérifier le moniteur série à 115200 bauds.
3. Lancer le serveur web et ouvrir la page 3D.
4. Vérifier la racine MQTT identique entre sketch et page.
5. Réaliser T1, T2, T3, T4, T7, T8 puis T5 en dernier. Remplir les valeurs observées dans le rapport.

### C — Banc réel

1. Câbler avec l'USB débranché et faire signer la checklist HW + CP.
2. Dans le firmware, mettre `USE_WOKWI 0`, `WIFI_SSID = "IoT-M31"` et saisir localement le mot de passe fourni au tableau. Ne jamais publier cette valeur.
3. Téléverser le firmware. Lire l'IP, le RSSI et `MQTT broker.hivemq.com:1883 ... OK` au moniteur série.
4. Garder la même page 3D, le même broker, la même racine et le même contrat.
5. Réaliser T1 à T8. T6 uniquement au signal du professeur ; ne pas couper le hotspot soi-même.
6. Pour T7 réel, débrancher l'USB avant de retirer le fil DATA, puis remettre le câblage en sécurité avant de réalimenter.

### D — Rapport et dépôt

1. Comparer simulation et réel pour T1, T2, T3, T5 et T8.
2. Ajouter le §7 du cahier des charges avec les résultats observés, les anomalies, causes et actions correctives.
3. Déposer le sketch sans mot de passe, le twin.js, le contrat signé, les captures d'états, les CSV, le TP complété et les exit tickets.
4. Remettre le kit complet et faire signer la fiche de prêt.

## 8. Campagne de tests

| Test | Procédure | Critère d'acceptation du TP |
|---|---|---|
| T1 Synchronisation | comparer 5 valeurs série / page 3D | bandeau EN LIGNE, valeurs concordantes (écart max ≤ 0,1), même seq |
| T2 Suivi dynamique | Wokwi : 45 °C ; réel : main sur DHT22 30 s | la page suit en ≤ 4 s ; hélice accélère ; moteur va vers rouge |
| T3 Latence | 20 pings | min/moy/max consignés, 0 perte, moyenne < 1 s |
| T4 Carte figée | envoyer FREEZE, attendre, puis RUN | PÉRIMÉ en ≤ 6 s alors que `/etat` reste online ; hélice arrêtée ; reprise après RUN |
| T5 Carte disparue | arrêter Wokwi / débrancher USB | PÉRIMÉ en ≤ 6 s puis HORS LIGNE via LWT |
| T6 Coupure réseau | journal 90 s avant la coupure prof de 30 s | état distingué (PÉRIMÉ / HORS LIGNE / JUMEAU DÉCONNECTÉ) puis retour automatique |
| T7 Valeurs aberrantes | lancer `injection` ; puis défaut DHT22 | 6/6 refusées ; aucune fausse valeur affichée ; défaut capteur signalé |
| T8 Commande confirmée | ON puis OFF ; carte absente | boule jaune suit uniquement `/led` ; absence de confirmation en 3 s si carte absente |
| T9 Bonus | température > seuil | alerte à la 3e mesure consécutive au-dessus du seuil |

Commandes Python :

```bash
python tests_jumeau.py latence --groupe g3 --poste four -n 20
python tests_jumeau.py commande ON --groupe g3 --poste four
python tests_jumeau.py commande OFF --groupe g3 --poste four
python tests_jumeau.py journal --groupe g3 --poste four -d 90
python tests_jumeau.py injection --groupe g3 --poste four
```

Si le port TCP 1883 est bloqué côté PC, ajouter `--ws` aux commandes Python ; la page HTML est déjà configurée en WSS/8884.

## 9. Réponses aux questions du TP

- **Quiz Q1** : une représentation numérique qui suit la machine grâce à ses données.
- **Quiz Q2** : signaler que la donnée est périmée.
- **Quiz Q3** : 40 ms environ (RTT 80 ms, aller estimé RTT/2).
- **Quiz Q4** : 3 mesures perdues entre seq 41 et seq 45.
- **Quiz Q5** : seulement après confirmation de l'ESP32 sur `/led`.
- **A2-b** : oui, un capteur en défaut, mal câblé ou perturbé peut fournir une valeur impossible. Le jumeau doit refuser cette trame et signaler le défaut ; corriger automatiquement la valeur masquerait la panne et créerait une donnée mensongère.
- **B4-a / T4** : `FREEZE` suspend les publications mais laisse la session MQTT connectée et la boucle qui entretient le keepalive active. Le testament ne se déclenche donc pas. Le délai de fraîcheur (6 s sans mesure) détecte le gel.
- **C1-a** : si `seq` repart de 1 après le passage de la simulation au vrai ESP32, signaler un redémarrage et réinitialiser le suivi de séquence ; ce retour en arrière n'est pas une perte.
- **C5-a** : si le PC perd aussi le hotspot, le jumeau ne peut plus joindre le broker et doit afficher JUMEAU DÉCONNECTÉ. Si seul l'ESP32 perd son réseau tandis que le PC reste connecté, le jumeau observe d'abord PÉRIMÉ puis HORS LIGNE. Les deux pannes ne doivent pas être confondues.

## 10. Limites et éléments à compléter

- Le dossier de départ joint ne contenait pas le répertoire du jumeau original (`index.html`, `twin.js`, `lib/`). Une page 3D de remplacement est donc fournie. Elle conserve le contrat, les objets logiques et les essais du TP, mais son modèle visuel est recréé et non l'original du professeur.
- Le nom réel du groupe/poste et le mot de passe Wi-Fi du banc ne figuraient pas dans les fichiers. Le dossier est réglé sur l'exemple `G3/four` ; il faut adapter ces valeurs si votre groupe est différent.
- Les mesures T1 à T8, captures, latences, pertes et verdicts OK/KO doivent être collectés pendant la vraie séance. Ils ne peuvent pas être déduits des fichiers fournis.
- Le test syntaxique Python et JavaScript est réalisé sur les fichiers de ce dossier. La carte ESP32 et le broker réel ne sont pas disponibles dans cet environnement ; le téléversement et les mesures physiques restent à effectuer.
