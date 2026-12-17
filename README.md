# iot-indus-g3-sujet7 : Jumeau numérique d'un four industriel

Projet IoT industriel, groupe 3, **Sujet 7**.

## Contexte

Un four doit être piloté et surveillé à distance. Le projet construit un **jumeau numérique** qui :

- montre l'**état réel** du four ;
- **refuse les données douteuses** (valeurs absurdes, manquantes ou périmées) ;
- **confirme les commandes** envoyées (envoyée, puis confirmée ou échec).

## Équipe

| Nom | Rôle |
|-----|------|
| Abdasamad | Chef de projet / Intégrateur (coordination, intégration, recette) |
| Youssef | Responsable nœud et capteurs (ESP32 / Python, firmware et simulateur) |
| Reda | Responsable réseau et communication MQTT (topics, commandes, essais réseau) |
| Merym | Responsable traitement et supervision Node-RED (validation, alertes, historique CSV) |
| Abdlehadi | Responsable application et jumeau 3D (Three.js, interface opérateur) |
| Marouane SLAITANE | Enseignant |

## Grandeurs surveillées

| Grandeur | Unité | Description |
|----------|-------|-------------|
| `temp` | °C | Température du four |
| `hum` | % | Humidité |
| `porte` | 0 / 1 | 0 = fermée, 1 = ouverte |

## Version utilisée

- [ ] **Simulée** : `projet_simulateur.py --sujet 7` ou `esp32_simule.py` (TP S04)
- [ ] **Matérielle** : DHT22 + LED (S04), ou capteur de température haute plage sur maquette

> Remarque : le DHT22 mesure de -40 à 80 °C seulement. L'alerte à 230 °C ne peut donc pas être testée avec lui. Elle l'est en simulation ou avec un capteur haute plage.

## Structure du dépôt

```
noeud/     Code du nœud (ou du simulateur)
nodered/   Export du flux Node-RED et tableau de bord
docs/      Documentation, schémas, captures d'écran
README.md  Ce fichier
```

## Format des messages

Message envoyé par le nœud (exemple, à adapter) :

```json
{
  "temp": 185.2,
  "hum": 12,
  "porte": 0,
  "ts": 1734450000
}
```

Commande envoyée au nœud et sa confirmation (exemple, à adapter) :

```json
{ "id": "c42", "cmd": "led", "valeur": 1 }
{ "ack": "c42", "etat": "ok" }
```

Transport utilisé : `À compléter` (MQTT, série, etc., selon le TP S04)

## Règles de validation

Un message est **refusé** et marqué « donnée douteuse » si :

| Règle | Condition de refus |
|-------|--------------------|
| Champ manquant | `temp`, `hum`, `porte` ou `ts` absent |
| Température | hors plage plausible `[À compléter, À compléter]` °C |
| Humidité | hors de 0 à 100 % |
| Porte | différente de 0 et de 1 |

## États du jumeau

| État | Signification |
|------|---------------|
| En ligne | Messages valides reçus régulièrement |
| Périmé | Aucun message depuis plus de `N` secondes (N à compléter) |
| Hors ligne | Nœud déconnecté |
| Donnée douteuse | Dernier message refusé par la validation |

## Alertes

| # | Alerte | Condition |
|---|--------|-----------|
| 1 | Surchauffe | `temp > 230 °C` |
| 2 | Porte ouverte en cuisson | `porte == 1` pendant que le four est en cuisson |
| 3 | Jumeau indisponible | état « périmé » ou « hors ligne », visible sur le tableau de bord |

## Commandes confirmées

1. L'opérateur envoie une commande : état **envoyée**.
2. Le nœud répond avec un accusé de réception : état **confirmée**.
3. Sans réponse après `À compléter` secondes : état **échec**.

## Lancer le projet

```bash
# 1. Cloner le dépôt
git clone https://github.com/aridani-cell/iot-indus-g3-sujet7.git
cd iot-indus-g3-sujet7

# 2. Lancer le simulateur (version simulée)
python projet_simulateur.py --sujet 7
```

Puis importer le flux de `nodered/` dans Node-RED (menu, Import) et ouvrir le tableau de bord.

## Avancement

- [ ] Dépôt créé, collaborateurs ajoutés
- [ ] Format des messages défini
- [ ] Validation des données
- [ ] États du jumeau (en ligne, périmé, hors ligne)
- [ ] Alerte température > 230 °C
- [ ] Alerte porte ouverte pendant la cuisson
- [ ] Alerte jumeau périmé / hors ligne
- [ ] Commande confirmée
- [ ] Pour aller plus loin : jumeau 3D enrichi (grandeur propre au projet, modèle du poste, commande confirmée)
