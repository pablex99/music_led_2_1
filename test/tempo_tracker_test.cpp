#include "../src/tempo_tracker.h"

#include <cmath>
#include <cstdio>
#include <cstring>

#define CHECK(condition) do { if (!(condition)) { \
  std::fprintf(stderr, "Fallo en linea %d: %s\n", __LINE__, #condition); return 1; \
} } while (0)

int replay() {
  TempoTracker tracker;
  unsigned int now, beat, gap;
  uint32_t previous = 0;
  bool initialized = false;
  while (std::scanf("%u %u %u", &now, &beat, &gap) == 3) {
    if (gap) {
      tracker.reset();
    } else if (initialized) {
      for (uint32_t t = previous + 1; t <= now; ++t) {
        if (tracker.tick(t)) std::printf("%u predicho\n", t);
      }
    }
    if (tracker.process(now, beat != 0)) std::printf("%u detector\n", now);
    previous = now;
    initialized = true;
  }
  return std::ferror(stdin) ? 1 : 0;
}

int main(int argc, char **argv) {
  if (argc == 2 && std::strcmp(argv[1], "--replay") == 0) return replay();
  TempoTracker tracker;
  int pauseFlashes = 0;
  int firstFlashes = 0;
  uint32_t lastFlash = 0;
  bool flashed = false;
  for (uint32_t t = 0; t <= 48000; ++t) {
    bool flash = tracker.tick(t);
    if (t % 25 == 0) {
      bool beat = (t < 12000 && t % 500 == 0) ||
                  (t >= 16000 && (t - 16000) % 400 == 0);
      if (tracker.process(t, beat)) {
        CHECK(!flash);
        flash = true;
      }
    }
    if (flash) {
      if (flashed) CHECK(t - lastFlash >= 150);
      flashed = true;
      lastFlash = t;
      if (t < 12000) ++firstFlashes;
      if (t >= 13000 && t < 15000) ++pauseFlashes;
    }
    if (t == 11500) {
      CHECK(tracker.locked());
      CHECK(std::fabs(tracker.bpm() - 120.0f) < 1.0f);
      CHECK(tracker.predictedPeriodMs() >= 495 && tracker.predictedPeriodMs() <= 505);
    }
  }
  CHECK(firstFlashes >= 22);
  CHECK(pauseFlashes >= 3 && pauseFlashes <= 5);
  CHECK(tracker.locked());
  CHECK(std::fabs(tracker.bpm() - 150.0f) < 1.0f);

  tracker.reset();
  CHECK(!tracker.locked());
  CHECK(tracker.predictedPeriodMs() == 0);
  CHECK(!tracker.tick(49000));
  CHECK(tracker.process(49000, true));
  CHECK(!tracker.process(49050, true));

  tracker.reset();
  const uint32_t start = 0xffffe000u;
  for (uint32_t elapsed = 0; elapsed <= 12000; elapsed += 25) {
    uint32_t now = start + elapsed;
    tracker.tick(now);
    tracker.process(now, elapsed % 500 == 0);
  }
  CHECK(tracker.locked());
  CHECK(std::fabs(tracker.bpm() - 120.0f) < 1.0f);
  std::puts("Pruebas de tempo correctas");
  return 0;
}
