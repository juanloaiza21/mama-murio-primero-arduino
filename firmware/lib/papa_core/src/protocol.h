// Formato de los mensajes Arduino -> TouchDesigner (ver docs/protocol.md).
// Todos terminan en '\n' y llevan además un '\0' para poder probarlos como texto.
#pragma once
#include <stddef.h>
#include <stdint.h>
#include "settings.h"

namespace papa {

// Mensajes fijos.
extern const char kMsgReady[];  // "READY\n"
extern const char kMsgHb[];     // "HB\n"
extern const char kMsgUp[];     // "UP\n"
extern const char kMsgDown[];   // "DOWN\n"

// Constructor de mensajes con control de tamaño: si algo no cabe, finish()
// devuelve 0 y el buffer queda vacío.
class MsgBuilder {
 public:
  MsgBuilder(char* buf, size_t cap) : buf_(buf), cap_(cap) {}
  MsgBuilder& str(const char* s);
  MsgBuilder& ch(char c);
  MsgBuilder& num(uint32_t v);
  // Agrega '\n' y '\0'. Devuelve la longitud (sin el '\0'), o 0 si no cupo.
  size_t finish();

 private:
  char* buf_;
  size_t cap_;
  size_t len_ = 0;
  bool ok_ = true;
};

size_t format_hit(char* buf, size_t cap, uint8_t sensor, uint16_t force);
size_t format_dial(char* buf, size_t cap, uint8_t digit);
size_t format_raw(char* buf, size_t cap, const uint16_t values[4]);
size_t format_cfg(char* buf, size_t cap, const Settings& s);

}  // namespace papa
