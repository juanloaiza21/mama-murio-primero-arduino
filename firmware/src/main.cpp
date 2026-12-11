// «Mi papá murió primero» — firmware del Arduino Uno.
//
// El Arduino solo manda eventos por USB serial; TouchDesigner decide todo.
// Aquí solo hay código que toca hardware (pines, Serial, EEPROM, millis()).
// La lógica está en lib/papa_core y se prueba en el PC.
//
// Regla de oro: nada de delay(). El loop corre a ~1 kHz leyendo los cuatro
// piezos en cada vuelta.

#include <Arduino.h>
#include <EEPROM.h>
#include <string.h>

#include "command_parser.h"
#include "config.h"
#include "debouncer.h"
#include "dial_decoder.h"
#include "hit_detector.h"
#include "protocol.h"
#include "settings.h"

using namespace papa;

static Settings settings = kDefaultSettings;
static HitDetector detector;
static Debouncer hookDebouncer(HOOK_DEBOUNCE_MS);
static Debouncer dialDebouncer(DIAL_DEBOUNCE_MS);
static DialDecoder dialDecoder(DIAL_DIGIT_TIMEOUT_MS, DIAL_MAX_OPEN_MS);
static LineBuffer rxLine;
static CommandHandler commands(&settings);

static bool hookUp = false;  // estado estable del colgador (false hasta que se fije)

static uint32_t lastHeartbeatMs = 0;
static uint32_t lastRawMs = 0;
static uint32_t ledOnAtMs = 0;
static bool ledOn = false;
static uint16_t rawPeak[kNumSensors];

// ---- Salida serial ------------------------------------------------------------
static void sendBuffer(const char* buf, size_t len) {
  if (len > 0) Serial.write(reinterpret_cast<const uint8_t*>(buf), len);
}

static void sendText(const char* text) {  // text ya incluye el '\n'
  Serial.write(reinterpret_cast<const uint8_t*>(text), strlen(text));
}

// ---- EEPROM -------------------------------------------------------------------
static void loadSettings() {
  uint8_t blob[kSettingsBlobSize];
  for (size_t i = 0; i < kSettingsBlobSize; ++i) blob[i] = EEPROM.read(EEPROM_ADDR + i);
  Settings loaded;
  settings = settings_decode(blob, loaded) ? loaded : kDefaultSettings;
}

static void saveSettings() {
  uint8_t blob[kSettingsBlobSize];
  settings_encode(settings, blob);
  // update() solo escribe los bytes que cambian: menos desgaste y menos bloqueo.
  for (size_t i = 0; i < kSettingsBlobSize; ++i) EEPROM.update(EEPROM_ADDR + i, blob[i]);
}

static void applySettings() {
  detector.configure(settings.threshold, settings.lockMs, settings.windowMs);
}

// ---- Piezos -------------------------------------------------------------------
static void readPiezos(uint16_t out[kNumSensors]) {
  for (uint8_t i = 0; i < kNumSensors; ++i) {
#if ADC_DUMMY_READ
    (void)analogRead(PIEZO_PINS[i]);  // lectura de descarte: ver config.h
#endif
    out[i] = static_cast<uint16_t>(analogRead(PIEZO_PINS[i]));
  }
}

static void clearRawPeak() {
  for (uint8_t i = 0; i < kNumSensors; ++i) rawPeak[i] = 0;
}

// ---- setup / loop -------------------------------------------------------------
void setup() {
  Serial.begin(SERIAL_BAUD);
  pinMode(PIN_HOOK, INPUT_PULLUP);
  pinMode(PIN_DIAL, INPUT_PULLUP);
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);

  loadSettings();
  applySettings();
  clearRawPeak();

  const uint32_t now = millis();
  lastHeartbeatMs = now;
  lastRawMs = now;

  sendText(kMsgReady);
  // El estado del colgador se informa en cuanto el antirrebote lo fija (~50 ms).
}

void loop() {
  const uint32_t now = millis();
  char msg[48];

  // 1. Piezos: se leen los cuatro en cada vuelta.
  uint16_t raw[kNumSensors];
  readPiezos(raw);
  if (commands.rawMode()) {
    for (uint8_t i = 0; i < kNumSensors; ++i) {
      if (raw[i] > rawPeak[i]) rawPeak[i] = raw[i];
    }
  }
  HitEvent hit;
  if (detector.update(raw, now, hit)) {
    sendBuffer(msg, format_hit(msg, sizeof msg, hit.sensor, hit.force));
    digitalWrite(PIN_LED, HIGH);
    ledOn = true;
    ledOnAtMs = now;
  }

  // 2. Colgador.
  const bool hookRaw = (digitalRead(PIN_HOOK) == HOOK_UP_LEVEL);
  if (hookDebouncer.update(hookRaw, now)) {
    hookUp = hookDebouncer.stable();
    sendText(hookUp ? kMsgUp : kMsgDown);
  }

  // 3. Disco: solo emite DIAL con el teléfono descolgado.
  dialDebouncer.update(digitalRead(PIN_DIAL) == DIAL_OPEN_LEVEL, now);
  const int8_t digit = dialDecoder.update(dialDebouncer.stable(), now, hookUp);
  if (digit >= 0) {
    sendBuffer(msg, format_dial(msg, sizeof msg, static_cast<uint8_t>(digit)));
  }

  // 4. Comandos desde TouchDesigner.
  while (Serial.available() > 0) {
    const LineStatus st = rxLine.push(static_cast<char>(Serial.read()));
    if (st == LineStatus::kNone) continue;

    char reply[48];
    if (st == LineStatus::kOverflow) {
      MsgBuilder(reply, sizeof reply).str("ERR,SYNTAX").finish();
    } else {
      const HandlerResult r = commands.handle(rxLine.line(), reply, sizeof reply);
      if (r.settingsChanged) applySettings();
      if (r.rawChanged) {
        clearRawPeak();
        lastRawMs = now;
      }
      if (r.saveRequested) saveSettings();  // bloquea unos ms; es lo único que lo hace
    }
    sendText(reply);
  }

  // 5. Latido (HB) y modo crudo (RAW).
  if (elapsed(now, lastHeartbeatMs, HEARTBEAT_MS)) {
    lastHeartbeatMs += HEARTBEAT_MS;  // sin deriva
    if (elapsed(now, lastHeartbeatMs, HEARTBEAT_MS)) lastHeartbeatMs = now;  // se atrasó mucho
    sendText(kMsgHb);
  }

  if (commands.rawMode() && elapsed(now, lastRawMs, RAW_PERIOD_MS)) {
    lastRawMs = now;
#if RAW_PEAK_HOLD
    sendBuffer(msg, format_raw(msg, sizeof msg, rawPeak));
#else
    sendBuffer(msg, format_raw(msg, sizeof msg, raw));
#endif
    clearRawPeak();
  }

  // 6. LED: se apaga solo, sin delay().
  if (ledOn && elapsed(now, ledOnAtMs, LED_PULSE_MS)) {
    digitalWrite(PIN_LED, LOW);
    ledOn = false;
  }
}
