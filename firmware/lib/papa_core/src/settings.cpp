#include "settings.h"

namespace papa {

bool is_valid_threshold(uint32_t v) { return v >= kThresholdMin && v <= kThresholdMax; }
// kLockMin es 0 y v es sin signo: solo hace falta comprobar el máximo.
bool is_valid_lock(uint32_t v) { return v <= kLockMax; }
bool is_valid_window(uint32_t v) { return v >= kWindowMin && v <= kWindowMax; }

bool settings_valid(const Settings& s) {
  return is_valid_threshold(s.threshold) && is_valid_lock(s.lockMs) &&
         is_valid_window(s.windowMs);
}

// XOR de los 9 primeros bytes, más una constante para que un bloque de ceros
// (EEPROM borrada = 0xFF o vacía = 0x00) nunca salga como válido por azar.
static uint8_t checksum(const uint8_t* b) {
  uint8_t c = 0xA5;
  for (size_t i = 0; i < kSettingsBlobSize - 1; ++i) c ^= b[i];
  return c;
}

static void put16(uint8_t* p, uint16_t v) {
  p[0] = static_cast<uint8_t>(v & 0xFF);
  p[1] = static_cast<uint8_t>(v >> 8);
}

static uint16_t get16(const uint8_t* p) {
  return static_cast<uint16_t>(p[0] | (static_cast<uint16_t>(p[1]) << 8));
}

void settings_encode(const Settings& s, uint8_t out[kSettingsBlobSize]) {
  put16(out + 0, kSettingsMagic);
  out[2] = kSettingsVersion;
  put16(out + 3, s.threshold);
  put16(out + 5, s.lockMs);
  put16(out + 7, s.windowMs);
  out[9] = checksum(out);
}

bool settings_decode(const uint8_t in[kSettingsBlobSize], Settings& out) {
  if (get16(in + 0) != kSettingsMagic) return false;
  if (in[2] != kSettingsVersion) return false;
  if (in[9] != checksum(in)) return false;
  Settings s;
  s.threshold = get16(in + 3);
  s.lockMs = get16(in + 5);
  s.windowMs = get16(in + 7);
  if (!settings_valid(s)) return false;
  out = s;
  return true;
}

}  // namespace papa
