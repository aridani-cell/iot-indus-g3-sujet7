# Notice technique — S05, Sujet 7 : Jumeau numérique d'un four industriel

## Objectif

Mettre à niveau le jumeau numérique S04 G3 Four pour surveiller trois grandeurs utiles au four industriel (température, humidité et porte), détecter les anomalies, envoyer une commande de démarrage/arrêt et confirmer le retour d'état.

## Choix techniques

- ESP32 comme nœud de perception / commande.
- Thermocouple type K + MAX6675 pour mesurer la température du four au-dessus de 80 °C.
- DHT22 pour l'humidité ambiante uniquement.
- Contact magnétique de porte sur GPIO21 avec résistance interne `INPUT_PULLUP`.
- MQTT pour les mesures, états, commandes et alertes.
- Node-RED pour valider les messages, produire les alertes et historiser en CSV.
- Three.js pour représenter le four et l'état de sa porte dans le jumeau numérique.

## Seuils et états

- Température de surchauffe : strictement supérieure à 230 °C.
- Porte fermée : 0 ; porte ouverte : 1.
- Four arrêté : `/marche = OFF` ; four en marche : `/marche = ON`.
- Les commandes START et STOP sont confirmées par le retour d'état `/marche`; `/cmd/ack` porte le motif d'acceptation ou de refus.
- Interverrouillage : STOP logique si porte ouverte pendant la marche ou température supérieure à 230 °C.

## Historisation

Le flux Node-RED écrit une ligne horodatée par mesure validée dans `historique_four_s05.csv`. Les mesures sont à collecter pendant au moins 10 minutes. Le document ne contient aucune valeur réelle préfabriquée.

## Points à valider durant la démonstration

1. Concordance des mesures capteurs / simulateur avec le jumeau 3D.
2. Déclenchement et retour à la normale de l'alerte température.
3. Détection de l'ouverture de porte pendant la marche et arrêt logique.
4. Refus d'un démarrage avec porte ouverte.
5. Confirmation START/STOP sur `/marche` et `/cmd/ack`.
6. Passage `online` → `offline` via le testament MQTT.
7. Présence d'un historique CSV produit sur une durée réelle d'au moins 10 minutes.

## Limite de sécurité

La commande agit uniquement sur l'état logiciel et une LED d'indication. Elle ne pilote pas un élément chauffant réel.
