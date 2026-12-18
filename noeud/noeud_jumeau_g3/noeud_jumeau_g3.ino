// S05 — Sujet 7 : jumeau numérique d'un four industriel.
// ESP32 + sonde thermocouple MAX6675 + DHT22 (humidité) + contact de porte + LED.
// IMPORTANT : la commande START/STOP agit uniquement sur l'état de démonstration
// et la LED. Aucun élément chauffant réel n'est piloté par ce sketch.

#include <WiFi.h>
#include <PubSubClient.h>
#include "DHT.h"
#include <ctype.h>
#include <string.h>
#include <math.h>

#define LED_PIN       2
#define DHT_PIN       4
#define DOOR_PIN      21
#define TC_SCK_PIN    18
#define TC_CS_PIN     5
#define TC_SO_PIN     19
#define DHT_TYPE      DHT22
#define USE_WOKWI     1  // Mettre à 0 pour le banc réel.

#if USE_WOKWI
const char* WIFI_SSID = "Wokwi-GUEST";
const char* WIFI_PASS = "";
#else
const char* WIFI_SSID = "IoT-M31";
const char* WIFI_PASS = "REMPLACER_PAR_LE_MOT_DE_PASSE_DU_TABLEAU";
#endif

const char* MQTT_HOST = "broker.hivemq.com";
const uint16_t MQTT_PORT = 1883;
const unsigned long PERIODE_MS = 2000UL;
const float SEUIL_TEMP_C = 230.0f;

const char* GROUPE = "G3";
const char* GROUPE_ID = "g3";
const char* POSTE_ID = "four";
char BASE[100];

DHT dht(DHT_PIN, DHT_TYPE);
WiFiClient net;
PubSubClient mqtt(net);
char tTemp[120], tHum[120], tPorte[120], tCmd[120], tCmdAck[120];
char tEtat[120], tMarche[120], tPing[120], tPong[120], clientId[48];
unsigned long tPrev = 0;
unsigned long tRetryWifi = 0;
unsigned long tRetryMqtt = 0;
unsigned long seq = 0;
bool gele = false;
bool fourEnMarche = false;

// Lecture bit-bang du MAX6675 : aucune bibliothèque SPI supplémentaire requise.
// Le MAX6675 fournit une résolution de 0,25 °C et signale une sonde ouverte au bit D2.
float lireThermocoupleC() {
  uint16_t data = 0;
  digitalWrite(TC_CS_PIN, LOW);
  delayMicroseconds(2);
  for (uint8_t i = 0; i < 16; ++i) {
    digitalWrite(TC_SCK_PIN, LOW);
    delayMicroseconds(1);
    data <<= 1;
    if (digitalRead(TC_SO_PIN)) data |= 1;
    digitalWrite(TC_SCK_PIN, HIGH);
    delayMicroseconds(1);
  }
  digitalWrite(TC_CS_PIN, HIGH);
  if (data & 0x0004) return NAN; // thermocouple absent / circuit ouvert
  return ((data >> 3) & 0x0FFF) * 0.25f;
}

void publierEtatFour() {
  const char* state = fourEnMarche ? "ON" : "OFF";
  digitalWrite(LED_PIN, fourEnMarche ? HIGH : LOW);
  mqtt.publish(tMarche, state, true); // retour d'état retenu : confirmation réelle de la logique ESP32
}

void publierAck(const char* commande, bool accepte, const char* raison) {
  char payload[220];
  snprintf(payload, sizeof(payload),
    "{\"groupe\":\"%s\",\"commande\":\"%s\",\"accepte\":%s,\"etat\":\"%s\",\"raison\":\"%s\",\"ts_ms\":%lu}",
    GROUPE, commande, accepte ? "true" : "false", fourEnMarche ? "ON" : "OFF", raison, millis());
  mqtt.publish(tCmdAck, payload, false);
  Serial.printf("-> %s %s\n", tCmdAck, payload);
}

void appliquerCommande(const char* commande) {
  if (strcmp(commande, "START") == 0 || strcmp(commande, "ON") == 0) {
    if (digitalRead(DOOR_PIN) == HIGH) {
      publierAck(commande, false, "porte_ouverte");
      return;
    }
    float t = lireThermocoupleC();
    if (isnan(t)) {
      publierAck(commande, false, "defaut_sonde_temperature");
      return;
    }
    if (t > SEUIL_TEMP_C) {
      publierAck(commande, false, "temperature_superieure_230C");
      return;
    }
    fourEnMarche = true;
    publierEtatFour();
    publierAck(commande, true, "OK");
  } else if (strcmp(commande, "STOP") == 0 || strcmp(commande, "OFF") == 0) {
    fourEnMarche = false;
    publierEtatFour();
    publierAck(commande, true, "OK");
  } else if (strcmp(commande, "FREEZE") == 0) {
    gele = true;
    publierAck(commande, true, "publications_suspendues");
  } else if (strcmp(commande, "RUN") == 0) {
    gele = false;
    publierAck(commande, true, "publications_reprises");
  } else {
    publierAck(commande, false, "commande_inconnue");
  }
}

void onMessage(char* topic, byte* payload, unsigned int len) {
  if (strcmp(topic, tPing) == 0) {
    mqtt.publish(tPong, payload, len, false); // écho exact du jeton
    return;
  }
  if (strcmp(topic, tCmd) != 0) return;
  char msg[48] = {0};
  unsigned int n = (len < sizeof(msg) - 1) ? len : sizeof(msg) - 1;
  memcpy(msg, payload, n);
  // Supprimer les espaces / retours chariot en début et fin de commande
  char* start = msg;
  while (*start && isspace((unsigned char)*start)) ++start;
  char* end = start + strlen(start);
  while (end > start && isspace((unsigned char)*(end - 1))) *(--end) = '\0';
  for (char* p = start; *p; ++p) *p = (char)toupper((unsigned char)*p);
  Serial.printf("<- %s : %s\n", topic, start);
  appliquerCommande(start);
}

void publierMesure(const char* topic, const char* grandeur, float valeur, const char* unite) {
  char payload[220];
  snprintf(payload, sizeof(payload),
    "{\"groupe\":\"%s\",\"grandeur\":\"%s\",\"valeur\":%.2f,\"unite\":\"%s\",\"ts_ms\":%lu,\"seq\":%lu}",
    GROUPE, grandeur, valeur, unite, millis(), seq);
  bool ok = mqtt.publish(topic, payload, false);
  Serial.printf("-> %s %s%s\n", topic, payload, ok ? "" : " (ECHEC)");
}

void publierMesureEntiere(const char* topic, const char* grandeur, int valeur, const char* unite) {
  char payload[220];
  snprintf(payload, sizeof(payload),
    "{\"groupe\":\"%s\",\"grandeur\":\"%s\",\"valeur\":%d,\"unite\":\"%s\",\"ts_ms\":%lu,\"seq\":%lu}",
    GROUPE, grandeur, valeur, unite, millis(), seq);
  bool ok = mqtt.publish(topic, payload, false);
  Serial.printf("-> %s %s%s\n", topic, payload, ok ? "" : " (ECHEC)");
}

void publierErreurCapteur(const char* topic) {
  char payload[120];
  snprintf(payload, sizeof(payload), "{\"groupe\":\"%s\",\"erreur\":\"lecture_capteur\",\"seq\":%lu}", GROUPE, seq);
  mqtt.publish(topic, payload, false);
  Serial.printf("-> %s %s\n", topic, payload);
}

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  Serial.print("Connexion Wi-Fi");
  unsigned long t0 = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - t0 < 15000UL) {
    delay(500);
    Serial.print('.');
  }
  if (WiFi.status() == WL_CONNECTED) {
    Serial.printf("\nIP %s RSSI %d dBm (%lu ms)\n", WiFi.localIP().toString().c_str(), WiFi.RSSI(), millis() - t0);
  } else {
    Serial.println("\nWi-Fi ECHEC -> nouvel essai automatique");
  }
}

bool connectMQTT() {
  Serial.printf("MQTT %s:%u ... ", MQTT_HOST, MQTT_PORT);
  if (!mqtt.connect(clientId, tEtat, 1, true, "offline")) {
    Serial.printf("échec rc=%d\n", mqtt.state());
    return false;
  }
  mqtt.publish(tEtat, "online", true);
  mqtt.subscribe(tCmd, 1);
  mqtt.subscribe(tPing, 0);
  publierEtatFour();
  Serial.println("OK");
  return true;
}

void setup() {
  Serial.begin(115200);
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  pinMode(DOOR_PIN, INPUT_PULLUP); // contact fermé -> LOW ; porte ouverte -> HIGH
  pinMode(TC_SCK_PIN, OUTPUT);
  pinMode(TC_CS_PIN, OUTPUT);
  pinMode(TC_SO_PIN, INPUT);
  digitalWrite(TC_SCK_PIN, HIGH);
  digitalWrite(TC_CS_PIN, HIGH);
  dht.begin();

  snprintf(BASE, sizeof(BASE), "mundiapolis/2aci/indus/%s/%s", GROUPE_ID, POSTE_ID);
  snprintf(tTemp, sizeof(tTemp), "%s/temp", BASE);
  snprintf(tHum, sizeof(tHum), "%s/hum", BASE);
  snprintf(tPorte, sizeof(tPorte), "%s/porte", BASE);
  snprintf(tCmd, sizeof(tCmd), "%s/cmd", BASE);
  snprintf(tCmdAck, sizeof(tCmdAck), "%s/cmd/ack", BASE);
  snprintf(tEtat, sizeof(tEtat), "%s/etat", BASE);
  snprintf(tMarche, sizeof(tMarche), "%s/marche", BASE);
  snprintf(tPing, sizeof(tPing), "%s/ping", BASE);
  snprintf(tPong, sizeof(tPong), "%s/pong", BASE);
  snprintf(clientId, sizeof(clientId), "mundia-%s-%06lx", GROUPE, (unsigned long)(ESP.getEfuseMac() & 0xFFFFFF));

  Serial.printf("Noeud %s - racine %s\n", GROUPE, BASE);
  Serial.println("Sonde température : MAX6675 / thermocouple type K ; humidité : DHT22 ; porte : GPIO21.");
  Serial.println("Sécurité : START/STOP ne commande qu'un état de démonstration et la LED GPIO2.");
  connectWiFi();
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onMessage);
  mqtt.setKeepAlive(15);
  mqtt.setBufferSize(512);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED && millis() - tRetryWifi > 10000UL) {
    tRetryWifi = millis();
    WiFi.disconnect();
    WiFi.begin(WIFI_SSID, WIFI_PASS);
    Serial.println("Wi-Fi perdu -> reconnexion");
  }
  if (WiFi.status() == WL_CONNECTED && !mqtt.connected() && millis() - tRetryMqtt > 5000UL) {
    tRetryMqtt = millis();
    connectMQTT();
  }
  mqtt.loop();
  if (millis() - tPrev < PERIODE_MS) return;
  tPrev = millis();
  ++seq;
  if (gele || !mqtt.connected()) return;

  float temperature = lireThermocoupleC();
  float humidite = dht.readHumidity();
  int porte = (digitalRead(DOOR_PIN) == HIGH) ? 1 : 0;

  if (isnan(temperature)) publierErreurCapteur(tTemp);
  else publierMesure(tTemp, "temp", temperature, "C");
  if (isnan(humidite)) publierErreurCapteur(tHum);
  else publierMesure(tHum, "hum", humidite, "%");
  publierMesureEntiere(tPorte, "porte", porte, "bool");

  // Interverrouillage : le four de démonstration s'arrête si la porte s'ouvre
  // pendant la marche ou si la température dépasse 230 °C.
  if (fourEnMarche && (porte == 1 || isnan(temperature) || temperature > SEUIL_TEMP_C)) {
    const char* reason = (porte == 1) ? "porte_ouverte_pendant_cuisson" :
                         (isnan(temperature) ? "defaut_sonde_temperature" : "surchauffe_superieure_230C");
    fourEnMarche = false;
    publierEtatFour();
    publierAck("AUTO_STOP", true, reason);
    Serial.printf("INTERVERROUILLAGE : arrêt automatique (%s)\n", reason);
  }
}
