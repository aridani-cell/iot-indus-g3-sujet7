/* S05 — Jumeau numérique 3D du four industriel, sujet 7. */
(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const params = new URLSearchParams(window.location.search);
  if (params.has("groupe")) $("groupe").value = params.get("groupe");
  if (params.has("poste")) $("poste").value = params.get("poste");
  if (params.has("broker")) $("broker").value = params.get("broker");

  const PERIME_MS = 6000;
  const CONFIRMATION_MS = 3000;
  const SEUIL_TEMP = 230;
  let client = null;
  let BASE = "";
  let GROUPE = "";
  let pendingCommand = null;
  const pendingPings = new Map();
  let pingSamples = [];
  let pingLost = 0;
  const logs = [];
  const seqByTopic = { temp: null, hum: null, porte: null };
  const J = {
    t: null, h: null, porte: null, vu: null, etat: "inconnu", marche: "OFF",
    seq: null, perdus: 0, refus: 0, defaut: "", faults: {}, alarmTemp: false,
    alarmPorte: false, latence: null, redemarrages: 0, ack: null
  };
  const model = { doorPivot: null, doorMat: null, ovenMat: null, interior: null, coil: null, fan: null, beacon: null, beaconMat: null, statusLamp: null, statusMat: null };

  const sceneEl = $("scene");
  let scene, camera, renderer, clock;
  initScene();
  bindUi();
  renderLoop();
  updateDisplay();
  window.setInterval(updateDisplay, 200);

  function log(topic, payload, retained = false) {
    const ts = new Date();
    logs.push({ ts: ts.toISOString(), topic, payload: String(payload), retained });
    if (logs.length > 4000) logs.shift();
    const line = `${ts.toLocaleTimeString()}  ${topic.padEnd(12)} ${String(payload).slice(0, 190)}${retained ? "  (retenu)" : ""}`;
    const box = $("journal");
    box.textContent = (box.textContent + line + "\n").slice(-14000);
    box.scrollTop = box.scrollHeight;
  }

  function setState(kind, title, reason) {
    $("state").className = `state ${kind}`;
    $("state").textContent = title;
    $("lastReason").textContent = reason ? `Raison : ${reason}` : "";
  }

  function refusal(field, reason) {
    J.refus += 1;
    J.faults[field] = reason;
    J.defaut = Object.entries(J.faults).map(([key, value]) => `${key}: ${value}`).join(" · ");
    log(field, `REFUS : ${reason}`);
    updateDisplay();
  }

  function updateSequence(field, value) {
    const old = seqByTopic[field];
    if (Number.isInteger(old)) {
      if (value > old + 1) {
        const gap = value - old - 1;
        J.perdus += gap;
        log("seq", `${gap} mesure(s) perdue(s) sur ${field} : ${old} -> ${value}`);
      } else if (value < old) {
        J.redemarrages += 1;
        log("seq", `ESP32 redémarré : ${old} -> ${value} (${field})`);
      }
    }
    seqByTopic[field] = value;
    J.seq = value;
  }

  function handleMeasurement(field, text, retained) {
    if (retained) { log(field, "mesure retenue ignorée"); return; }
    J.vu = Date.now();
    let m;
    try { m = JSON.parse(text); }
    catch (_) { refusal(field, "JSON illisible"); return; }
    if (!m || typeof m !== "object" || Array.isArray(m)) { refusal(field, "JSON non objet"); return; }
    if (m.groupe !== GROUPE) { log(field, `message ignoré (groupe ${String(m.groupe)})`); return; }
    if (m.erreur !== undefined) {
      if (m.erreur !== "lecture_capteur" || !Number.isInteger(m.seq)) { refusal(field, "trame erreur invalide"); return; }
      updateSequence(field, m.seq);
      J.faults[field] = "lecture_capteur";
      J.defaut = Object.entries(J.faults).map(([key, value]) => `${key}: ${value}`).join(" · ");
      log(field, `DÉFAUT CAPTEUR : ${field}`);
      updateDisplay();
      return;
    }
    for (const key of ["groupe", "grandeur", "valeur", "unite", "ts_ms", "seq"]) {
      if (!(key in m)) { refusal(field, `clé manquante : ${key}`); return; }
    }
    if (m.grandeur !== field) { refusal(field, "grandeur différente du topic"); return; }
    if (typeof m.valeur !== "number" || !Number.isFinite(m.valeur)) { refusal(field, "valeur non numérique"); return; }
    if (!Number.isInteger(m.ts_ms) || !Number.isInteger(m.seq)) { refusal(field, "ts_ms / seq doit être entier"); return; }
    const config = {
      temp: { unit: "C", min: 0, max: 1024 },
      hum: { unit: "%", min: 0, max: 100 },
      porte: { unit: "bool", min: 0, max: 1 }
    }[field];
    if (!config) return;
    if (m.unite !== config.unit) { refusal(field, `unité incorrecte : ${String(m.unite)}`); return; }
    if (m.valeur < config.min || m.valeur > config.max || (field === "porte" && ![0, 1].includes(m.valeur))) {
      refusal(field, `valeur hors plage [${config.min}, ${config.max}]`); return;
    }

    updateSequence(field, m.seq);
    delete J.faults[field];
    J.defaut = Object.entries(J.faults).map(([key, value]) => `${key}: ${value}`).join(" · ");
    if (field === "temp") {
      J.t = m.valeur;
      J.alarmTemp = m.valeur > SEUIL_TEMP;
    } else if (field === "hum") {
      J.h = m.valeur;
    } else {
      J.porte = m.valeur;
      if (J.porte === 1 && J.marche === "ON") J.alarmPorte = true;
      if (J.porte === 0) J.alarmPorte = false;
    }
    log(field, text);
    updateDisplay();
  }

  function onMessage(topic, payload, packet) {
    const text = payload.toString();
    const field = topic.slice(BASE.length + 1);
    log(field, text, Boolean(packet && packet.retain));
    if (field === "etat") {
      J.etat = text.trim().toLowerCase();
      updateDisplay();
      return;
    }
    if (field === "marche") {
      const value = text.trim().toUpperCase();
      if (value !== "ON" && value !== "OFF") return;
      J.marche = value;
      if (value === "ON" && J.porte === 1) J.alarmPorte = true;
      if (value === "OFF" && J.porte === 0) J.alarmPorte = false;
      if (pendingCommand && pendingCommand.expected === value) {
        clearTimeout(pendingCommand.timer);
        $("commandStatus").textContent = `Commande ${pendingCommand.commande} confirmée par /marche = ${value}`;
        pendingCommand = null;
      }
      updateDisplay();
      return;
    }
    if (field === "cmd/ack") {
      try {
        J.ack = JSON.parse(text);
        if (J.ack.accepte === false) {
          if (pendingCommand) clearTimeout(pendingCommand.timer);
          pendingCommand = null;
          $("commandStatus").textContent = `Commande refusée : ${J.ack.raison || "motif inconnu"}`;
        }
        log(field, text);
      } catch (_) { log(field, "accusé de commande illisible"); }
      updateDisplay();
      return;
    }
    if (field === "pong") {
      const p = pendingPings.get(text);
      if (p) {
        clearTimeout(p.timer);
        pendingPings.delete(text);
        p.resolve(performance.now() - p.start);
      }
      return;
    }
    if (field === "alerte/temp" || field === "alerte/porte") {
      try {
        const alert = JSON.parse(text);
        if (field.endsWith("temp")) J.alarmTemp = alert.niveau === "ALERTE";
        if (field.endsWith("porte")) J.alarmPorte = alert.niveau === "ALERTE";
      } catch (_) { /* keep the locally-derived alert status */ }
      updateDisplay();
      return;
    }
    if (["temp", "hum", "porte"].includes(field)) handleMeasurement(field, text, Boolean(packet && packet.retain));
  }

  function connect() {
    if (!window.mqtt || typeof window.mqtt.connect !== "function") {
      setState("disconnected", "BIBLIOTHÈQUE MQTT ABSENTE", "connexion Internet nécessaire pour charger MQTT.js");
      return;
    }
    if (client) { try { client.end(true); } catch (_) {} client = null; }
    const group = $("groupe").value.trim().toLowerCase();
    const poste = $("poste").value.trim().toLowerCase();
    if (!/^[a-z0-9_-]+$/.test(group) || !/^[a-z0-9_-]+$/.test(poste)) {
      setState("fault", "CONFIGURATION INVALIDE", "groupe/poste : lettres, chiffres, - ou _");
      return;
    }
    GROUPE = group.toUpperCase();
    BASE = `mundiapolis/2aci/indus/${group}/${poste}`;
    $("base").textContent = BASE;
    J.etat = "inconnu"; J.vu = null; J.defaut = ""; J.faults = {}; J.alarmTemp = false; J.alarmPorte = false;
    J.marche = "OFF"; J.t = null; J.h = null; J.porte = null;
    seqByTopic.temp = null; seqByTopic.hum = null; seqByTopic.porte = null;
    setState("wait", "CONNEXION AU BROKER…", "");
    try {
      client = window.mqtt.connect($("broker").value.trim(), {
        keepalive: 10, reconnectPeriod: 3000, connectTimeout: 10000, clean: true
      });
    } catch (err) { setState("disconnected", "JUMEAU DÉCONNECTÉ", err.message); return; }
    client.on("connect", () => {
      client.subscribe(`${BASE}/#`, { qos: 1 }, (err) => {
        if (err) log("mqtt", `abonnement échoué : ${err.message}`);
        else log("mqtt", `abonné à ${BASE}/# (QoS 1)`);
      });
      log("mqtt", `connecté au broker ${$("broker").value.trim()}`);
      updateDisplay();
    });
    client.on("message", onMessage);
    client.on("reconnect", () => { log("mqtt", "reconnexion…"); updateDisplay(); });
    client.on("offline", () => { log("mqtt", "client hors ligne"); updateDisplay(); });
    client.on("close", () => { log("mqtt", "connexion fermée"); updateDisplay(); });
    client.on("error", (err) => { log("mqtt", `erreur : ${err.message}`); updateDisplay(); });
  }

  function sendCommand(command) {
    if (!client || !client.connected) {
      $("commandStatus").textContent = "Commande impossible : jumeau non connecté au broker";
      return;
    }
    if (pendingCommand) clearTimeout(pendingCommand.timer);
    const expected = command === "START" ? "ON" : "OFF";
    pendingCommand = { expected, commande: command, timer: null };
    pendingCommand.timer = setTimeout(() => {
      $("commandStatus").textContent = `Commande ${command} NON CONFIRMÉE en ${CONFIRMATION_MS / 1000} s`;
      pendingCommand = null;
    }, CONFIRMATION_MS);
    client.publish(`${BASE}/cmd`, command, { qos: 1, retain: false });
    $("commandStatus").textContent = `Commande ${command} envoyée — attente de confirmation /marche…`;
    log("cmd", command);
  }

  async function runPings() {
    if (!client || !client.connected) { $("latence").textContent = "broker déconnecté"; return; }
    $("pings").disabled = true;
    pingSamples = []; pingLost = 0;
    for (let i = 1; i <= 20; i++) {
      const token = `${GROUPE}-${Date.now()}-${i}`;
      const rtt = await new Promise((resolve) => {
        const start = performance.now();
        const timer = setTimeout(() => { pendingPings.delete(token); resolve(null); }, 2000);
        pendingPings.set(token, { start, timer, resolve });
        client.publish(`${BASE}/ping`, token, { qos: 0, retain: false });
      });
      if (rtt === null) pingLost += 1; else pingSamples.push(rtt);
      $("pingperdus").textContent = `${pingLost} / ${i}`;
      $("latence").textContent = pingSamples.length ? `${pingSamples[pingSamples.length - 1].toFixed(1)} ms` : "en attente";
      await new Promise((resolve) => setTimeout(resolve, 250));
    }
    if (pingSamples.length) {
      const sorted = [...pingSamples].sort((a, b) => a - b);
      const avg = pingSamples.reduce((sum, value) => sum + value, 0) / pingSamples.length;
      $("latence").textContent = `min ${sorted[0].toFixed(1)} / moy ${avg.toFixed(1)} / max ${sorted[sorted.length - 1].toFixed(1)} ms`;
    } else $("latence").textContent = "aucun pong reçu";
    $("pingperdus").textContent = `${pingLost} / 20`;
    log("ping", `fin : ${pingSamples.length} reçus, ${pingLost} perdus`);
    $("pings").disabled = false;
  }

  function exportCsv() {
    const rows = [["date_utc", "topic", "payload", "retenu"]];
    for (const item of logs) rows.push([item.ts, item.topic, item.payload, item.retained ? "oui" : "non"]);
    const csv = rows.map(row => row.map(value => `"${String(value).replaceAll('"', '""')}"`).join(";")).join("\r\n");
    const blob = new Blob(["\uFEFF" + csv], { type: "text/csv;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `journal_jumeau_${$("groupe").value.toLowerCase()}.csv`;
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  }

  function updateDisplay() {
    $("temp").textContent = J.t === null ? "-- °C" : `${J.t.toFixed(1)} °C`;
    $("hum").textContent = J.h === null ? "-- %" : `${J.h.toFixed(1)} %`;
    $("porte").textContent = J.porte === null ? "inconnue" : (J.porte === 1 ? "OUVERTE" : "FERMÉE");
    $("marche").textContent = J.marche;
    $("etat").textContent = J.etat;
    $("age").textContent = J.vu === null ? "jamais" : `${((Date.now() - J.vu) / 1000).toFixed(1)} s`;
    $("seq").textContent = J.seq === null ? "--" : String(J.seq);
    $("diagnostic").textContent = `${J.perdus} / ${J.refus}`;
    const age = J.vu === null ? null : Date.now() - J.vu;
    const activeAlerts = [];
    if (J.alarmTemp || (J.t !== null && J.t > SEUIL_TEMP)) activeAlerts.push(`SURCHAUFFE : température > ${SEUIL_TEMP} °C`);
    if (J.alarmPorte || (J.porte === 1 && J.marche === "ON")) activeAlerts.push("SÉCURITÉ : porte ouverte pendant la cuisson");
    $("alerts").textContent = activeAlerts.length ? activeAlerts.join(" · ") : "Aucune alerte active.";
    $("alerts").className = activeAlerts.length ? "alerts danger" : "alerts";

    if (!client || !client.connected) setState("disconnected", "JUMEAU DÉCONNECTÉ", "connexion du PC au broker absente");
    else if (J.etat === "offline") setState("offline", "NŒUD HORS LIGNE", "testament MQTT reçu sur /etat");
    else if (age === null) setState("wait", "EN ATTENTE", "en attente des premières mesures");
    else if (age > PERIME_MS) setState("stale", "DONNÉES PÉRIMÉES", `dernière mesure il y a ${(age / 1000).toFixed(1)} s`);
    else if (J.defaut) setState("fault", "DÉFAUT CAPTEUR", J.defaut);
    else if (activeAlerts.length) setState("alert", "ALERTE FOUR", activeAlerts.join(" · "));
    else setState("normal", J.marche === "ON" ? "FOUR EN MARCHE" : "FOUR À L'ARRÊT", "mesures synchronisées avec le nœud ESP32");
    updateModel();
  }

  function colorForTemp(temp) {
    if (temp === null) return 0x808c96;
    const ratio = Math.max(0, Math.min(1, temp / SEUIL_TEMP));
    const cold = new THREE.Color(0x407c9b);
    const hot = new THREE.Color(0xe14c24);
    return cold.lerp(hot, ratio).getHex();
  }

  function updateModel() {
    if (!window.THREE || !scene) return;
    const known = client && client.connected && J.etat !== "offline" && J.vu !== null && Date.now() - J.vu <= PERIME_MS && !J.defaut;
    const tempColor = known ? colorForTemp(J.t) : 0x87939c;
    if (model.ovenMat) model.ovenMat.color.set(tempColor);
    if (model.doorMat) model.doorMat.color.set(known ? (J.porte === 1 ? 0x8b9aa5 : tempColor) : 0x87939c);
    if (model.doorPivot) model.doorPivot.rotation.y = (known && J.porte === 1) ? -1.18 : 0;
    if (model.interior) model.interior.material.emissiveIntensity = known && J.marche === "ON" ? 1.5 : 0.25;
    if (model.coil) model.coil.material.color.set(known && J.marche === "ON" ? 0xff8b2d : 0x6f7d87);
    if (model.fan) model.fan.visible = known && J.marche === "ON";
    if (model.statusMat) {
      const alert = J.alarmTemp || J.alarmPorte || (J.t !== null && J.t > SEUIL_TEMP) || (J.porte === 1 && J.marche === "ON");
      const c = !known ? 0x9b9b9b : (alert ? 0xe53935 : (J.marche === "ON" ? 0x24bd73 : 0x3683c4));
      model.statusMat.color.set(c); model.statusMat.emissive.set(c);
      model.statusMat.emissiveIntensity = alert ? (Math.sin(Date.now() / 180) > 0 ? 1.5 : 0.25) : 0.5;
    }
  }

  function initScene() {
    if (!window.THREE) {
      sceneEl.textContent = "Three.js non chargé. Vérifiez la connexion Internet ou utilisez les bibliothèques locales du kit.";
      sceneEl.style.display = "grid"; sceneEl.style.placeItems = "center"; sceneEl.style.color = "#263746";
      return;
    }
    scene = new THREE.Scene();
    scene.background = new THREE.Color(0xdce8ef);
    camera = new THREE.PerspectiveCamera(40, 1, 0.1, 100);
    camera.position.set(4.7, 3.4, 6.6); camera.lookAt(0, 1.1, 0);
    renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    sceneEl.appendChild(renderer.domElement);
    renderer.domElement.style.width = "100%"; renderer.domElement.style.height = "100%";
    clock = new THREE.Clock();
    scene.add(new THREE.HemisphereLight(0xffffff, 0x607080, 1.2));
    const key = new THREE.DirectionalLight(0xffffff, 1.35); key.position.set(4, 7, 5); key.castShadow = true; scene.add(key);
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(100, 100), new THREE.MeshStandardMaterial({ color: 0xc9d8e2, roughness: 1 }));
    floor.rotation.x = -Math.PI / 2; floor.position.y = -0.06; floor.receiveShadow = true; scene.add(floor);

    const base = new THREE.Mesh(new THREE.BoxGeometry(4.2, 0.32, 3.0), new THREE.MeshStandardMaterial({ color: 0x3d4e5c, metalness: 0.35, roughness: 0.65 }));
    base.position.y = 0.16; base.receiveShadow = true; scene.add(base);
    const ovenMat = new THREE.MeshStandardMaterial({ color: 0x407c9b, metalness: 0.38, roughness: 0.42 });
    const oven = new THREE.Mesh(new THREE.BoxGeometry(2.9, 2.25, 2.15), ovenMat);
    oven.position.set(0, 1.42, 0); oven.castShadow = true; scene.add(oven); model.ovenMat = ovenMat;

    // Cavité sombre, fond incandescent et résistances visibles dans l'ouverture.
    const cavity = new THREE.Mesh(new THREE.BoxGeometry(2.12, 1.54, 0.08), new THREE.MeshStandardMaterial({ color: 0x111820, metalness: 0.15, roughness: 0.85 }));
    cavity.position.set(0, 1.48, 1.105); scene.add(cavity);
    const innerMat = new THREE.MeshStandardMaterial({ color: 0x452414, emissive: 0xff5b12, emissiveIntensity: 0.25, roughness: 0.65 });
    const interior = new THREE.Mesh(new THREE.BoxGeometry(1.95, 1.38, 0.08), innerMat);
    interior.position.set(0, 1.48, 1.155); scene.add(interior); model.interior = interior;
    const coilMat = new THREE.MeshStandardMaterial({ color: 0x6f7d87, emissive: 0xd94b13, emissiveIntensity: 0.65, metalness: 0.4 });
    const coil = new THREE.Mesh(new THREE.TorusGeometry(0.55, 0.055, 10, 48), coilMat);
    coil.position.set(0, 1.5, 1.22); scene.add(coil); model.coil = coil;

    // Porte sur charnière : rotation synchronisée avec /porte (1 = ouverte).
    const doorPivot = new THREE.Group(); doorPivot.position.set(-1.06, 1.48, 1.19); scene.add(doorPivot); model.doorPivot = doorPivot;
    const doorMat = new THREE.MeshStandardMaterial({ color: 0x407c9b, metalness: 0.55, roughness: 0.35 });
    const door = new THREE.Mesh(new THREE.BoxGeometry(1.9, 1.72, 0.13), doorMat);
    door.position.set(1.06, 0, 0); door.castShadow = true; doorPivot.add(door); model.doorMat = doorMat;
    const windowMesh = new THREE.Mesh(new THREE.BoxGeometry(1.16, 0.76, 0.035), new THREE.MeshPhysicalMaterial({ color: 0x9fc2d0, transparent: true, opacity: 0.58, roughness: 0.12, metalness: 0.25 }));
    windowMesh.position.set(1.06, 0.08, 0.085); doorPivot.add(windowMesh);
    const handle = new THREE.Mesh(new THREE.BoxGeometry(0.10, 0.55, 0.16), new THREE.MeshStandardMaterial({ color: 0xe2e8ed, metalness: 0.8, roughness: 0.2 }));
    handle.position.set(1.78, -0.05, 0.13); doorPivot.add(handle);

    // Tableau de commande, voyant d'état et affichage décoratif.
    const controlPanel = new THREE.Mesh(new THREE.BoxGeometry(0.82, 0.45, 0.12), new THREE.MeshStandardMaterial({ color: 0x172533, metalness: 0.3 }));
    controlPanel.position.set(0.86, 2.52, 1.12); scene.add(controlPanel);
    const display = new THREE.Mesh(new THREE.BoxGeometry(0.48, 0.19, 0.025), new THREE.MeshStandardMaterial({ color: 0x44c5c8, emissive: 0x14787b, emissiveIntensity: 0.65 }));
    display.position.set(0.86, 2.55, 1.19); scene.add(display);
    const lampPole = new THREE.Mesh(new THREE.CylinderGeometry(0.055, 0.055, 0.75, 16), new THREE.MeshStandardMaterial({ color: 0x303d48, metalness: 0.55 }));
    lampPole.position.set(-1.85, 2.02, -0.65); scene.add(lampPole);
    const statusMat = new THREE.MeshStandardMaterial({ color: 0x3683c4, emissive: 0x143c5e, emissiveIntensity: 0.5 });
    const lamp = new THREE.Mesh(new THREE.SphereGeometry(0.18, 24, 24), statusMat); lamp.position.set(-1.85, 2.48, -0.65); scene.add(lamp);
    model.statusMat = statusMat;

    // Pieds et petites roues de manutention.
    for (const x of [-1.25, 1.25]) for (const z of [-0.95, 0.95]) {
      const leg = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.25, 0.18), new THREE.MeshStandardMaterial({ color: 0x657887, metalness: 0.5 }));
      leg.position.set(x, 0.42, z); scene.add(leg);
    }
    resizeScene(); window.addEventListener("resize", resizeScene);
  }

  function resizeScene() {
    if (!renderer || !camera) return;
    const width = sceneEl.clientWidth, height = sceneEl.clientHeight;
    if (!width || !height) return;
    renderer.setSize(width, height, false);
    camera.aspect = width / height; camera.updateProjectionMatrix();
  }

  function renderLoop() {
    requestAnimationFrame(renderLoop);
    if (!renderer || !scene || !clock) return;
    const dt = Math.min(clock.getDelta(), 0.05);
    if (model.coil && J.marche === "ON") model.coil.rotation.z += dt * 0.5;
    updateModel();
    renderer.render(scene, camera);
  }

  function bindUi() {
    $("connectBtn").addEventListener("click", connect);
    $("start").addEventListener("click", () => sendCommand("START"));
    $("stop").addEventListener("click", () => sendCommand("STOP"));
    $("pings").addEventListener("click", runPings);
    $("csv").addEventListener("click", exportCsv);
  }

  log("sys", "jumeau S05 prêt — connectez le broker puis le nœud ou le simulateur");
})();
