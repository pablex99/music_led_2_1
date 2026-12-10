#pragma once

#include <stdint.h>

class BeatDetector {
 public:
  struct Result {
    bool beat;
    bool audioActive;
    float noiseFloor;
    float bassOnset;
    float onsetThreshold;
    float bassShare;
    bool recoveryCandidate;
  };

  void reset() {
    *this = BeatDetector();
  }

  Result process(float rms, float bass, float other, uint32_t nowMs) {
    const float bassPower = bass * bass;
    const float otherPower = other * other;
    const float bassShare = bassPower / (bassPower + otherPower + 0.0001f);

    if (!initialized_) {
      initialized_ = true;
      startMs_ = nowMs;
      lastBeatMs_ = nowMs;
      noiseFloor_ = rms;
      calibrationSum_ = rms;
      calibrationSamples_ = 1;
      previousBass_ = bass;
      return {false, false, noiseFloor_, 0.0f, 0.0f, bassShare, false};
    }

    const float onset = maxValue(0.0f, bass - previousBass_);
    const float threshold = maxValue(onsetAverage_ * 2.2f, previousBass_ * 0.35f);
    const bool calibrated = static_cast<uint32_t>(nowMs - startMs_) >= 500;
    const bool audioActive = rms > maxValue(8.0f, noiseFloor_ * 1.5f);
    const bool attack = calibrated && rms > 8.0f && bassShare >= 0.55f &&
                        onset > threshold && onset > 1.0f;
    const bool recoveryCandidate = attack &&
        static_cast<uint32_t>(nowMs - lastCandidateMs_) >= 150;
    if (recoveryCandidate) lastCandidateMs_ = nowMs;
    const bool beat = attack && audioActive &&
                      static_cast<uint32_t>(nowMs - lastBeatMs_) >= 150;

    if (beat) {
      lastBeatMs_ = nowMs;
    }

    // Ignore short quiet gaps in music when updating the background.
    if (!calibrated) {
      calibrationSum_ += rms;
      ++calibrationSamples_;
      noiseFloor_ = calibrationSum_ / calibrationSamples_;
    } else if (rms < noiseFloor_ * 0.8f) {
      if (!quietSinceSet_) {
        quietSinceMs_ = nowMs;
        quietSinceSet_ = true;
      } else if (static_cast<uint32_t>(nowMs - quietSinceMs_) >= 2000) {
        noiseFloor_ += 0.08f * (rms - noiseFloor_);
      }
    } else {
      quietSinceSet_ = false;
      if (!audioActive &&
          static_cast<uint32_t>(nowMs - lastBeatMs_) > 2000) {
        noiseFloor_ += 0.001f * (rms - noiseFloor_);
      }
    }
    onsetAverage_ += 0.1f * (onset - onsetAverage_);
    previousBass_ = bass;

    return {beat, audioActive, noiseFloor_, onset, threshold, bassShare, recoveryCandidate};
  }

 private:
  static float maxValue(float a, float b) {
    return a > b ? a : b;
  }

  bool initialized_ = false;
  uint32_t startMs_ = 0;
  uint32_t lastBeatMs_ = 0;
  uint32_t lastCandidateMs_ = 0;
  uint32_t quietSinceMs_ = 0;
  bool quietSinceSet_ = false;
  float noiseFloor_ = 0.0f;
  float calibrationSum_ = 0.0f;
  uint32_t calibrationSamples_ = 0;
  float onsetAverage_ = 0.0f;
  float previousBass_ = 0.0f;
};
