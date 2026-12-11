#include <string.h>
#include <unity.h>
#include "settings.h"

using namespace papa;

void setUp() {}
void tearDown() {}

void test_defaults_are_valid_and_match_the_documentation() {
  TEST_ASSERT_TRUE(settings_valid(kDefaultSettings));
  TEST_ASSERT_EQUAL_UINT16(60, kDefaultSettings.threshold);
  TEST_ASSERT_EQUAL_UINT16(250, kDefaultSettings.lockMs);
  TEST_ASSERT_EQUAL_UINT16(20, kDefaultSettings.windowMs);
}

void test_roundtrip() {
  const Settings in = {123, 456, 78};
  uint8_t blob[kSettingsBlobSize];
  settings_encode(in, blob);
  Settings out = {0, 0, 0};
  TEST_ASSERT_TRUE(settings_decode(blob, out));
  TEST_ASSERT_EQUAL_UINT16(123, out.threshold);
  TEST_ASSERT_EQUAL_UINT16(456, out.lockMs);
  TEST_ASSERT_EQUAL_UINT16(78, out.windowMs);
}

void test_layout_matches_the_documentation() {
  const Settings in = {0x0102, 0x0304, 0x0050};
  uint8_t b[kSettingsBlobSize];
  settings_encode(in, b);
  TEST_ASSERT_EQUAL_UINT32(10, kSettingsBlobSize);
  TEST_ASSERT_EQUAL_HEX8(0x4D, b[0]);  // magic 0x504D little-endian
  TEST_ASSERT_EQUAL_HEX8(0x50, b[1]);
  TEST_ASSERT_EQUAL_UINT8(1, b[2]);    // versión
  TEST_ASSERT_EQUAL_HEX8(0x02, b[3]);  // thr
  TEST_ASSERT_EQUAL_HEX8(0x01, b[4]);
  TEST_ASSERT_EQUAL_HEX8(0x04, b[5]);  // lock
  TEST_ASSERT_EQUAL_HEX8(0x03, b[6]);
  TEST_ASSERT_EQUAL_HEX8(0x50, b[7]);  // win
  TEST_ASSERT_EQUAL_HEX8(0x00, b[8]);
  uint8_t x = 0xA5;
  for (int i = 0; i < 9; ++i) x ^= b[i];
  TEST_ASSERT_EQUAL_HEX8(x, b[9]);     // check
}

void test_wrong_magic_is_rejected() {
  uint8_t b[kSettingsBlobSize];
  settings_encode(kDefaultSettings, b);
  b[0] ^= 0xFF;
  Settings out = {1, 2, 3};
  TEST_ASSERT_FALSE(settings_decode(b, out));
  TEST_ASSERT_EQUAL_UINT16(1, out.threshold);  // no se toca
}

void test_wrong_version_is_rejected() {
  uint8_t b[kSettingsBlobSize];
  settings_encode(kDefaultSettings, b);
  b[2] = static_cast<uint8_t>(kSettingsVersion + 1);
  Settings out;
  TEST_ASSERT_FALSE(settings_decode(b, out));
}

void test_corrupted_byte_is_rejected_by_checksum() {
  for (size_t i = 0; i < kSettingsBlobSize; ++i) {
    uint8_t b[kSettingsBlobSize];
    settings_encode(kDefaultSettings, b);
    b[i] ^= 0x01;
    Settings out;
    TEST_ASSERT_FALSE(settings_decode(b, out));
  }
}

void test_blank_eeprom_is_rejected() {
  uint8_t ff[kSettingsBlobSize];
  memset(ff, 0xFF, sizeof ff);
  uint8_t zero[kSettingsBlobSize];
  memset(zero, 0x00, sizeof zero);
  Settings out;
  TEST_ASSERT_FALSE(settings_decode(ff, out));
  TEST_ASSERT_FALSE(settings_decode(zero, out));
}

void test_out_of_range_values_are_rejected_even_with_good_checksum() {
  const Settings bad[] = {{0, 250, 20},   {1024, 250, 20}, {60, 5001, 20},
                          {60, 250, 0},   {60, 250, 201}};
  for (const Settings& s : bad) {
    uint8_t b[kSettingsBlobSize];
    settings_encode(s, b);
    Settings out;
    TEST_ASSERT_FALSE(settings_decode(b, out));
  }
}

void test_limits_are_inclusive() {
  const Settings lo = {kThresholdMin, kLockMin, kWindowMin};
  const Settings hi = {kThresholdMax, kLockMax, kWindowMax};
  TEST_ASSERT_TRUE(settings_valid(lo));
  TEST_ASSERT_TRUE(settings_valid(hi));
  TEST_ASSERT_FALSE(is_valid_threshold(0));
  TEST_ASSERT_FALSE(is_valid_threshold(1024));
  TEST_ASSERT_TRUE(is_valid_lock(0));
  TEST_ASSERT_FALSE(is_valid_lock(5001));
  TEST_ASSERT_FALSE(is_valid_window(0));
  TEST_ASSERT_FALSE(is_valid_window(201));
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_defaults_are_valid_and_match_the_documentation);
  RUN_TEST(test_roundtrip);
  RUN_TEST(test_layout_matches_the_documentation);
  RUN_TEST(test_wrong_magic_is_rejected);
  RUN_TEST(test_wrong_version_is_rejected);
  RUN_TEST(test_corrupted_byte_is_rejected_by_checksum);
  RUN_TEST(test_blank_eeprom_is_rejected);
  RUN_TEST(test_out_of_range_values_are_rejected_even_with_good_checksum);
  RUN_TEST(test_limits_are_inclusive);
  return UNITY_END();
}
