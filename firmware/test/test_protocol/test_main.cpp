#include <string.h>
#include <unity.h>
#include "protocol.h"

using namespace papa;

void setUp() {}
void tearDown() {}

void test_fixed_messages() {
  TEST_ASSERT_EQUAL_STRING("READY\n", kMsgReady);
  TEST_ASSERT_EQUAL_STRING("HB\n", kMsgHb);
  TEST_ASSERT_EQUAL_STRING("UP\n", kMsgUp);
  TEST_ASSERT_EQUAL_STRING("DOWN\n", kMsgDown);
}

void test_hit_format() {
  char b[32];
  TEST_ASSERT_EQUAL_UINT32(10, format_hit(b, sizeof b, 2, 412));
  TEST_ASSERT_EQUAL_STRING("HIT,2,412\n", b);
  format_hit(b, sizeof b, 4, 0);
  TEST_ASSERT_EQUAL_STRING("HIT,4,0\n", b);
  format_hit(b, sizeof b, 1, 1023);
  TEST_ASSERT_EQUAL_STRING("HIT,1,1023\n", b);
}

void test_dial_format() {
  char b[32];
  format_dial(b, sizeof b, 0);
  TEST_ASSERT_EQUAL_STRING("DIAL,0\n", b);
  format_dial(b, sizeof b, 9);
  TEST_ASSERT_EQUAL_STRING("DIAL,9\n", b);
}

void test_raw_format() {
  char b[32];
  const uint16_t v[4] = {1, 22, 333, 1023};
  format_raw(b, sizeof b, v);
  TEST_ASSERT_EQUAL_STRING("RAW,1,22,333,1023\n", b);
  const uint16_t w[4] = {1023, 1023, 1023, 1023};
  TEST_ASSERT_EQUAL_UINT32(24, format_raw(b, sizeof b, w));  // el peor caso cabe en 32
}

void test_cfg_format() {
  char b[32];
  const Settings s = {60, 250, 20};
  format_cfg(b, sizeof b, s);
  TEST_ASSERT_EQUAL_STRING("CFG,60,250,20\n", b);
  const Settings m = {1023, 5000, 200};
  format_cfg(b, sizeof b, m);
  TEST_ASSERT_EQUAL_STRING("CFG,1023,5000,200\n", b);
}

void test_too_small_buffer_returns_zero_and_empty() {
  char b[8] = "xxxxxxx";
  TEST_ASSERT_EQUAL_UINT32(0, format_hit(b, sizeof b, 2, 1000));  // "HIT,2,1000\n" no cabe
  TEST_ASSERT_EQUAL_STRING("", b);
  TEST_ASSERT_EQUAL_UINT32(0, format_hit(b, 0, 1, 1));  // cap 0: sin escribir ni fallar
}

void test_exact_fit() {
  char b[11];  // "HIT,2,412\n" (10) + '\0'
  TEST_ASSERT_EQUAL_UINT32(10, format_hit(b, sizeof b, 2, 412));
  char c[10];
  TEST_ASSERT_EQUAL_UINT32(0, format_hit(c, sizeof c, 2, 412));
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_fixed_messages);
  RUN_TEST(test_hit_format);
  RUN_TEST(test_dial_format);
  RUN_TEST(test_raw_format);
  RUN_TEST(test_cfg_format);
  RUN_TEST(test_too_small_buffer_returns_zero_and_empty);
  RUN_TEST(test_exact_fit);
  return UNITY_END();
}
