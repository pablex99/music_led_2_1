#include "../src/beat_recovery.h"

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

extern "C" int runBeatRecoveryTests() {
  BeatDetector detector;
  BeatRecovery recovery;
  int ordinary = 0;
  int recovered = 0;
  for (uint32_t t = 75; t <= 15000; t += 75) {
    bool pulse = t % 450 == 0;
    auto result = detector.process(500.0f, pulse ? 100.0f : 10.0f, 10.0f, t);
    bool beat = recovery.process(result, t);
    ordinary += result.beat;
    recovered += beat && !result.beat;
  }
  CHECK(ordinary == 0);
  CHECK(recovered >= 10);
  CHECK(recovery.locked());

  detector.reset();
  recovery.reset();
  CHECK(!recovery.locked());
  for (uint32_t t = 75; t <= 15000; t += 75) {
    auto result = detector.process(100.0f, 10.0f, 30.0f, t);
    CHECK(!recovery.process(result, t));
  }
  CHECK(!recovery.locked());

  detector.reset();
  recovery.reset();
  int noAttack = 0;
  for (uint32_t t = 75; t <= 15000; t += 75) {
    auto result = detector.process(500.0f, 40.0f, 10.0f, t);
    noAttack += recovery.process(result, t);
  }
  CHECK(noAttack == 0);

  detector.reset();
  recovery.reset();
  int normalBeats = 0;
  for (uint32_t t = 75; t <= 12000; t += 75) {
    bool pulse = t > 750 && t % 450 == 0;
    auto result = detector.process(pulse ? 500.0f : 20.0f,
                                   pulse ? 100.0f : 10.0f, 10.0f, t);
    bool beat = recovery.process(result, t);
    if (result.audioActive) CHECK(beat == result.beat);
    normalBeats += result.beat;
  }
  CHECK(normalBeats >= 15);
  return 0;
}

#ifndef BEAT_TEST_WASM
int main() { return runBeatRecoveryTests(); }
#endif
