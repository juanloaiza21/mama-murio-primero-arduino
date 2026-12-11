// Decodificador del disco de marcar por conteo de pulsos.
//
// En reposo el contacto está CERRADO. Cada pulso lo ABRE. Como los contactos
// N1/N2 no están cableados, el dígito termina cuando el contacto lleva
// `digitTimeoutMs` cerrado desde el último pulso.
#pragma once
#include <stdint.h>
#include "timing.h"

namespace papa {

class DialDecoder {
 public:
  explicit DialDecoder(uint16_t digitTimeoutMs = 300, uint16_t maxOpenMs = 200)
      : digitTimeoutMs_(digitTimeoutMs), maxOpenMs_(maxOpenMs) {}

  // contactOpen: el contacto de pulsos está abierto (ya con antirrebote).
  // enabled:     false = teléfono colgado; se descarta cualquier dígito a medias.
  // Devuelve el dígito 0 a 9 cuando termina, o -1 si no hay ninguno.
  int8_t update(bool contactOpen, uint32_t nowMs, bool enabled);

  void reset();
  uint8_t pulseCount() const { return count_; }

 private:
  uint16_t digitTimeoutMs_;
  uint16_t maxOpenMs_;
  bool prevOpen_ = false;
  bool fault_ = false;  // contacto abierto demasiado tiempo: se ignora hasta cerrar
  uint8_t count_ = 0;
  uint32_t lastEdgeMs_ = 0;
  uint32_t openSinceMs_ = 0;
};

}  // namespace papa
