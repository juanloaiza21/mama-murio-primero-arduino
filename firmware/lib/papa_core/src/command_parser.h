// Entrada serial: arma líneas, las interpreta y aplica los comandos.
// Lógica pura, sin Serial ni EEPROM.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include "settings.h"

namespace papa {

// --- Armado de líneas ----------------------------------------------------
enum class LineStatus : uint8_t {
  kNone,      // todavía no hay línea completa
  kComplete,  // hay una línea completa en line()
  kOverflow   // la línea no cabía; se descartó hasta el próximo terminador
};

class LineBuffer {
 public:
  static constexpr size_t kCapacity = 32;  // incluye el '\0'

  // '\n', '\r' o '\r\n' terminan la línea. Las líneas vacías se ignoran.
  LineStatus push(char c);
  // Válida hasta el siguiente push().
  const char* line() const { return buf_; }

 private:
  char buf_[kCapacity] = {0};
  size_t len_ = 0;
  bool overflow_ = false;
  bool consumed_ = false;
};

// --- Interpretación -------------------------------------------------------
enum class CmdType : uint8_t { kNone, kThr, kLock, kWin, kSave, kRaw, kGet, kInvalid };

struct Command {
  CmdType type;
  uint32_t value;  // saturado en 65535; el rango se valida al aplicar
};

// `line` es texto terminado en '\0' y sin salto de línea.
Command parse_command(const char* line);

// --- Aplicación -----------------------------------------------------------
struct HandlerResult {
  bool settingsChanged = false;  // hay que reconfigurar el detector
  bool saveRequested = false;    // hay que escribir la EEPROM ANTES de enviar la respuesta
  bool rawChanged = false;
};

class CommandHandler {
 public:
  explicit CommandHandler(Settings* settings) : settings_(settings) {}

  // Interpreta y aplica una línea. Escribe la respuesta (con '\n') en `reply`;
  // si no hay respuesta, `reply` queda vacío.
  HandlerResult handle(const char* line, char* reply, size_t cap);

  bool rawMode() const { return rawMode_; }

 private:
  Settings* settings_;
  bool rawMode_ = false;
};

}  // namespace papa
