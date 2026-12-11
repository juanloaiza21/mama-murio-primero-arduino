// Utilidades de tiempo para la lógica pura.
#pragma once
#include <stdint.h>

namespace papa {

// ¿Pasaron al menos `interval` ms desde `since`?
// La resta sin signo es correcta aunque millis() dé la vuelta (cada ~49,7 días).
inline bool elapsed(uint32_t now, uint32_t since, uint32_t interval) {
  return static_cast<uint32_t>(now - since) >= interval;
}

}  // namespace papa
