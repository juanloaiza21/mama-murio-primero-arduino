// Detector de golpes con cuatro piezos.
// Lógica pura: recibe lecturas ADC y la hora; no toca hardware.
#pragma once
#include <stdint.h>
#include "timing.h"

namespace papa {

constexpr uint8_t kNumSensors = 4;

struct HitEvent {
  uint8_t sensor;  // 1 a 4 (PZ1 a PZ4)
  uint16_t force;  // 0 a 1023: pico de la señal sobre la línea base
};

class HitDetector {
 public:
  enum class State : uint8_t {
    kArmed,       // esperando un golpe; la línea base se va ajustando
    kCollecting,  // ventana abierta: se guarda el pico de cada canal
    kLocked,      // tiempo muerto: se ignora todo
    kSettling     // tiempo muerto cumplido; falta que la señal baje del umbral
  };

  HitDetector();

  // Se aplica de inmediato. Los valores se recortan a los rangos válidos.
  void configure(uint16_t threshold, uint16_t lockMs, uint16_t windowMs);

  // Vuelve a armar el detector y descarta la línea base.
  void reset();

  // Procesa una lectura de los cuatro canales. Devuelve true UNA vez por golpe,
  // cuando se cierra la ventana, y entonces `out` trae el sensor y la fuerza.
  bool update(const uint16_t raw[kNumSensors], uint32_t nowMs, HitEvent& out);

  State state() const { return state_; }
  uint16_t baseline(uint8_t channel) const;  // channel 0 a 3, en cuentas ADC

 private:
  // La línea base guarda 8 bits fraccionarios para que la media móvil
  // converja hasta 1 cuenta sin quedarse pegada por el redondeo.
  static constexpr uint8_t kBaselineShift = 8;  // ≈ 256 muestras

  uint16_t signalOver(uint16_t raw, int32_t base256) const;
  void trackBaseline(const uint16_t raw[kNumSensors]);

  uint16_t threshold_;
  uint16_t lockMs_;
  uint16_t windowMs_;
  State state_;
  bool initialized_;
  int32_t base256_[kNumSensors];
  uint16_t peak_[kNumSensors];
  uint32_t windowStart_;
  uint32_t lockStart_;
};

}  // namespace papa
