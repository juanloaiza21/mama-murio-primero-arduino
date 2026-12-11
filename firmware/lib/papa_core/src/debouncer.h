// Antirrebote por tiempo: el estado nuevo debe mantenerse `intervalMs`.
#pragma once
#include <stdint.h>
#include "timing.h"

namespace papa {

class Debouncer {
 public:
  explicit Debouncer(uint16_t intervalMs = 50) : interval_(intervalMs) {}

  // Llamar en cada vuelta del loop con la lectura cruda.
  // Devuelve true cuando el estado estable cambia, incluida la primera vez
  // que se fija (así el firmware informa el estado inicial al arrancar).
  bool update(bool raw, uint32_t nowMs);

  bool stable() const { return stable_; }
  // false hasta que la lectura se mantuvo `intervalMs` por primera vez.
  bool hasStable() const { return hasStable_; }

 private:
  uint16_t interval_;
  bool started_ = false;
  bool hasStable_ = false;
  bool stable_ = false;
  bool candidate_ = false;
  uint32_t changedAt_ = 0;
};

}  // namespace papa
