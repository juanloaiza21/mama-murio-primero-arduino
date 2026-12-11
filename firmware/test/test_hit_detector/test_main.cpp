// Pruebas del detector de golpes. Se corren en el PC: pio test -e native
#include <unity.h>
#include "hit_detector.h"
#include "settings.h"

using namespace papa;

void setUp() {}
void tearDown() {}

namespace {

struct Rig {
  HitDetector det;
  uint32_t t = 1000;
  int hits = 0;
  HitEvent last = {0, 0};
  uint32_t lastAt = 0;

  Rig() { det.configure(60, 250, 20); }

  // Una muestra de los cuatro canales; avanza 1 ms.
  void step(uint16_t a, uint16_t b, uint16_t c, uint16_t d) {
    const uint16_t raw[kNumSensors] = {a, b, c, d};
    HitEvent ev;
    if (det.update(raw, t, ev)) {
      ++hits;
      last = ev;
      lastAt = t;
    }
    ++t;
  }
  // `ms` muestras con los mismos valores.
  void hold(uint32_t ms, uint16_t a, uint16_t b, uint16_t c, uint16_t d) {
    for (uint32_t i = 0; i < ms; ++i) step(a, b, c, d);
  }
  void quiet(uint32_t ms) { hold(ms, 5, 5, 5, 5); }
};

}  // namespace

void test_quiet_signal_gives_no_hit() {
  Rig r;
  r.quiet(3000);
  TEST_ASSERT_EQUAL(0, r.hits);
  TEST_ASSERT_EQUAL(HitDetector::State::kArmed, r.det.state());
}

void test_single_hit_reports_sensor_and_force() {
  Rig r;
  r.quiet(500);
  const uint32_t t0 = r.t;
  r.hold(2, 5, 405, 5, 5);  // pico en PZ2
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT8(2, r.last.sensor);
  TEST_ASSERT_EQUAL_UINT16(400, r.last.force);
  // El golpe se informa al cerrarse la ventana de 20 ms.
  TEST_ASSERT_EQUAL_UINT32(t0 + 20, r.lastAt);
}

void test_every_sensor_maps_to_its_number() {
  for (uint8_t ch = 0; ch < kNumSensors; ++ch) {
    Rig r;
    r.quiet(100);
    uint16_t v[kNumSensors] = {5, 5, 5, 5};
    v[ch] = 300;
    r.hold(2, v[0], v[1], v[2], v[3]);
    r.quiet(100);
    TEST_ASSERT_EQUAL(1, r.hits);
    TEST_ASSERT_EQUAL_UINT8(ch + 1, r.last.sensor);
  }
}

void test_window_merges_sensors_and_reports_the_strongest() {
  Rig r;
  r.quiet(500);
  r.hold(2, 105, 5, 5, 5);   // PZ1 abre la ventana, pico 100
  r.quiet(5);
  r.hold(2, 5, 5, 605, 5);   // PZ3 dentro de la ventana, pico 600
  r.quiet(5);
  r.hold(2, 5, 205, 5, 5);   // PZ2, pico 200
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);  // un solo golpe
  TEST_ASSERT_EQUAL_UINT8(3, r.last.sensor);
  TEST_ASSERT_EQUAL_UINT16(600, r.last.force);
}

void test_peak_after_first_crossing_counts() {
  Rig r;
  r.quiet(500);
  r.hold(1, 70, 5, 5, 5);    // cruza el umbral con poco
  r.quiet(8);
  r.hold(1, 505, 5, 5, 5);   // el pico real llega 9 ms después
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT16(500, r.last.force);
}

void test_tie_goes_to_lowest_sensor() {
  Rig r;
  r.quiet(200);
  r.hold(2, 5, 205, 205, 5);
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT8(2, r.last.sensor);
}

void test_threshold_boundary() {
  Rig r;
  r.quiet(500);
  r.hold(3, 5 + 59, 5, 5, 5);  // 59 sobre la base: no llega
  r.quiet(300);
  TEST_ASSERT_EQUAL(0, r.hits);
  r.hold(3, 5 + 60, 5, 5, 5);  // 60: llega justo
  r.quiet(300);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT16(60, r.last.force);
}

void test_dead_time_ignores_hits_and_rearms_after() {
  Rig r;
  r.quiet(500);
  r.hold(2, 405, 5, 5, 5);   // golpe 1 → informado a los 20 ms
  r.quiet(150);              // t = +172 ms desde el golpe
  r.hold(2, 405, 5, 5, 5);   // dentro del tiempo muerto (hasta +270): se ignora
  r.quiet(300);
  TEST_ASSERT_EQUAL(1, r.hits);
  r.hold(2, 5, 405, 5, 5);   // fuera del tiempo muerto: cuenta
  r.quiet(300);
  TEST_ASSERT_EQUAL(2, r.hits);
  TEST_ASSERT_EQUAL_UINT8(2, r.last.sensor);
}

// El tiempo muerto (250 ms) se cuenta desde que se INFORMA el golpe.
void test_spike_just_inside_dead_time_is_ignored() {
  Rig r;
  r.quiet(500);
  r.hold(1, 405, 5, 5, 5);
  r.quiet(30);
  TEST_ASSERT_EQUAL(1, r.hits);
  const uint32_t reported = r.lastAt;
  while (r.t < reported + 240) r.step(5, 5, 5, 5);
  r.hold(2, 405, 5, 5, 5);  // a 240 ms del informe: todavía dentro
  r.quiet(300);
  TEST_ASSERT_EQUAL(1, r.hits);
}

void test_spike_just_after_dead_time_is_detected() {
  Rig r;
  r.quiet(500);
  r.hold(1, 405, 5, 5, 5);
  r.quiet(30);
  TEST_ASSERT_EQUAL(1, r.hits);
  const uint32_t reported = r.lastAt;
  while (r.t < reported + 252) r.step(5, 5, 5, 5);
  r.hold(2, 405, 5, 5, 5);  // a 252 ms del informe: ya fuera
  r.quiet(300);
  TEST_ASSERT_EQUAL(2, r.hits);
}

void test_sustained_signal_after_hit_does_not_retrigger() {
  Rig r;
  r.quiet(500);
  r.hold(3000, 305, 5, 5, 5);  // la señal se queda alta (p. ej. un desfase)
  TEST_ASSERT_EQUAL(1, r.hits);
  r.quiet(3000);               // y vuelve a reposo sin disparar de nuevo
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL(HitDetector::State::kArmed, r.det.state());
}

void test_detector_recovers_after_sustained_offset() {
  Rig r;
  r.quiet(500);
  r.hold(3000, 305, 5, 5, 5);
  r.hold(2000, 305, 5, 5, 5);  // la base ya absorbió el desfase
  const int before = r.hits;
  r.hold(2, 305 + 200, 5, 5, 5);
  r.quiet(400);
  TEST_ASSERT_EQUAL(before + 1, r.hits);
  TEST_ASSERT_EQUAL_UINT16(200, r.last.force);
}

void test_baseline_follows_slow_drift() {
  Rig r;
  r.quiet(100);
  // +100 cuentas en 10 s: mucho más lento que el umbral de 60.
  for (int i = 0; i < 10000; ++i) {
    const uint16_t v = static_cast<uint16_t>(5 + i / 100);
    r.step(v, 5, 5, 5);
  }
  TEST_ASSERT_EQUAL(0, r.hits);
  // La base va por detrás de la señal ≈ pendiente × 256 muestras (≈ 2,5 cuentas).
  TEST_ASSERT_UINT16_WITHIN(4, 104, r.det.baseline(0));
}

void test_force_saturates_at_1023() {
  Rig r;
  r.det.reset();
  r.hold(100, 0, 0, 0, 0);
  r.hold(2, 1023, 0, 0, 0);
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT16(1023, r.last.force);
}

void test_configurable_window() {
  Rig r;
  r.det.configure(60, 250, 50);
  r.quiet(500);
  const uint32_t t0 = r.t;
  r.hold(1, 305, 5, 5, 5);
  r.quiet(200);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT32(t0 + 50, r.lastAt);
}

void test_configurable_threshold_and_lock() {
  Rig r;
  r.det.configure(200, 100, 20);
  r.quiet(500);
  r.hold(2, 5 + 150, 5, 5, 5);  // bajo el nuevo umbral
  r.quiet(200);
  TEST_ASSERT_EQUAL(0, r.hits);
  r.hold(2, 5 + 250, 5, 5, 5);
  r.quiet(130);                  // tiempo muerto corto: 100 ms
  r.hold(2, 5 + 250, 5, 5, 5);
  r.quiet(200);
  TEST_ASSERT_EQUAL(2, r.hits);
}

void test_zero_lock_still_rearms() {
  Rig r;
  r.det.configure(60, 0, 20);
  r.quiet(500);
  r.hold(2, 305, 5, 5, 5);
  r.quiet(100);
  r.hold(2, 305, 5, 5, 5);
  r.quiet(100);
  TEST_ASSERT_EQUAL(2, r.hits);
}

void test_configure_clamps_out_of_range_values() {
  Rig r;
  r.det.configure(0, 60000, 0);  // umbral→1, lock→5000, ventana→1
  r.quiet(500);
  r.hold(2, 5 + 1, 5, 5, 5);     // umbral 1: dispara con 1 cuenta
  r.quiet(20);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT16(1, r.last.force);
  // El tiempo muerto quedó en el máximo (5000 ms): un golpe a 1 s se ignora.
  r.quiet(1000);
  r.hold(2, 5 + 300, 5, 5, 5);
  r.quiet(200);
  TEST_ASSERT_EQUAL(1, r.hits);
}

void test_works_across_millis_wraparound() {
  Rig r;
  r.t = 0xFFFFFF00u;  // 256 ms antes de la vuelta
  r.quiet(600);       // atraviesa 0xFFFFFFFF → 0
  r.hold(2, 5, 5, 405, 5);
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);
  TEST_ASSERT_EQUAL_UINT8(3, r.last.sensor);
  r.hold(2, 5, 5, 5, 405);    // y sigue detectando después
  r.quiet(400);
  TEST_ASSERT_EQUAL(2, r.hits);
  TEST_ASSERT_EQUAL_UINT8(4, r.last.sensor);
}

void test_reset_rearms_and_relearns_baseline() {
  Rig r;
  r.quiet(500);
  r.hold(2, 405, 5, 5, 5);
  r.quiet(400);
  TEST_ASSERT_EQUAL(1, r.hits);
  r.det.reset();
  TEST_ASSERT_EQUAL(HitDetector::State::kArmed, r.det.state());
  r.hold(500, 700, 700, 700, 700);  // nueva base alta: no es un golpe
  TEST_ASSERT_EQUAL(1, r.hits);     // sigue siendo solo el primero
  TEST_ASSERT_UINT16_WITHIN(1, 700, r.det.baseline(2));
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_quiet_signal_gives_no_hit);
  RUN_TEST(test_single_hit_reports_sensor_and_force);
  RUN_TEST(test_every_sensor_maps_to_its_number);
  RUN_TEST(test_window_merges_sensors_and_reports_the_strongest);
  RUN_TEST(test_peak_after_first_crossing_counts);
  RUN_TEST(test_tie_goes_to_lowest_sensor);
  RUN_TEST(test_threshold_boundary);
  RUN_TEST(test_dead_time_ignores_hits_and_rearms_after);
  RUN_TEST(test_spike_just_inside_dead_time_is_ignored);
  RUN_TEST(test_spike_just_after_dead_time_is_detected);
  RUN_TEST(test_sustained_signal_after_hit_does_not_retrigger);
  RUN_TEST(test_detector_recovers_after_sustained_offset);
  RUN_TEST(test_baseline_follows_slow_drift);
  RUN_TEST(test_force_saturates_at_1023);
  RUN_TEST(test_configurable_window);
  RUN_TEST(test_configurable_threshold_and_lock);
  RUN_TEST(test_zero_lock_still_rearms);
  RUN_TEST(test_configure_clamps_out_of_range_values);
  RUN_TEST(test_works_across_millis_wraparound);
  RUN_TEST(test_reset_rearms_and_relearns_baseline);
  return UNITY_END();
}
