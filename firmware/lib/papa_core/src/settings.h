// Parámetros ajustables por serial y su formato en EEPROM.
// Lógica pura: no toca hardware, se prueba con `pio test -e native`.
#pragma once
#include <stddef.h>
#include <stdint.h>

namespace papa {

struct Settings {
  uint16_t threshold;  // umbral de golpe, en cuentas ADC sobre la línea base
  uint16_t lockMs;     // tiempo muerto tras cada golpe
  uint16_t windowMs;   // ventana en la que varios piezos cuentan como un golpe
};

// Rangos aceptados (los mismos que documenta docs/protocol.md).
constexpr uint16_t kThresholdMin = 1;
constexpr uint16_t kThresholdMax = 1023;
constexpr uint16_t kLockMin = 0;
constexpr uint16_t kLockMax = 5000;
constexpr uint16_t kWindowMin = 1;
constexpr uint16_t kWindowMax = 200;

// Valores por defecto cuando la EEPROM no tiene nada válido.
constexpr Settings kDefaultSettings = {60, 250, 20};

bool is_valid_threshold(uint32_t v);
bool is_valid_lock(uint32_t v);
bool is_valid_window(uint32_t v);
bool settings_valid(const Settings& s);

// --- Formato en EEPROM (10 bytes, little-endian) -------------------------
//   0-1 magic 0x504D | 2 version | 3-4 thr | 5-6 lock | 7-8 win | 9 check
constexpr uint16_t kSettingsMagic = 0x504D;
constexpr uint8_t kSettingsVersion = 1;
constexpr size_t kSettingsBlobSize = 10;

void settings_encode(const Settings& s, uint8_t out[kSettingsBlobSize]);

// Devuelve false (y no toca `out`) si el magic, la versión, el checksum o
// algún rango no coinciden.
bool settings_decode(const uint8_t in[kSettingsBlobSize], Settings& out);

}  // namespace papa
