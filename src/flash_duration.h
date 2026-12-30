#pragma once

#include <stdint.h>

class FlashDuration {
 public:
  void reset() { *this = FlashDuration(); }

  void start(uint32_t nowMs, uint32_t predictedPeriodMs = 0) {
    if (hasPrevious_) {
      const uint32_t interval = nowMs - previousMs_;
      if (interval > 1800) {
        count_ = 0;
        next_ = 0;
        estimatedIntervalMs_ = 0;
      } else if (interval >= 150) {
        intervals_[next_] = interval;
        next_ = (next_ + 1) % kIntervalCount;
        if (count_ < kIntervalCount) ++count_;
        updateEstimate();
      }
    }
    previousMs_ = nowMs;
    hasPrevious_ = true;
    referencePeriodMs_ = predictedPeriodMs >= kMinimumMs
        ? predictedPeriodMs : estimatedIntervalMs_;
  }

  uint32_t durationMs(uint8_t percent) const {
    if (referencePeriodMs_ == 0 || percent == 0) return kMinimumMs;
    const uint32_t maximum = referencePeriodMs_;
    const uint32_t range = maximum > kMinimumMs ? maximum - kMinimumMs : 0;
    const uint8_t bounded = percent > 100 ? 100 : percent;
    return kMinimumMs + (range * bounded) / 100;
  }

  uint8_t levelAt(uint32_t nowMs, uint8_t percent, bool fade) const {
    const uint32_t elapsed = nowMs - previousMs_;
    const uint32_t duration = durationMs(percent);
    if (elapsed >= duration) {
      if (percent < 100) return 0;
      return fade ? kContinuousMinimumLevel : 255;
    }
    if (!fade) return 255;
    const uint8_t minimum = percent >= 100 ? kContinuousMinimumLevel : 1;
    return static_cast<uint8_t>(255 - (elapsed * (255 - minimum) / duration));
  }

 private:
  void updateEstimate() {
    uint32_t sorted[kIntervalCount];
    for (uint8_t i = 0; i < count_; ++i) {
      sorted[i] = intervals_[i];
      for (uint8_t j = i; j > 0 && sorted[j] < sorted[j - 1]; --j) {
        const uint32_t value = sorted[j];
        sorted[j] = sorted[j - 1];
        sorted[j - 1] = value;
      }
    }
    estimatedIntervalMs_ = sorted[(count_ - 1) / 2];
  }

  static const uint8_t kIntervalCount = 5;
  static const uint32_t kMinimumMs = 80;
  static const uint8_t kContinuousMinimumLevel = 26;
  uint32_t intervals_[kIntervalCount] = {};
  uint32_t estimatedIntervalMs_ = 0;
  uint32_t referencePeriodMs_ = 0;
  uint32_t previousMs_ = 0;
  uint8_t count_ = 0;
  uint8_t next_ = 0;
  bool hasPrevious_ = false;
};
