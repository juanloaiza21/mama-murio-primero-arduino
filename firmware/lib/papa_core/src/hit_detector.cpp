#include "hit_detector.h"
#include "settings.h"

namespace papa {

static uint16_t clamp16(uint32_t v, uint16_t lo, uint16_t hi) {
  return static_cast<uint16_t>(v < lo ? lo : (v > hi ? hi : v));
}

HitDetector::HitDetector()
    : threshold_(kDefaultSettings.threshold),
      lockMs_(kDefaultSettings.lockMs),
      windowMs_(kDefaultSettings.windowMs),
      state_(State::kArmed),
      initialized_(false),
      windowStart_(0),
      lockStart_(0) {
  for (uint8_t i = 0; i < kNumSensors; ++i) {
    base256_[i] = 0;
    peak_[i] = 0;
  }
}

void HitDetector::configure(uint16_t threshold, uint16_t lockMs, uint16_t windowMs) {
  threshold_ = clamp16(threshold, kThresholdMin, kThresholdMax);
  lockMs_ = clamp16(lockMs, kLockMin, kLockMax);
  windowMs_ = clamp16(windowMs, kWindowMin, kWindowMax);
}

void HitDetector::reset() {
  state_ = State::kArmed;
  initialized_ = false;
  for (uint8_t i = 0; i < kNumSensors; ++i) {
    base256_[i] = 0;
    peak_[i] = 0;
  }
}

uint16_t HitDetector::baseline(uint8_t channel) const {
  if (channel >= kNumSensors) return 0;
  return static_cast<uint16_t>(base256_[channel] >> 8);
}

// Cuentas por encima de la línea base (nunca negativo).
uint16_t HitDetector::signalOver(uint16_t raw, int32_t base256) const {
  const int32_t d = (static_cast<int32_t>(raw) << 8) - base256;
  if (d <= 0) return 0;
  const int32_t counts = d >> 8;
  return static_cast<uint16_t>(counts > 1023 ? 1023 : counts);
}

void HitDetector::trackBaseline(const uint16_t raw[kNumSensors]) {
  for (uint8_t i = 0; i < kNumSensors; ++i) {
    const int32_t target = static_cast<int32_t>(raw[i]) << 8;
    base256_[i] += (target - base256_[i]) >> kBaselineShift;
  }
}

bool HitDetector::update(const uint16_t raw[kNumSensors], uint32_t nowMs, HitEvent& out) {
  if (!initialized_) {
    for (uint8_t i = 0; i < kNumSensors; ++i) {
      base256_[i] = static_cast<int32_t>(raw[i]) << 8;
    }
    initialized_ = true;
  }

  uint16_t over[kNumSensors];
  bool anyOver = false;
  for (uint8_t i = 0; i < kNumSensors; ++i) {
    over[i] = signalOver(raw[i], base256_[i]);
    if (over[i] >= threshold_) anyOver = true;
  }

  if (state_ == State::kArmed) {
    if (!anyOver) {
      trackBaseline(raw);
      return false;
    }
    // Primer canal sobre el umbral: abre la ventana. La misma muestra cuenta
    // como parte de la ventana (se procesa justo abajo).
    state_ = State::kCollecting;
    windowStart_ = nowMs;
    for (uint8_t i = 0; i < kNumSensors; ++i) peak_[i] = 0;
  }

  if (state_ == State::kCollecting) {
    for (uint8_t i = 0; i < kNumSensors; ++i) {
      if (over[i] > peak_[i]) peak_[i] = over[i];
    }
    if (!elapsed(nowMs, windowStart_, windowMs_)) return false;

    // Se cerró la ventana: gana el canal de mayor pico (empate: el menor índice).
    uint8_t best = 0;
    for (uint8_t i = 1; i < kNumSensors; ++i) {
      if (peak_[i] > peak_[best]) best = i;
    }
    out.sensor = static_cast<uint8_t>(best + 1);
    out.force = peak_[best];
    state_ = State::kLocked;
    lockStart_ = nowMs;  // el tiempo muerto cuenta desde que se emite el golpe
    return true;
  }

  if (state_ == State::kLocked) {
    // La línea base no se toca: el piezo sigue «sonando».
    if (!elapsed(nowMs, lockStart_, lockMs_)) return false;
    state_ = State::kSettling;
  }

  if (state_ == State::kSettling) {
    // La línea base vuelve a seguir la señal, así un desfase permanente se
    // absorbe y el detector no se queda bloqueado para siempre.
    trackBaseline(raw);
    if (!anyOver) state_ = State::kArmed;
  }
  return false;
}

}  // namespace papa
