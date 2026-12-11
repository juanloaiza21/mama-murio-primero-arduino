#include <string.h>
#include <unity.h>
#include "command_parser.h"

using namespace papa;

void setUp() {}
void tearDown() {}

// ---- LineBuffer -------------------------------------------------------------
static LineStatus feed(LineBuffer& lb, const char* text) {
  LineStatus last = LineStatus::kNone;
  for (const char* p = text; *p; ++p) {
    const LineStatus s = lb.push(*p);
    if (s != LineStatus::kNone) last = s;
  }
  return last;
}

void test_line_complete_on_newline() {
  LineBuffer lb;
  TEST_ASSERT_EQUAL(LineStatus::kNone, feed(lb, "THR,5"));
  TEST_ASSERT_EQUAL(LineStatus::kComplete, lb.push('\n'));
  TEST_ASSERT_EQUAL_STRING("THR,5", lb.line());
}

void test_crlf_gives_one_line() {
  LineBuffer lb;
  int complete = 0;
  const char* text = "GET\r\nSAVE\r\n";
  for (const char* p = text; *p; ++p) complete += (lb.push(*p) == LineStatus::kComplete);
  TEST_ASSERT_EQUAL(2, complete);
}

void test_empty_lines_are_ignored() {
  LineBuffer lb;
  TEST_ASSERT_EQUAL(LineStatus::kNone, feed(lb, "\n\n\r\n"));
  TEST_ASSERT_EQUAL(LineStatus::kComplete, feed(lb, "GET\n"));
  TEST_ASSERT_EQUAL_STRING("GET", lb.line());
}

void test_consecutive_lines_do_not_mix() {
  LineBuffer lb;
  TEST_ASSERT_EQUAL(LineStatus::kComplete, feed(lb, "LOCK,300\n"));
  TEST_ASSERT_EQUAL_STRING("LOCK,300", lb.line());
  TEST_ASSERT_EQUAL(LineStatus::kComplete, feed(lb, "GET\n"));
  TEST_ASSERT_EQUAL_STRING("GET", lb.line());
}

void test_31_chars_fit_and_32_overflow() {
  char ok[40];
  memset(ok, 'A', 31);
  ok[31] = '\n';
  ok[32] = '\0';
  LineBuffer a;
  TEST_ASSERT_EQUAL(LineStatus::kComplete, feed(a, ok));
  TEST_ASSERT_EQUAL_UINT32(31, strlen(a.line()));

  char big[40];
  memset(big, 'A', 32);
  big[32] = '\n';
  big[33] = '\0';
  LineBuffer b;
  TEST_ASSERT_EQUAL(LineStatus::kOverflow, feed(b, big));
}

void test_overflow_recovers_on_next_line() {
  LineBuffer lb;
  char big[80];
  memset(big, 'X', 70);
  big[70] = '\n';
  big[71] = '\0';
  TEST_ASSERT_EQUAL(LineStatus::kOverflow, feed(lb, big));
  TEST_ASSERT_EQUAL(LineStatus::kComplete, feed(lb, "GET\n"));
  TEST_ASSERT_EQUAL_STRING("GET", lb.line());
}

// ---- parse_command -----------------------------------------------------------
void test_parse_all_commands() {
  Command c = parse_command("THR,45");
  TEST_ASSERT_EQUAL(CmdType::kThr, c.type);
  TEST_ASSERT_EQUAL_UINT32(45, c.value);
  c = parse_command("LOCK,300");
  TEST_ASSERT_EQUAL(CmdType::kLock, c.type);
  TEST_ASSERT_EQUAL_UINT32(300, c.value);
  c = parse_command("WIN,25");
  TEST_ASSERT_EQUAL(CmdType::kWin, c.type);
  TEST_ASSERT_EQUAL_UINT32(25, c.value);
  c = parse_command("RAW,1");
  TEST_ASSERT_EQUAL(CmdType::kRaw, c.type);
  TEST_ASSERT_EQUAL_UINT32(1, c.value);
  TEST_ASSERT_EQUAL(CmdType::kSave, parse_command("SAVE").type);
  TEST_ASSERT_EQUAL(CmdType::kGet, parse_command("GET").type);
}

void test_parse_is_case_and_space_tolerant() {
  TEST_ASSERT_EQUAL(CmdType::kThr, parse_command("thr,45").type);
  TEST_ASSERT_EQUAL(CmdType::kThr, parse_command("  Thr , 45  ").type);
  TEST_ASSERT_EQUAL(CmdType::kGet, parse_command(" get ").type);
}

void test_parse_rejects_malformed_input() {
  const char* bad[] = {"THR",     "THR,",   "THR,abc", "THR,-5",  "THR,5,6", "THR 5",
                       "SAVE,1",  "GET,0",  "RAW",     "HOLA",    "THRX,5",  "TH,5",
                       "THR,5x",  ",5",     "12",      "RAW,,1"};
  for (const char* line : bad) {
    TEST_ASSERT_EQUAL_MESSAGE(CmdType::kInvalid, parse_command(line).type, line);
  }
}

void test_parse_empty_is_none() {
  TEST_ASSERT_EQUAL(CmdType::kNone, parse_command("").type);
  TEST_ASSERT_EQUAL(CmdType::kNone, parse_command("   ").type);
}

void test_parse_saturates_huge_numbers() {
  const Command c = parse_command("THR,99999999999");
  TEST_ASSERT_EQUAL(CmdType::kThr, c.type);
  TEST_ASSERT_EQUAL_UINT32(65535, c.value);
}

// ---- CommandHandler ----------------------------------------------------------
struct H {
  Settings s = kDefaultSettings;
  CommandHandler h{&s};
  char reply[48];
  HandlerResult run(const char* line) { return h.handle(line, reply, sizeof reply); }
};

void test_handler_get_replies_with_cfg() {
  H x;
  const HandlerResult r = x.run("GET");
  TEST_ASSERT_EQUAL_STRING("CFG,60,250,20\n", x.reply);
  TEST_ASSERT_FALSE(r.settingsChanged);
}

void test_handler_thr_lock_win_apply_and_echo() {
  H x;
  HandlerResult r = x.run("THR,80");
  TEST_ASSERT_TRUE(r.settingsChanged);
  TEST_ASSERT_EQUAL_STRING("CFG,80,250,20\n", x.reply);
  r = x.run("LOCK,400");
  TEST_ASSERT_EQUAL_STRING("CFG,80,400,20\n", x.reply);
  r = x.run("WIN,35");
  TEST_ASSERT_EQUAL_STRING("CFG,80,400,35\n", x.reply);
  TEST_ASSERT_EQUAL_UINT16(80, x.s.threshold);
  TEST_ASSERT_EQUAL_UINT16(400, x.s.lockMs);
  TEST_ASSERT_EQUAL_UINT16(35, x.s.windowMs);
  TEST_ASSERT_FALSE(r.saveRequested);
}

void test_handler_range_errors_do_not_change_anything() {
  H x;
  const char* bad[] = {"THR,0", "THR,1024", "LOCK,5001", "WIN,0", "WIN,201", "RAW,2"};
  for (const char* line : bad) {
    const HandlerResult r = x.run(line);
    TEST_ASSERT_EQUAL_STRING_MESSAGE("ERR,RANGE\n", x.reply, line);
    TEST_ASSERT_FALSE(r.settingsChanged);
    TEST_ASSERT_FALSE(r.rawChanged);
  }
  TEST_ASSERT_EQUAL_UINT16(60, x.s.threshold);
  TEST_ASSERT_EQUAL_UINT16(250, x.s.lockMs);
  TEST_ASSERT_EQUAL_UINT16(20, x.s.windowMs);
  TEST_ASSERT_FALSE(x.h.rawMode());
}

void test_handler_syntax_error() {
  H x;
  x.run("BANANA");
  TEST_ASSERT_EQUAL_STRING("ERR,SYNTAX\n", x.reply);
}

void test_handler_empty_line_has_no_reply() {
  H x;
  x.run("");
  TEST_ASSERT_EQUAL_STRING("", x.reply);
}

void test_handler_save_requests_eeprom_write() {
  H x;
  const HandlerResult r = x.run("SAVE");
  TEST_ASSERT_TRUE(r.saveRequested);
  TEST_ASSERT_EQUAL_STRING("OK,SAVE\n", x.reply);
}

void test_handler_raw_mode_toggles() {
  H x;
  TEST_ASSERT_FALSE(x.h.rawMode());
  HandlerResult r = x.run("RAW,1");
  TEST_ASSERT_TRUE(r.rawChanged);
  TEST_ASSERT_TRUE(x.h.rawMode());
  TEST_ASSERT_EQUAL_STRING("OK,RAW,1\n", x.reply);
  x.run("RAW,0");
  TEST_ASSERT_FALSE(x.h.rawMode());
  TEST_ASSERT_EQUAL_STRING("OK,RAW,0\n", x.reply);
}

int main(int, char**) {
  UNITY_BEGIN();
  RUN_TEST(test_line_complete_on_newline);
  RUN_TEST(test_crlf_gives_one_line);
  RUN_TEST(test_empty_lines_are_ignored);
  RUN_TEST(test_consecutive_lines_do_not_mix);
  RUN_TEST(test_31_chars_fit_and_32_overflow);
  RUN_TEST(test_overflow_recovers_on_next_line);
  RUN_TEST(test_parse_all_commands);
  RUN_TEST(test_parse_is_case_and_space_tolerant);
  RUN_TEST(test_parse_rejects_malformed_input);
  RUN_TEST(test_parse_empty_is_none);
  RUN_TEST(test_parse_saturates_huge_numbers);
  RUN_TEST(test_handler_get_replies_with_cfg);
  RUN_TEST(test_handler_thr_lock_win_apply_and_echo);
  RUN_TEST(test_handler_range_errors_do_not_change_anything);
  RUN_TEST(test_handler_syntax_error);
  RUN_TEST(test_handler_empty_line_has_no_reply);
  RUN_TEST(test_handler_save_requests_eeprom_write);
  RUN_TEST(test_handler_raw_mode_toggles);
  return UNITY_END();
}
