# Contrôle technique du dossier S05

## Contrôles effectués sur les fichiers

- Syntaxe Python vérifiée pour `esp32_simule.py` et `tests_s05.py` (`py_compile`).
- Syntaxe JavaScript vérifiée pour `jumeau_3d/twin.js` (`node --check`).
- JSON du flux Node-RED validé.
- Corps du nœud Function Node-RED contrôlé avec Node.js : génération de ligne CSV, alerte porte, demande STOP, alerte température et retours à la normale.
- Schéma de câblage S05 exporté en SVG et PNG.

## Essais qui restent à réaliser sur le banc / dans l'environnement de cours

- Téléversement et compilation dans Arduino IDE avec le core ESP32 et la bibliothèque PubSubClient.
- Connexion réelle à HiveMQ depuis l'ESP32 et Node-RED.
- Mesure physique avec thermocouple type K + module MAX6675.
- Vérification électrique du contact de porte (0 fermé / 1 ouvert).
- Campagne d'historisation réelle d'au moins 10 minutes et contrôle du fichier `historique_four_s05.csv`.
- Captures d'écran et résultats mesurés pour le rapport final.

L'environnement de préparation ne disposait pas d'Arduino CLI ni du module Python `paho-mqtt` pour lancer un essai MQTT réel. Aucun résultat matériel ou historique CSV réel n'est donc déclaré ici.
