#include "protocol.h"

namespace papa {

const char kMsgReady[] = "READY\n";
const char kMsgHb[] = "HB\n";
const char kMsgUp[] = "UP\n";
const char kMsgDown[] = "DOWN\n";

MsgBuilder& MsgBuilder::ch(char c) {
  // Se deja siempre sitio para '\n' y '\0'.
  if (ok_ && len_ + 3 <= cap_) {
    buf_[len_++] = c;
  } else {
    ok_ = false;
  }
  return *this;
}

MsgBuilder& MsgBuilder::str(const char* s) {
  while (*s) ch(*s++);
  return *this;
}

MsgBuilder& MsgBuilder::num(uint32_t v) {
  char tmp[10];
  uint8_t n = 0;
  do {
    tmp[n++] = static_cast<char>('0' + v % 10);
    v /= 10;
  } while (v > 0);
  while (n > 0) ch(tmp[--n]);
  return *this;
}

size_t MsgBuilder::finish() {
  if (!ok_ || cap_ == 0) {
    if (cap_ > 0) buf_[0] = '\0';
    return 0;
  }
  buf_[len_++] = '\n';
  buf_[len_] = '\0';
  return len_;
}

size_t format_hit(char* buf, size_t cap, uint8_t sensor, uint16_t force) {
  return MsgBuilder(buf, cap).str("HIT,").num(sensor).ch(',').num(force).finish();
}

size_t format_dial(char* buf, size_t cap, uint8_t digit) {
  return MsgBuilder(buf, cap).str("DIAL,").num(digit).finish();
}

size_t format_raw(char* buf, size_t cap, const uint16_t values[4]) {
  MsgBuilder m(buf, cap);
  m.str("RAW");
  for (uint8_t i = 0; i < 4; ++i) m.ch(',').num(values[i]);
  return m.finish();
}

size_t format_cfg(char* buf, size_t cap, const Settings& s) {
  return MsgBuilder(buf, cap)
      .str("CFG,")
      .num(s.threshold)
      .ch(',')
      .num(s.lockMs)
      .ch(',')
      .num(s.windowMs)
      .finish();
}

}  // namespace papa
