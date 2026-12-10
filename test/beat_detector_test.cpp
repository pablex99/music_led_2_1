#include "../src/beat_detector.h"

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

extern "C" int runBeatDetectorTests() {
  BeatDetector detector;
  uint32_t now = 0;
  auto frame = [&](float rms, float bass, float other) {
    now += 64;
    return detector.process(rms, bass, other, now);
  };

  for (int i = 0; i < 80; ++i) {
    auto result = frame(100.0f + (i % 5), 10.0f + (i % 3), 30.0f);
    CHECK(!result.beat);
  }

  for (int i = 0; i < 80; ++i) {
    auto result = frame(400.0f, 20.0f + (i % 3), 100.0f + (i % 7) * 10);
    CHECK(!result.beat);
  }

  for (int i = 0; i < 3000; ++i) {
    CHECK(!frame(400.0f, 20.0f, 100.0f).beat);
  }
  CHECK(frame(450.0f, 100.0f, 20.0f).beat);

  const float levels[] = {160.0f, 320.0f, 800.0f};
  for (float level : levels) {
    for (int i = 0; i < 10; ++i) {
      CHECK(!frame(level, 10.0f, 15.0f).beat);
    }
    CHECK(frame(level * 1.5f, 80.0f, 20.0f).beat);
    CHECK(!frame(level * 1.5f, 120.0f, 20.0f).beat);
  }

  for (int i = 0; i < 200; ++i) {
    frame(i % 4 == 0 ? 20.0f : 400.0f, 20.0f, 30.0f);
  }
  auto afterGaps = frame(100.0f, 10.0f, 30.0f);
  CHECK(afterGaps.noiseFloor > 80.0f);
  CHECK(!afterGaps.audioActive);

  for (int i = 0; i < 100; ++i) {
    CHECK(!frame(100.0f, 10.0f, 30.0f).beat);
  }

  for (int i = 0; i < 80; ++i) {
    frame(30.0f, 5.0f, 10.0f);
  }
  auto quieter = frame(30.0f, 5.0f, 10.0f);
  CHECK(quieter.noiseFloor < 50.0f);

  detector.reset();
  auto initial = frame(500.0f, 80.0f, 20.0f);
  CHECK(!initial.beat);
  CHECK(!frame(900.0f, 150.0f, 20.0f).beat);

  detector.reset();
  frame(400.0f, 10.0f, 30.0f);
  for (int i = 0; i < 7; ++i) frame(100.0f, 10.0f, 30.0f);
  CHECK(frame(100.0f, 10.0f, 30.0f).noiseFloor < 150.0f);

  return 0;
}

#ifndef BEAT_TEST_WASM
int main() {
  return runBeatDetectorTests();
}
#endif
