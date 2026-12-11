#include <unity.h>
#include "dial_decoder.h"

using namespace papa;

void setUp() {}
void tearDown() {}

namespace {

// Disco simulado a ~10 pulsos/s: 60 ms abierto + 40 ms cerrado por pulso.
struct Rig {
  DialDecoder dec;
  uint32_t t = 5000;
  bool enabled = true;
  int digits[8];
  uint32_t digitAt[8];
  int n = 0;

  void step(bool open) {
    const int8_t d = dec.update(open, t, enabled);
    if (d >= 0 && n < 8) {
      digits[n] = d;
      digitAt[n] = t;
      ++n;
    }
    ++t;
  }
  void hold(bool open, uint32_t ms) {
    for (uint32_t i = 0; i < ms; ++i) step(open);
  }
  void pulses(int count, uint32_t openMs = 60, uint32_t closedMs = 40) {
    for (int i = 0; i < count; ++i) {
      hold(true, openMs);
      hold(false, closedMs);
    }
  }
};

}  // namespace

void test_each_digit_1_to_9() {
  for (int digit = 1; digit <= 9; ++digit) {
    Rig r;
    r.hold(false, 500);
    r.pulses(digit);
    r.hold(false, 400);
    TEST_ASSERT_EQUAL(1, r.n);
    TEST_ASSERT_EQUAL(digit, r.digits[0]);
  }
}

void test_zero_is_ten_pulses() {
  Rig r;
  r.hold(false, 500);
  r.pulses(10);
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(0, r.digits[0]);
}

void test_digit_ends_300ms_after_last_pulse() {
  Rig r;
  r.hold(false, 500);
  r.pulses(3);
  const uint32_t closedAt = r.t - 40;  // instante en que cerró tras el último pulso
  while (r.t < closedAt + 300) r.step(false);  // hasta 299 ms después
  TEST_ASSERT_EQUAL(0, r.n);
  r.step(false);                               // a los 300 ms exactos
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(3, r.digits[0]);
  TEST_ASSERT_EQUAL_UINT32(closedAt + 300, r.digitAt[0]);
}

void test_gap_between_pulses_does_not_end_digit() {
  Rig r;
  r.hold(false, 500);
  r.pulses(2, 60, 150);  // pausa de 150 ms entre pulsos: sigue siendo un dígito
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(2, r.digits[0]);
}

void test_two_digits_in_a_row() {
  Rig r;
  r.hold(false, 500);
  r.pulses(4);
  r.hold(false, 500);
  r.pulses(10);
  r.hold(false, 500);
  r.pulses(1);
  r.hold(false, 500);
  TEST_ASSERT_EQUAL(3, r.n);
  TEST_ASSERT_EQUAL(4, r.digits[0]);
  TEST_ASSERT_EQUAL(0, r.digits[1]);
  TEST_ASSERT_EQUAL(1, r.digits[2]);
}

void test_disabled_phone_never_emits() {
  Rig r;
  r.enabled = false;
  r.hold(false, 500);
  r.pulses(5);
  r.hold(false, 500);
  TEST_ASSERT_EQUAL(0, r.n);
  // y al descolgar el estado interno está limpio
  r.enabled = true;
  r.hold(false, 500);
  TEST_ASSERT_EQUAL(0, r.n);
}

void test_hanging_up_mid_digit_discards_it() {
  Rig r;
  r.hold(false, 500);
  r.pulses(5);
  r.enabled = false;  // cuelga antes de los 300 ms
  r.hold(false, 100);
  r.enabled = true;   // vuelve a descolgar
  r.hold(false, 600);
  TEST_ASSERT_EQUAL(0, r.n);
  r.pulses(2);
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(2, r.digits[0]);
}

void test_enabling_with_contact_open_counts_no_phantom_pulse() {
  Rig r;
  r.enabled = false;
  r.hold(true, 100);   // contacto abierto mientras está colgado
  r.enabled = true;
  r.hold(true, 50);    // sigue abierto al descolgar
  r.hold(false, 600);
  TEST_ASSERT_EQUAL(0, r.n);
}

void test_more_than_ten_pulses_are_discarded() {
  Rig r;
  r.hold(false, 500);
  r.pulses(12);
  r.hold(false, 500);
  TEST_ASSERT_EQUAL(0, r.n);
  r.pulses(3);  // y el siguiente dígito sale bien
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(3, r.digits[0]);
}

void test_contact_stuck_open_discards_the_digit() {
  Rig r;
  r.hold(false, 500);
  r.pulses(2);
  r.hold(true, 1000);   // cable suelto: abierto demasiado tiempo
  r.hold(false, 600);   // vuelve a reposo
  TEST_ASSERT_EQUAL(0, r.n);
  r.pulses(6);
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(6, r.digits[0]);
}

void test_slow_dial_within_limits_still_decodes() {
  Rig r;
  r.hold(false, 500);
  r.pulses(5, 100, 60);  // ~6 pulsos/s: más lento que lo normal pero válido
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(5, r.digits[0]);
}

void test_works_across_millis_wraparound() {
  Rig r;
  r.t = 0xFFFFFF00u;
  r.hold(false, 100);
  r.pulses(7);
  r.hold(false, 400);
  TEST_ASSERT_EQUAL(1, r.n);
  TEST_ASSERT_EQUAL(7, r.digits[0]);
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_each_digit_1_to_9);
  RUN_TEST(test_zero_is_ten_pulses);
  RUN_TEST(test_digit_ends_300ms_after_last_pulse);
  RUN_TEST(test_gap_between_pulses_does_not_end_digit);
  RUN_TEST(test_two_digits_in_a_row);
  RUN_TEST(test_disabled_phone_never_emits);
  RUN_TEST(test_hanging_up_mid_digit_discards_it);
  RUN_TEST(test_enabling_with_contact_open_counts_no_phantom_pulse);
  RUN_TEST(test_more_than_ten_pulses_are_discarded);
  RUN_TEST(test_contact_stuck_open_discards_the_digit);
  RUN_TEST(test_slow_dial_within_limits_still_decodes);
  RUN_TEST(test_works_across_millis_wraparound);
  return UNITY_END();
}
