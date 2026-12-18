#!/usr/bin/env python3
# S04 - Outil de test côté PC pour le lien ESP32 <-> jumeau.
# Installation : python -m pip install "paho-mqtt>=2,<3"
# T3 : python tests_jumeau.py latence --groupe g3 --poste four -n 20
# T8 : python tests_jumeau.py commande ON --groupe g3 --poste four
# T5/T6 : python tests_jumeau.py journal --groupe g3 --poste four -d 90
# T7 : python tests_jumeau.py injection --groupe g3 --poste four
# Si 1883 est filtré : ajouter --ws (WebSocket TLS 8884).

import argparse
import csv
import json
import statistics
import sys
import threading
import time
from typing import Any, Callable

import paho.mqtt.client as mqtt


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Campagne de tests S04 MQTT")
    parser.add_argument("action", choices=["latence", "commande", "journal", "injection"])
    parser.add_argument("valeur", nargs="?", default="ON", help="commande : ON, OFF, TOGGLE, FREEZE ou RUN")
    parser.add_argument("--broker", default="broker.hivemq.com")
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--ws", action="store_true", help="utiliser WebSocket TLS sur 8884")
    parser.add_argument("--groupe", default="g3")
    parser.add_argument("--poste", default="four")
    parser.add_argument("-n", type=int, default=20)
    parser.add_argument("-d", type=float, default=60)
    args = parser.parse_args()
    if not args.groupe.strip() or not args.poste.strip():
        parser.error("--groupe et --poste ne peuvent pas être vides")
    if args.n < 1:
        parser.error("-n doit être supérieur ou égal à 1")
    if args.d <= 0:
        parser.error("-d doit être strictement positif")
    if args.action == "commande" and args.valeur.upper() not in {"ON", "OFF", "TOGGLE", "FREEZE", "RUN"}:
        parser.error("commande autorisée : ON, OFF, TOGGLE, FREEZE ou RUN")
    return args


A = parse_args()
BASE = f"mundiapolis/2aci/indus/{A.groupe.lower()}/{A.poste.lower()}"
GROUPE = A.groupe.upper()


def client(on_message: Callable[..., None] | None = None, subs: tuple[str, ...] | list[str] = ()) -> mqtt.Client:
    if A.ws:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, transport="websockets")
        c.tls_set()
        c.ws_set_options(path="/mqtt")
        port = A.port or 8884
    else:
        c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        port = A.port or 1883

    ready = threading.Event()
    errors: list[str] = []

    def on_connect(cl: mqtt.Client, userdata: Any, flags: Any, reason_code: Any, properties: Any = None) -> None:
        if int(reason_code) != 0:
            errors.append(f"connexion refusée : {reason_code}")
            ready.set()
            return
        for topic in subs:
            cl.subscribe(topic, qos=1)
        ready.set()

    c.on_connect = on_connect
    if on_message is not None:
        c.on_message = on_message
    try:
        c.connect(A.broker, port, keepalive=30)
    except OSError as exc:
        raise RuntimeError(f"Broker {A.broker}:{port} injoignable : {exc}") from exc
    c.loop_start()
    if not ready.wait(10):
        c.loop_stop()
        raise RuntimeError(f"Broker {A.broker}:{port} injoignable (délai 10 s)")
    if errors:
        c.loop_stop()
        raise RuntimeError(errors[0])
    time.sleep(0.5)  # laisse le temps aux abonnements de devenir actifs.
    return c


def close_client(c: mqtt.Client) -> None:
    try:
        c.loop_stop()
    finally:
        c.disconnect()


def latence() -> None:
    sent_at: dict[str, float] = {}
    rtts: dict[str, float] = {}
    lock = threading.Lock()

    def on_message(c: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        token = message.payload.decode(errors="replace")
        with lock:
            if token in sent_at and token not in rtts:
                rtts[token] = (time.perf_counter() - sent_at[token]) * 1000

    c = client(on_message, [f"{BASE}/pong"])
    try:
        print(f"{A.n} pings vers {BASE}/ping (attente max 2 s chacun)")
        tokens: list[str] = []
        for i in range(1, A.n + 1):
            token = f"pc-{i}-{time.time_ns()}"
            tokens.append(token)
            with lock:
                sent_at[token] = time.perf_counter()
            c.publish(f"{BASE}/ping", token, qos=0, retain=False)
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                with lock:
                    if token in rtts:
                        break
                time.sleep(0.005)
            with lock:
                value = rtts.get(token)
            print(f"  ping {i:2d} : {value:7.1f} ms" if value is not None else f"  ping {i:2d} : PERDU (pas de pong en 2 s)")
            time.sleep(0.3)

        values = sorted(rtts.values())
        with open(f"latence_{A.groupe}.csv", "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["ping", "jeton", "rtt_ms"])
            for i, token in enumerate(tokens, 1):
                writer.writerow([i, token, f"{rtts[token]:.1f}" if token in rtts else "perdu"])

        if not values:
            print("Aucun pong : vérifier l'abonnement ESP32 sur /ping et l'écho vers /pong.")
            return
        p95 = values[max(0, min(len(values) - 1, int(0.95 * len(values) + 0.999) - 1))]
        avg = statistics.mean(values)
        print(f"\nRTT min {values[0]:.1f} ms · moyenne {avg:.1f} ms · max {values[-1]:.1f} ms · p95 {p95:.1f} ms")
        print(f"Pertes : {A.n - len(values)} / {A.n} · aller estimé ≈ RTT/2 = {avg / 2:.1f} ms")
        print(f"CSV : latence_{A.groupe}.csv")
    finally:
        close_client(c)


def commande() -> None:
    result: dict[str, Any] = {}
    armed = threading.Event()
    confirmed = threading.Event()

    def on_message(c: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        if armed.is_set() and not confirmed.is_set():
            result["value"] = message.payload.decode(errors="replace")
            result["elapsed_ms"] = (time.perf_counter() - result["sent_at"]) * 1000
            confirmed.set()

    c = client(on_message, [f"{BASE}/led"])
    try:
        command = A.valeur.upper()
        result["sent_at"] = time.perf_counter()
        armed.set()
        c.publish(f"{BASE}/cmd", command, qos=1, retain=False)
        if confirmed.wait(3.0):
            print(f"Commande {command} -> confirmation /led = {result['value']} en {result['elapsed_ms']:.0f} ms")
        else:
            print(f"Commande {command} -> AUCUNE confirmation en 3 s (carte absente ou TODO 4)")
    finally:
        close_client(c)


def journal() -> None:
    lines: list[tuple[float, str, str, bool]] = []
    lock = threading.Lock()
    t0 = time.time()

    def on_message(c: mqtt.Client, userdata: Any, message: mqtt.MQTTMessage) -> None:
        item = (time.time() - t0, message.topic.rsplit("/", 1)[-1], message.payload.decode(errors="replace"), bool(message.retain))
        with lock:
            lines.append(item)
        print(f"{item[0]:7.2f} s  {item[1]:5s} {item[2]}" + ("  (retenu)" if item[3] else ""))

    c = client(on_message, [f"{BASE}/#"])
    try:
        print(f"Enregistrement pendant {A.d:.0f} s sur {BASE}/#.")
        print("Provoquez la panne uniquement au moment prévu par le TP / le professeur.")
        time.sleep(A.d)
    finally:
        close_client(c)

    with lock:
        snapshot = list(lines)
    with open(f"journal_{A.groupe}.csv", "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["t_s", "topic", "payload", "retenu"])
        for item in snapshot:
            writer.writerow([f"{item[0]:.2f}", *item[1:]])

    temps = [line for line in snapshot if line[1] == "temp" and not line[3]]
    seqs: list[int] = []
    for line in temps:
        try:
            value = json.loads(line[2]).get("seq")
            if isinstance(value, int):
                seqs.append(value)
        except (ValueError, AttributeError, TypeError):
            continue
    pertes = sum(max(0, b - a - 1) for a, b in zip(seqs, seqs[1:]) if b > a)
    gaps = [b[0] - a[0] for a, b in zip(temps, temps[1:])]
    print(f"\nBilan : {len(temps)} mesures temp reçues · silence max {max(gaps) if gaps else 0:.1f} s · pertes seq {pertes}")
    for line in snapshot:
        if line[1] == "etat" and not line[3]:
            print(f"  état '{line[2]}' reçu à t={line[0]:.1f} s")
    print(f"CSV : journal_{A.groupe}.csv")


def injection() -> None:
    fake_messages = [
        ("valeur hors plage (999 °C)", "temp", {"groupe": GROUPE, "grandeur": "temp", "valeur": 999, "unite": "C", "ts_ms": 1, "seq": 1}),
        ("humidité impossible (140 %)", "hum", {"groupe": GROUPE, "grandeur": "hum", "valeur": 140, "unite": "%", "ts_ms": 1, "seq": 1}),
        ("JSON cassé", "temp", '{"groupe":"' + GROUPE + '","grandeur":"temp","valeur":'),
        ("clé manquante (pas de valeur)", "temp", {"groupe": GROUPE, "grandeur": "temp", "unite": "C", "ts_ms": 1, "seq": 1}),
        ("mauvaise unité (F au lieu de C)", "temp", {"groupe": GROUPE, "grandeur": "temp", "valeur": 75.2, "unite": "F", "ts_ms": 1, "seq": 1}),
        ("valeur en texte", "temp", {"groupe": GROUPE, "grandeur": "temp", "valeur": "24,3", "unite": "C", "ts_ms": 1, "seq": 1}),
    ]
    c = client()
    try:
        print("Injection sur VOTRE racine MQTT uniquement. Observez le compteur de refus du jumeau.")
        for i, (name, field, data) in enumerate(fake_messages, 1):
            payload = data if isinstance(data, str) else json.dumps(data, separators=(",", ":"))
            info = c.publish(f"{BASE}/{field}", payload, qos=0, retain=False)
            info.wait_for_publish(timeout=3)
            print(f"  I{i}/6 {name} -> {BASE}/{field} : {payload}")
            time.sleep(4)
        print("Fin : attendu du jumeau = 6/6 messages refusés, aucune fausse valeur affichée.")
    finally:
        close_client(c)


ACTIONS = {"latence": latence, "commande": commande, "journal": journal, "injection": injection}

if __name__ == "__main__":
    try:
        ACTIONS[A.action]()
    except (OSError, RuntimeError) as exc:
        print(f"Erreur : {exc}", file=sys.stderr)
        raise SystemExit(2)
