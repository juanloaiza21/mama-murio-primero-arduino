#include "command_parser.h"
#include "protocol.h"

namespace papa {

// ---- LineBuffer -----------------------------------------------------------
LineStatus LineBuffer::push(char c) {
  if (consumed_) {  // la línea anterior ya se entregó: empezar de cero
    len_ = 0;
    buf_[0] = '\0';
    consumed_ = false;
  }

  if (c == '\n' || c == '\r') {
    if (overflow_) {
      overflow_ = false;
      len_ = 0;
      buf_[0] = '\0';
      return LineStatus::kOverflow;
    }
    if (len_ == 0) return LineStatus::kNone;  // línea vacía o la mitad de un \r\n
    buf_[len_] = '\0';
    consumed_ = true;
    return LineStatus::kComplete;
  }

  if (overflow_) return LineStatus::kNone;
  if (len_ + 1 >= kCapacity) {
    overflow_ = true;
    return LineStatus::kNone;
  }
  buf_[len_++] = c;
  buf_[len_] = '\0';
  return LineStatus::kNone;
}

// ---- parse_command --------------------------------------------------------
static bool is_space(char c) { return c == ' ' || c == '\t'; }
static bool is_digit(char c) { return c >= '0' && c <= '9'; }
static char to_upper(char c) { return (c >= 'a' && c <= 'z') ? static_cast<char>(c - 32) : c; }

// Compara sin distinguir mayúsculas. `name` ya viene en mayúsculas.
static bool same_name(const char* text, size_t len, const char* name) {
  size_t i = 0;
  for (; i < len && name[i]; ++i) {
    if (to_upper(text[i]) != name[i]) return false;
  }
  return i == len && name[i] == '\0';
}

Command parse_command(const char* line) {
  const Command invalid = {CmdType::kInvalid, 0};
  const char* p = line;
  while (is_space(*p)) ++p;
  if (*p == '\0') return {CmdType::kNone, 0};

  const char* nameStart = p;
  while ((*p >= 'A' && *p <= 'Z') || (*p >= 'a' && *p <= 'z')) ++p;
  const size_t nameLen = static_cast<size_t>(p - nameStart);
  while (is_space(*p)) ++p;

  bool hasArg = false;
  uint32_t value = 0;
  if (*p == ',') {
    ++p;
    while (is_space(*p)) ++p;
    if (!is_digit(*p)) return invalid;
    while (is_digit(*p)) {
      value = value * 10 + static_cast<uint32_t>(*p - '0');
      if (value > 65535) value = 65535;  // satura: el rango se valida después
      ++p;
    }
    while (is_space(*p)) ++p;
    hasArg = true;
  }
  if (*p != '\0') return invalid;  // basura al final

  struct Entry {
    const char* name;
    CmdType type;
    bool needsArg;
  };
  static const Entry kTable[] = {
      {"THR", CmdType::kThr, true},   {"LOCK", CmdType::kLock, true},
      {"WIN", CmdType::kWin, true},   {"SAVE", CmdType::kSave, false},
      {"RAW", CmdType::kRaw, true},   {"GET", CmdType::kGet, false},
  };
  for (const Entry& e : kTable) {
    if (same_name(nameStart, nameLen, e.name)) {
      if (e.needsArg != hasArg) return invalid;
      return {e.type, value};
    }
  }
  return invalid;
}

// ---- CommandHandler -------------------------------------------------------
HandlerResult CommandHandler::handle(const char* line, char* reply, size_t cap) {
  HandlerResult r;
  if (cap > 0) reply[0] = '\0';
  const Command c = parse_command(line);

  switch (c.type) {
    case CmdType::kNone:
      break;
    case CmdType::kThr:
      if (!is_valid_threshold(c.value)) { MsgBuilder(reply, cap).str("ERR,RANGE").finish(); break; }
      settings_->threshold = static_cast<uint16_t>(c.value);
      r.settingsChanged = true;
      format_cfg(reply, cap, *settings_);
      break;
    case CmdType::kLock:
      if (!is_valid_lock(c.value)) { MsgBuilder(reply, cap).str("ERR,RANGE").finish(); break; }
      settings_->lockMs = static_cast<uint16_t>(c.value);
      r.settingsChanged = true;
      format_cfg(reply, cap, *settings_);
      break;
    case CmdType::kWin:
      if (!is_valid_window(c.value)) { MsgBuilder(reply, cap).str("ERR,RANGE").finish(); break; }
      settings_->windowMs = static_cast<uint16_t>(c.value);
      r.settingsChanged = true;
      format_cfg(reply, cap, *settings_);
      break;
    case CmdType::kSave:
      r.saveRequested = true;
      MsgBuilder(reply, cap).str("OK,SAVE").finish();
      break;
    case CmdType::kRaw:
      if (c.value > 1) { MsgBuilder(reply, cap).str("ERR,RANGE").finish(); break; }
      rawMode_ = (c.value == 1);
      r.rawChanged = true;
      MsgBuilder(reply, cap).str("OK,RAW,").num(c.value).finish();
      break;
    case CmdType::kGet:
      format_cfg(reply, cap, *settings_);
      break;
    case CmdType::kInvalid:
      MsgBuilder(reply, cap).str("ERR,SYNTAX").finish();
      break;
  }
  return r;
}

}  // namespace papa
