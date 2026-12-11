#include "dial_decoder.h"

namespace papa {

void DialDecoder::reset() {
  count_ = 0;
  fault_ = false;
}

int8_t DialDecoder::update(bool contactOpen, uint32_t nowMs, bool enabled) {
  if (!enabled) {
    // Se sigue la línea para no contar un pulso falso al descolgar con el
    // contacto abierto, pero no se acumula nada.
    reset();
    prevOpen_ = contactOpen;
    return -1;
  }

  if (contactOpen != prevOpen_) {
    prevOpen_ = contactOpen;
    lastEdgeMs_ = nowMs;
    if (contactOpen) {
      openSinceMs_ = nowMs;
      if (!fault_ && count_ < 255) ++count_;
    } else {
      fault_ = false;  // volvió a reposo
    }
    return -1;
  }

  if (contactOpen) {
    // Un pulso normal dura ~60 ms. Mucho más es un cable suelto o un atasco.
    if (!fault_ && elapsed(nowMs, openSinceMs_, maxOpenMs_)) {
      fault_ = true;
      count_ = 0;
    }
    return -1;
  }

  // Contacto cerrado: ¿terminó el dígito?
  if (count_ > 0 && elapsed(nowMs, lastEdgeMs_, digitTimeoutMs_)) {
    const uint8_t pulses = count_;
    count_ = 0;
    if (pulses == 10) return 0;  // el 0 son 10 pulsos
    if (pulses >= 1 && pulses <= 9) return static_cast<int8_t>(pulses);
    // Más de 10 pulsos: ruido, se descarta.
  }
  return -1;
}

}  // namespace papa
