#pragma once

#include <math.h>
#include <stdint.h>

class TempoTracker {
 public:
  explicit TempoTracker(float lockStrength = 0.60f, float keepStrength = 0.40f)
      : lockStrength_(lockStrength), keepStrength_(keepStrength) {}

  void reset() { *this = TempoTracker(lockStrength_, keepStrength_); }

  bool tick(uint32_t now) {
    if (!gridValid_ || static_cast<int32_t>(now - nextTick_) < 0) return false;
    do {
      nextTick_ += periodMs_;
      fraction_ += periodFraction_;
      if (fraction_ >= 1.0f) {
        ++nextTick_;
        fraction_ -= 1.0f;
      }
    } while (static_cast<int32_t>(now - nextTick_) >= 0);
    return emit(now);
  }

  bool process(uint32_t now, bool beat) {
    if (count_ && now - beats_[count_ - 1] > 1800) {
      locked_ = false;
      mismatchCount_ = 0;
    }
    prune(now);

    bool candidate = beat;
    if (beat && locked_) {
      const float period = 60000.0f / bpm_;
      const float elapsed = static_cast<float>(static_cast<int32_t>(now - anchor_));
      const float error = elapsed - roundf((elapsed - phaseOffsetMs_) / period) * period - phaseOffsetMs_;
      bool mismatch = fabsf(error) > 75.0f;
      while (mismatchCount_ && now - mismatchTimes_[0] > 3000) {
        removeMismatchFirst();
      }
      if (mismatchCount_ == 5) removeMismatchFirst();
      mismatchTimes_[mismatchCount_] = now;
      mismatches_[mismatchCount_++] = mismatch;
      int mismatched = 0;
      for (int i = 0; i < mismatchCount_; ++i) mismatched += mismatches_[i];
      if (mismatchCount_ == 5 && mismatched >= 4) {
        count_ = 0;
        for (int i = 0; i < 4; ++i) beats_[count_++] = mismatchTimes_[i];
        locked_ = false;
        estimating_ = false;
        mismatchCount_ = 0;
        hasEstimateStart_ = false;
      } else {
        candidate = !mismatch;
      }
    }

    bool flash = candidate && emit(now);
    if (beat) {
      if (count_ == kCapacity) {
        for (int i = 1; i < count_; ++i) beats_[i - 1] = beats_[i];
        --count_;
      }
      beats_[count_++] = now;
    }

    if (beat && !estimating_ &&
        (!hasEstimateStart_ || now - lastEstimateStart_ >= 1000)) {
      beginEstimate(now);
    }
    if (estimating_) estimateStep(now);
    return flash;
  }

  bool locked() const { return locked_; }
  float bpm() const { return bpm_; }
  uint32_t predictedPeriodMs() const { return gridValid_ ? periodMs_ : 0; }

 private:
  static const int kCapacity = 82;
  static const int kCandidatesPerFrame = 12;
  static constexpr float kPi = 3.14159265358979323846f;
  float lockStrength_;
  float keepStrength_;
  uint32_t beats_[kCapacity] = {};
  int count_ = 0;
  uint32_t mismatchTimes_[5] = {};
  bool mismatches_[5] = {};
  int mismatchCount_ = 0;
  bool locked_ = false;
  float bpm_ = 0.0f;
  uint32_t anchor_ = 0;
  float phaseOffsetMs_ = 0.0f;

  bool gridValid_ = false;
  uint32_t nextTick_ = 0;
  uint32_t periodMs_ = 0;
  float periodFraction_ = 0.0f;
  float fraction_ = 0.0f;
  bool hasFlash_ = false;
  uint32_t lastFlash_ = 0;

  bool estimating_ = false;
  bool hasEstimateStart_ = false;
  uint32_t lastEstimateStart_ = 0;
  uint32_t estimateAnchor_ = 0;
  float ages_[kCapacity] = {};
  int estimateCount_ = 0;
  int stage_ = 0;
  int index_ = 0;
  float center_ = 0.0f;
  float bestBpm_ = 0.0f;
  float bestScore_ = -1.0f;

  bool emit(uint32_t now) {
    if (hasFlash_ && now - lastFlash_ < 150) return false;
    hasFlash_ = true;
    lastFlash_ = now;
    return true;
  }

  void prune(uint32_t now) {
    int old = 0;
    while (old < count_ && now - beats_[old] > 12000) ++old;
    if (old) {
      for (int i = old; i < count_; ++i) beats_[i - old] = beats_[i];
      count_ -= old;
    }
  }

  void removeMismatchFirst() {
    for (int i = 1; i < mismatchCount_; ++i) {
      mismatchTimes_[i - 1] = mismatchTimes_[i];
      mismatches_[i - 1] = mismatches_[i];
    }
    --mismatchCount_;
  }

  void beginEstimate(uint32_t now) {
    lastEstimateStart_ = now;
    hasEstimateStart_ = true;
    if (count_ < 8 || now - beats_[0] < 4000) return;
    estimateCount_ = count_;
    estimateAnchor_ = beats_[count_ - 1];
    for (int i = 0; i < count_; ++i) {
      ages_[i] = -static_cast<float>(estimateAnchor_ - beats_[i]) / 1000.0f;
    }
    estimating_ = true;
    stage_ = index_ = 0;
    bestScore_ = -1.0f;
  }

  float score(float bpm, float *angle = nullptr) const {
    float re = 0.0f;
    float im = 0.0f;
    for (int i = 0; i < estimateCount_; ++i) {
      const float phase = 2.0f * kPi * ages_[i] * bpm / 60.0f;
      re += cosf(phase);
      im += sinf(phase);
    }
    if (angle) *angle = atan2f(im, re);
    return sqrtf(re * re + im * im) / estimateCount_;
  }

  void estimateStep(uint32_t now) {
    for (int work = 0; work < kCandidatesPerFrame && estimating_; ++work) {
      const int limit = stage_ == 0 ? 111 : 41;
      float bpm = stage_ == 0 ? 70.0f + index_ :
                  center_ + (index_ - 20) * (stage_ == 1 ? 0.1f : 0.01f);
      float value = score(bpm);
      if (value > bestScore_) {
        bestScore_ = value;
        bestBpm_ = bpm;
      }
      if (++index_ == limit) {
        if (stage_ < 2) {
          center_ = bestBpm_;
          bestScore_ = -1.0f;
          index_ = 0;
          ++stage_;
        } else {
          finishEstimate(now);
        }
      }
    }
  }

  void finishEstimate(uint32_t now) {
    estimating_ = false;
    if (now - estimateAnchor_ > 1800) return;
    if (bestScore_ < (locked_ ? keepStrength_ : lockStrength_)) {
      locked_ = false;
      mismatchCount_ = 0;
      return;
    }
    float angle = 0.0f;
    score(bestBpm_, &angle);
    bpm_ = bestBpm_;
    anchor_ = estimateAnchor_;
    const float period = 60000.0f / bpm_;
    phaseOffsetMs_ = angle * period / (2.0f * kPi);
    const float elapsed = static_cast<float>(now - anchor_);
    const float cycles = floorf((elapsed - phaseOffsetMs_) / period) + 1.0f;
    nextTick_ = now + static_cast<uint32_t>(lroundf(phaseOffsetMs_ + cycles * period - elapsed));
    periodMs_ = static_cast<uint32_t>(period);
    periodFraction_ = period - periodMs_;
    fraction_ = 0.0f;
    gridValid_ = locked_ = true;
  }
};
