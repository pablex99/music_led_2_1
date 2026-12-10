#pragma once

#include "beat_detector.h"
#include "tempo_tracker.h"

class BeatRecovery {
 public:
  BeatRecovery() : tracker_(0.60f, 0.60f) {}

  void reset() { tracker_.reset(); }

  bool process(const BeatDetector::Result &result, uint32_t nowMs) {
    const bool aligned = tracker_.process(nowMs, result.recoveryCandidate);
    return result.beat ||
           (!result.audioActive && result.recoveryCandidate && aligned && tracker_.locked());
  }

  bool locked() const { return tracker_.locked(); }

 private:
  TempoTracker tracker_;
};
