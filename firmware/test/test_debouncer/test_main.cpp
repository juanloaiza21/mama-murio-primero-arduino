#include <unity.h>
#include "debouncer.h"

using namespace papa;

void setUp() {}
void tearDown() {}

void test_not_stable_until_interval_passes() {
  Debouncer d(50);
  uint32_t t = 100;
  TEST_ASSERT_FALSE(d.update(true, t));
  TEST_ASSERT_FALSE(d.hasStable());
  TEST_ASSERT_FALSE(d.update(true, t + 49));
  TEST_ASSERT_FALSE(d.hasStable());
  TEST_ASSERT_TRUE(d.update(true, t + 50));  // la primera vez también se informa
  TEST_ASSERT_TRUE(d.hasStable());
  TEST_ASSERT_TRUE(d.stable());
  TEST_ASSERT_FALSE(d.update(true, t + 60));  // ya no cambia
}

void test_initial_low_state_is_reported_too() {
  Debouncer d(50);
  d.update(false, 0);
  TEST_ASSERT_TRUE(d.update(false, 50));
  TEST_ASSERT_TRUE(d.hasStable());
  TEST_ASSERT_FALSE(d.stable());
}

void test_bounce_is_rejected() {
  Debouncer d(50);
  uint32_t t = 0;
  d.update(false, t);
  d.update(false, t + 50);  // estable en false
  t = 1000;
  int changes = 0;
  // rebota 40 ms (cada 4 ms) y se queda en true
  for (int i = 0; i < 10; ++i) {
    changes += d.update(i % 2 == 0, t);
    t += 4;
  }
  changes += d.update(true, t);  // última lectura = true (i=10 par → true)
  TEST_ASSERT_EQUAL(0, changes);
  TEST_ASSERT_FALSE(d.stable());
  const uint32_t lastChange = t;
  TEST_ASSERT_FALSE(d.update(true, lastChange + 49));
  TEST_ASSERT_TRUE(d.update(true, lastChange + 50));
  TEST_ASSERT_TRUE(d.stable());
}

void test_short_glitch_is_ignored() {
  Debouncer d(50);
  d.update(true, 0);
  d.update(true, 50);
  TEST_ASSERT_TRUE(d.stable());
  TEST_ASSERT_FALSE(d.update(false, 100));  // 30 ms de falsa lectura
  TEST_ASSERT_FALSE(d.update(false, 129));
  TEST_ASSERT_FALSE(d.update(true, 130));
  TEST_ASSERT_FALSE(d.update(true, 400));
  TEST_ASSERT_TRUE(d.stable());
}

void test_real_change_is_reported_once() {
  Debouncer d(50);
  d.update(true, 0);
  d.update(true, 50);
  int changes = 0;
  for (uint32_t t = 100; t < 400; ++t) changes += d.update(false, t);
  TEST_ASSERT_EQUAL(1, changes);
  TEST_ASSERT_FALSE(d.stable());
}

void test_works_across_millis_wraparound() {
  Debouncer d(50);
  uint32_t t = 0xFFFFFFE0u;  // 32 ms antes de la vuelta
  d.update(true, t);
  int changes = 0;
  for (int i = 0; i < 100; ++i) changes += d.update(true, t + i);
  TEST_ASSERT_EQUAL(1, changes);  // el estado inicial se fija una vez, ya pasada la vuelta
  TEST_ASSERT_TRUE(d.stable());
}

void test_zero_interval_follows_input_immediately() {
  Debouncer d(0);
  TEST_ASSERT_TRUE(d.update(true, 5));
  TEST_ASSERT_TRUE(d.update(false, 6));
  TEST_ASSERT_FALSE(d.stable());
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_not_stable_until_interval_passes);
  RUN_TEST(test_initial_low_state_is_reported_too);
  RUN_TEST(test_bounce_is_rejected);
  RUN_TEST(test_short_glitch_is_ignored);
  RUN_TEST(test_real_change_is_reported_once);
  RUN_TEST(test_works_across_millis_wraparound);
  RUN_TEST(test_zero_interval_follows_input_immediately);
  return UNITY_END();
}
