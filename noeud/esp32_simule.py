#!/usr/bin/env python3
"""Simulateur ESP32 pour S05 — Sujet 7 : jumeau numérique d'un four.

Usage : python esp32_simule.py --groupe g3 --poste four
Clavier : t 245 | h 50 | porte ouverte | porte fermee | panne temp | panne hum
          ok | start | stop | freeze | run | q
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import threading
import time
from typing import Any

import paho.mqtt.client as mqtt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ESP32 virtuel S05 — four industriel")
    parser.add_argument("--broker", default="broker.hivemq.com")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--ws", action="store_true", help="utiliser WebSocket TLS (port 8884 par défaut)")
    parser.add_argument("--groupe", default="g3")
    parser.add_argument("--poste", default="four")
    parser.add_argument("--periode", type=float, default=2.0)
    parser.add_argument("--temperature", type=float, default=180.0, help="température initiale en °C")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("--port doit être compris entre 1 et 65535")
    if args.periode < 2.0:
        parser.error("La période doit être au moins de 2 secondes")
    if not args.groupe.strip() or not args.poste.strip():
        parser.error("--groupe et --poste ne peuvent pas être vides")
    if not 0 <= args.temperature <= 1024:
        parser.error("--temperature doit être comprise entre 0 et 1024 °C")
    return args


ARGS = parse_args()
GROUPE = ARGS.groupe.upper()
BASE = f"mundiapolis/2aci/indus/{ARGS.groupe.lower()}/{ARGS.poste.lower()}"
TOPICS = {name: f"{BASE}/{name}" for name in (
    "temp", "hum", "porte", "cmd", "cmd/ack", "etat", "marche", "ping", "pong"
)}
STATE: dict[str, Any] = {
    "temp": float(ARGS.temperature), "target_temp": float(ARGS.temperature),
    "hum": 45.0, "target_hum": 45.0, "porte": 0, "marche": False,
    "freeze": False, "panne_temp": False, "panne_hum": False, "seq": 0,
}
STATE_LOCK = threading.Lock()
STOP = threading.Event()
CONNECTED = threading.Event()
T0 = time.monotonic()
CLIENT: mqtt.Client | None = None


def uptime_ms() -> int:
    return int((time.monotonic() - T0) * 1000)


def publish(topic: str, payload: str | dict[str, Any], *, qos: int = 0, retain: bool = False) -> None:
    if CLIENT is None or not CLIENT.is_connected():
        return
    body = payload if isinstance(payload, str) else json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    CLIENT.publish(topic, body, qos=qos, retain=retain)
    print(f"-> {topic} {body}")


def publish_state(reason: str = "commande") -> None:
    state = "ON" if STATE["marche"] else "OFF"
    publish(TOPICS["marche"], state, qos=1, retain=True)


def acknowledge(command: str, accepted: bool, reason: str = "") -> None:
    payload = {
        "groupe": GROUPE,
        "commande": command,
        "accepte": accepted,
        "etat": "ON" if STATE["marche"] else "OFF",
        "raison": reason or "OK",
        "ts_ms": uptime_ms(),
    }
    publish(TOPICS["cmd/ack"], payload, qos=1, retain=False)


def apply_command(command: str) -> None:
    command = command.strip().upper()
    print(f"<- {TOPICS['cmd']} : {command}")
    with STATE_LOCK:
        if command in {"START", "ON"}:
            if STATE["porte"] == 1:
                acknowledge(command, False, "porte_ouverte")
                return
            if STATE["panne_temp"]:
                acknowledge(command, False, "defaut_sonde_temperature")
                return
            if STATE["temp"] > 230:
                acknowledge(command, False, "temperature_superieure_230C")
                return
            STATE["marche"] = True
            publish_state()
            acknowledge(command, True)
        elif command in {"STOP", "OFF"}:
            STATE["marche"] = False
            publish_state()
            acknowledge(command, True)
        elif command == "FREEZE":
            STATE["freeze"] = True
            acknowledge(command, True, "publications_suspendues")
        elif command == "RUN":
            STATE["freeze"] = False
            acknowledge(command, True, "publications_reprises")
        else:
            acknowledge(command, False, "commande_inconnue")


def safety_interlock() -> None:
    with STATE_LOCK:
        if not STATE["marche"]:
            return
        reason = ""
        if STATE["porte"] == 1:
            reason = "porte_ouverte_pendant_cuisson"
        elif STATE["panne_temp"]:
            reason = "defaut_sonde_temperature"
        elif STATE["temp"] > 230:
            reason = "surchauffe_superieure_230C"
        if reason:
            STATE["marche"] = False
            publish_state(reason)
            acknowledge("AUTO_STOP", True, reason)
            print(f"INTERVERROUILLAGE : four arrêté ({reason})")


def on_connect(client: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
    if int(reason_code) != 0:
        print(f"MQTT échec rc={reason_code}")
        return
    client.publish(TOPICS["etat"], "online", qos=1, retain=True)
    client.subscribe([(TOPICS["cmd"], 1), (TOPICS["ping"], 0)])
    client.publish(TOPICS["marche"], "ON" if STATE["marche"] else "OFF", qos=1, retain=True)
    CONNECTED.set()
    print(f"MQTT {ARGS.broker}:{ARGS.port} ... OK (racine {BASE})")


def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
    if message.topic == TOPICS["ping"]:
        client.publish(TOPICS["pong"], message.payload, qos=0, retain=False)
        return
    if message.topic == TOPICS["cmd"]:
        apply_command(message.payload.decode("utf-8", errors="replace"))


def publish_measurement(grandeur: str, value: float | int, unit: str) -> None:
    payload = {
        "groupe": GROUPE,
        "grandeur": grandeur,
        "valeur": round(value, 2) if isinstance(value, float) else value,
        "unite": unit,
        "ts_ms": uptime_ms(),
        "seq": STATE["seq"],
    }
    publish(TOPICS[grandeur], payload)


def keyboard(client: mqtt.Client) -> None:
    help_text = "Commandes : t 245 | h 50 | porte ouverte | porte fermee | panne temp | panne hum | ok | start | stop | freeze | run | status | help | q"
    print(help_text)
    for line in sys.stdin:
        parts = line.strip().lower().split()
        if not parts:
            continue
        command = parts[0]
        try:
            if command in {"help", "?"}:
                print(help_text)
            elif command == "status":
                with STATE_LOCK:
                    print(
                        f"État : marche={'ON' if STATE['marche'] else 'OFF'} | "
                        f"T={STATE['temp']:.2f}°C (cible {STATE['target_temp']:.1f}°C) | "
                        f"H={STATE['hum']:.1f}% | porte={'OUVERTE' if STATE['porte'] else 'FERMÉE'} | "
                        f"freeze={STATE['freeze']} | pannes=(temp={STATE['panne_temp']}, hum={STATE['panne_hum']}) | seq={STATE['seq']}"
                    )
            elif command == "t" and len(parts) == 2:
                target = float(parts[1])
                if not 0 <= target <= 1024:
                    print("La température doit rester entre 0 et 1024 °C (sonde MAX6675).")
                    continue
                with STATE_LOCK:
                    STATE["target_temp"] = target
                print(f"Consigne de simulation température = {target:.1f} °C")
            elif command == "h" and len(parts) == 2:
                target = float(parts[1])
                if not 0 <= target <= 100:
                    print("L'humidité doit rester entre 0 et 100 %.")
                    continue
                with STATE_LOCK:
                    STATE["target_hum"] = target
                print(f"Consigne humidité = {target:.1f} %")
            elif command == "porte" and len(parts) == 2 and parts[1] in {"ouverte", "open", "1"}:
                with STATE_LOCK:
                    STATE["porte"] = 1
                print("Porte du four : OUVERTE")
            elif command == "porte" and len(parts) == 2 and parts[1] in {"fermee", "fermée", "closed", "0"}:
                with STATE_LOCK:
                    STATE["porte"] = 0
                print("Porte du four : FERMÉE")
            elif command == "panne":
                target = parts[1] if len(parts) > 1 else "both"
                with STATE_LOCK:
                    if target in {"temp", "both"}:
                        STATE["panne_temp"] = True
                    if target in {"hum", "both"}:
                        STATE["panne_hum"] = True
                print(f"Défaut capteur simulé : {target}")
            elif command == "ok":
                with STATE_LOCK:
                    STATE["panne_temp"] = False
                    STATE["panne_hum"] = False
                print("Capteurs rétablis")
            elif command in {"start", "stop"}:
                apply_command("START" if command == "start" else "STOP")
            elif command in {"freeze", "run"}:
                apply_command(command.upper())
            elif command == "q":
                if client.is_connected():
                    client.publish(TOPICS["etat"], "offline", qos=1, retain=True).wait_for_publish(timeout=3)
                STOP.set()
                return
            else:
                print("Commande inconnue. Voir la liste affichée au démarrage.")
        except ValueError:
            print("Valeur numérique invalide.")


def main() -> int:
    global CLIENT
    client_id = f"sim-s05-{GROUPE}-{random.randint(0, 0xFFFFFF):06x}"
    if ARGS.ws:
        CLIENT = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id, transport="websockets")
        CLIENT.tls_set()
        CLIENT.ws_set_options(path="/mqtt")
        port = ARGS.port if ARGS.port != 1883 else 8884
    else:
        CLIENT = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
        port = ARGS.port
    CLIENT.will_set(TOPICS["etat"], "offline", qos=1, retain=True)
    CLIENT.on_connect = on_connect
    CLIENT.on_message = on_message
    proto = "WSS" if ARGS.ws else "TCP"
    print(f"Connexion au broker {ARGS.broker}:{port} ({proto}) - racine {BASE}")
    try:
        CLIENT.connect(ARGS.broker, port, keepalive=15)
    except OSError as exc:
        print(f"Connexion impossible : {exc}", file=sys.stderr)
        return 2
    CLIENT.loop_start()
    if not CONNECTED.wait(timeout=10):
        print("Broker injoignable ou connexion MQTT refusée", file=sys.stderr)
        CLIENT.loop_stop()
        return 2

    threading.Thread(target=keyboard, args=(CLIENT,), daemon=True).start()
    print("Simulation S05 active. La commande START exige une porte fermée et une température ≤ 230 °C.")
    try:
        while not STOP.wait(ARGS.periode):
            with STATE_LOCK:
                STATE["seq"] += 1
                STATE["temp"] += 0.30 * (STATE["target_temp"] - STATE["temp"]) + random.uniform(-0.10, 0.10)
                STATE["temp"] = min(1024.0, max(0.0, STATE["temp"]))
                STATE["hum"] += 0.25 * (STATE["target_hum"] - STATE["hum"]) + random.uniform(-0.20, 0.20)
                STATE["hum"] = min(100.0, max(0.0, STATE["hum"]))
                snap = dict(STATE)
            if snap["freeze"] or not CLIENT.is_connected():
                continue

            if snap["panne_temp"]:
                publish(TOPICS["temp"], {"groupe": GROUPE, "erreur": "lecture_capteur", "seq": snap["seq"]})
            else:
                publish_measurement("temp", snap["temp"], "C")

            if snap["panne_hum"]:
                publish(TOPICS["hum"], {"groupe": GROUPE, "erreur": "lecture_capteur", "seq": snap["seq"]})
            else:
                publish_measurement("hum", snap["hum"], "%")

            publish_measurement("porte", snap["porte"], "bool")
            safety_interlock()
    except KeyboardInterrupt:
        print("\nArrêt brutal demandé : le broker publiera offline via le testament MQTT.")
        CLIENT.loop_stop()
        return 130
    finally:
        if STOP.is_set():
            CLIENT.loop_stop()
            CLIENT.disconnect()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
