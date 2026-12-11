#include "debouncer.h"

namespace papa {

bool Debouncer::update(bool raw, uint32_t nowMs) {
  if (!started_) {
    started_ = true;
    candidate_ = raw;
    changedAt_ = nowMs;
  } else if (raw != candidate_) {
    candidate_ = raw;
    changedAt_ = nowMs;
  }

  const bool pending = !hasStable_ || candidate_ != stable_;
  if (pending && elapsed(nowMs, changedAt_, interval_)) {
    stable_ = candidate_;
    hasStable_ = true;
    return true;
  }
  return false;
}

}  // namespace papa
