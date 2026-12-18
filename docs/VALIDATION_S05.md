# Contrôle technique du dossier S05

## Contrôles effectués sur les fichiers (v1.0)

- Syntaxe Python vérifiée pour `noeud/esp32_simule.py` et `tests_s05.py` (`py_compile` + `--help`).
- Syntaxe JavaScript vérifiée pour `jumeau_3d/twin.js` (`node --check`).
- JSON du flux Node-RED (`nodered/flux_s05_four_g3.json`) validé et identifiant client MQTT passé en mode auto-généré (`clientid: ""`) pour éviter les collisions sur le broker public HiveMQ.
- Corps du nœud Function Node-RED testé automatiquement (7/7 cas réussis) : ligne CSV, alerte température > 230 °C + `RETOUR_NORMAL`, alerte porte ouverte en cuisson + `STOP` + `RETOUR_NORMAL`, trame de défaut capteur (`lecture_capteur`) + `STOP` de sécurité, et rejet des trames hors contrat.
- Firmware ESP32 (`noeud/noeud_jumeau_g3/noeud_jumeau_g3.ino`) amélioré : nettoyage des espaces/retours chariot sur `/cmd`, format entier (`0`/`1`) pour `/porte`, buffer MQTT porté à 512 octets (`mqtt.setBufferSize(512)`), et temporisations distinctes Wi-Fi/MQTT.
- Simulateur Python (`noeud/esp32_simule.py`) amélioré : option `--ws` (WebSocket TLS 8884), verrou thread-safe (`STATE_LOCK`), bornage température `[0, 1024]`, et commandes interactives `status` et `help`.
- Schéma de câblage S05 présent en SVG et PNG dans `noeud/`.

## Essais qui restent à réaliser sur le banc / dans l'environnement de cours

- Téléversement et compilation dans Arduino IDE avec le core ESP32 et la bibliothèque PubSubClient.
- Connexion réelle à HiveMQ depuis l'ESP32 et Node-RED.
- Mesure physique avec thermocouple type K + module MAX6675.
- Vérification électrique du contact de porte (0 fermé / 1 ouvert).
- Campagne d'historisation réelle d'au moins 10 minutes et contrôle du fichier `historique_four_s05.csv`.
- Captures d'écran et résultats mesurés pour le rapport final.

L'environnement de préparation ne disposait pas d'Arduino CLI ni du module Python `paho-mqtt` pour lancer un essai MQTT réel. Aucun résultat matériel ou historique CSV réel n'est donc déclaré ici.
