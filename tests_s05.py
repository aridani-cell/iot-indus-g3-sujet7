#!/usr/bin/env python3
"""Outil de vérification MQTT S05 — Sujet 7 : four industriel G3."""

from __future__ import annotations

import argparse
import csv
import json
import statistics
import threading
import time
from pathlib import Path
from typing import Any, Callable

import paho.mqtt.client as mqtt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Tests du jumeau numérique S05 — four")
    parser.add_argument("action", choices=["latence", "commande", "journal", "injection"])
    parser.add_argument("valeur", nargs="?", default="START", help="commande : START ou STOP")
    parser.add_argument("--broker", default="broker.hivemq.com")
    parser.add_argument("--port", type=int, default=1883)
    parser.add_argument("--ws", action="store_true", help="WebSocket TLS sur le port 8884")
    parser.add_argument("--groupe", default="g3")
    parser.add_argument("--poste", default="four")
    parser.add_argument("-n", type=int, default=20)
    parser.add_argument("-d", type=float, default=600, help="durée du journal en secondes (10 min par défaut)")
    args = parser.parse_args()
    if args.port < 1 or args.port > 65535:
        parser.error("--port doit être compris entre 1 et 65535")
    if not args.groupe.strip() or not args.poste.strip():
        parser.error("--groupe et --poste ne peuvent pas être vides")
    if args.n < 1 or args.d <= 0:
        parser.error("-n et -d doivent être strictement positifs")
    if args.action == "commande" and args.valeur.upper() not in {"START", "STOP"}:
        parser.error("commande autorisée : START ou STOP")
    return args


A = parse_args()
BASE = f"mundiapolis/2aci/indus/{A.groupe.lower()}/{A.poste.lower()}"
GROUPE = A.groupe.upper()


def create_client(on_message: Callable[..., None] | None = None,
                  subscriptions: list[tuple[str, int]] | None = None) -> mqtt.Client:
    if A.ws:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, transport="websockets")
        client.tls_set()
        client.ws_set_options(path="/mqtt")
        port = A.port if A.port != 1883 else 8884
    else:
        client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        port = A.port
    ready = threading.Event()
    errors: list[str] = []

    def on_connect(cl: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        if int(reason_code) != 0:
            errors.append(str(reason_code))
        else:
            for topic, qos in subscriptions or []:
                cl.subscribe(topic, qos=qos)
        ready.set()

    client.on_connect = on_connect
    if on_message:
        client.on_message = on_message
    try:
        client.connect(A.broker, port, keepalive=30)
    except OSError as exc:
        raise RuntimeError(f"Broker {A.broker}:{port} injoignable : {exc}") from exc
    client.loop_start()
    if not ready.wait(10):
        client.loop_stop()
        raise RuntimeError("Délai de connexion MQTT dépassé (10 s)")
    if errors:
        client.loop_stop()
        raise RuntimeError(f"Connexion MQTT refusée : {errors[0]}")
    time.sleep(0.4)
    return client


def close_client(client: mqtt.Client) -> None:
    try:
        client.loop_stop()
    finally:
        client.disconnect()


def latency_test() -> None:
    sent: dict[str, float] = {}
    received: dict[str, float] = {}
    lock = threading.Lock()

    def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        token = message.payload.decode(errors="replace")
        with lock:
            if token in sent and token not in received:
                received[token] = (time.perf_counter() - sent[token]) * 1000

    client = create_client(on_message, [(f"{BASE}/pong", 0)])
    try:
        tokens = []
        for index in range(1, A.n + 1):
            token = f"S05-{GROUPE}-{time.time_ns()}-{index}"
            tokens.append(token)
            with lock:
                sent[token] = time.perf_counter()
            client.publish(f"{BASE}/ping", token, qos=0, retain=False)
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                with lock:
                    if token in received:
                        break
                time.sleep(0.01)
            with lock:
                value = received.get(token)
            print(f"Ping {index:02d} : {value:.1f} ms" if value is not None else f"Ping {index:02d} : PERDU")
            time.sleep(0.2)
        values = sorted(received.values())
        with open(f"latence_s05_{GROUPE}.csv", "w", newline="", encoding="utf-8-sig") as stream:
            writer = csv.writer(stream, delimiter=";")
            writer.writerow(["ping", "jeton", "rtt_ms"])
            for index, token in enumerate(tokens, 1):
                writer.writerow([index, token, f"{received[token]:.1f}" if token in received else "perdu"])
        if values:
            print(f"\nRTT min={values[0]:.1f} ms · moyenne={statistics.mean(values):.1f} ms · max={values[-1]:.1f} ms")
        print(f"Pertes : {A.n - len(values)} / {A.n} · CSV : latence_s05_{GROUPE}.csv")
    finally:
        close_client(client)


def command_test() -> None:
    result: dict[str, Any] = {}
    acked = threading.Event()
    armed = threading.Event()
    command = A.valeur.upper()

    def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        text = message.payload.decode(errors="replace")
        if not armed.is_set():
            return
        if message.topic == f"{BASE}/marche":
            result["marche"] = text
        elif message.topic == f"{BASE}/cmd/ack":
            try:
                ack = json.loads(text)
            except json.JSONDecodeError:
                ack = {"message": text}
            result["ack"] = ack
            if ack.get("commande") == command:
                acked.set()

    client = create_client(on_message, [(f"{BASE}/marche", 1), (f"{BASE}/cmd/ack", 1)])
    try:
        armed.set()
        client.publish(f"{BASE}/cmd", command, qos=1, retain=False)
        print(f"Commande {command} envoyée, attente de /cmd/ack …")
        if acked.wait(3):
            print(f"Accusé /cmd/ack : {result.get('ack')}")
            print(f"Dernier état /marche observé : {result.get('marche', 'pas encore reçu')}")
        else:
            print("Aucun accusé /cmd/ack en 3 s : vérifier ESP32/simulateur et les topics.")
    finally:
        close_client(client)


def journal_test() -> None:
    rows: list[tuple[float, str, str, bool]] = []
    lock = threading.Lock()
    start = time.time()

    def on_message(client: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        row = (time.time() - start, message.topic[len(BASE) + 1:], message.payload.decode(errors="replace"), bool(message.retain))
        with lock:
            rows.append(row)
        print(f"{row[0]:7.1f} s  {row[1]:12s} {row[2][:150]}")

    client = create_client(on_message, [(f"{BASE}/#", 1)])
    try:
        print(f"Journal de {A.d:.0f} s — soit {A.d / 60:.1f} min — sur {BASE}/#")
        print("Le fichier journal pourra être comparé à historique_four_s05.csv créé par Node-RED.")
        time.sleep(A.d)
    finally:
        close_client(client)
    path = Path(f"journal_s05_{GROUPE}.csv")
    with path.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream, delimiter=";")
        writer.writerow(["t_s", "topic", "payload", "retenu"])
        for row in rows:
            writer.writerow([f"{row[0]:.2f}", row[1], row[2], "oui" if row[3] else "non"])
    count = sum(1 for row in rows if row[1] in {"temp", "hum", "porte"})
    print(f"\nMessages de mesure reçus : {count} · fichier : {path}")


def injection_test() -> None:
    samples = [
        ("température au-dessus de la plage", "temp", {"groupe": GROUPE, "grandeur": "temp", "valeur": 1025, "unite": "C", "ts_ms": 1, "seq": 1}),
        ("humidité impossible", "hum", {"groupe": GROUPE, "grandeur": "hum", "valeur": 140, "unite": "%", "ts_ms": 1, "seq": 1}),
        ("état de porte impossible", "porte", {"groupe": GROUPE, "grandeur": "porte", "valeur": 2, "unite": "bool", "ts_ms": 1, "seq": 1}),
        ("mauvaise unité température", "temp", {"groupe": GROUPE, "grandeur": "temp", "valeur": 220, "unite": "F", "ts_ms": 1, "seq": 1}),
        ("JSON cassé", "porte", '{"groupe":"' + GROUPE + '","grandeur":"porte","valeur":'),
        ("champ seq manquant", "hum", {"groupe": GROUPE, "grandeur": "hum", "valeur": 50, "unite": "%", "ts_ms": 1}),
    ]
    client = create_client()
    try:
        print("Injection de trames invalides sur la racine MQTT du groupe uniquement.")
        for index, (label, field, value) in enumerate(samples, 1):
            payload = value if isinstance(value, str) else json.dumps(value, separators=(",", ":"))
            client.publish(f"{BASE}/{field}", payload, qos=0, retain=False)
            print(f"{index}/6 {label} -> {BASE}/{field}")
            time.sleep(1.5)
        print("Contrôler le compteur de refus du jumeau et les avertissements du flux Node-RED.")
    finally:
        close_client(client)


if __name__ == "__main__":
    actions = {"latence": latency_test, "commande": command_test, "journal": journal_test, "injection": injection_test}
    try:
        actions[A.action]()
    except (OSError, RuntimeError) as exc:
        raise SystemExit(f"Erreur : {exc}") from exc
