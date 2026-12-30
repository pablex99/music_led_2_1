#include "../src/flash_duration.h"

#define CHECK(condition) do { if (!(condition)) return __LINE__; } while (0)

extern "C" int runFlashDurationTests() {
  FlashDuration duration;
  duration.start(1000);
  CHECK(duration.durationMs(0) == 80);
  CHECK(duration.durationMs(100) == 80);

  duration.start(1500);
  CHECK(duration.durationMs(0) == 80);
  CHECK(duration.durationMs(50) == 290);
  CHECK(duration.durationMs(100) == 500);
  CHECK(duration.durationMs(255) == 500);
  CHECK(duration.levelAt(1600, 100, false) == 255);
  CHECK(duration.levelAt(2200, 100, false) == 255);
  CHECK(duration.levelAt(1750, 100, true) == 141);
  CHECK(duration.levelAt(2200, 100, true) == 26);
  CHECK(duration.levelAt(1790, 50, true) == 0);
  CHECK(duration.levelAt(1580, 0, false) == 0);

  duration.start(2000);
  duration.start(2500);
  duration.start(3500);
  CHECK(duration.durationMs(100) == 500);
  duration.start(5501);
  CHECK(duration.durationMs(100) == 80);
  duration.start(5901);
  CHECK(duration.durationMs(100) == 400);

  duration.reset();
  for (uint32_t t = 0; t <= 2500; t += 500) duration.start(t);
  duration.start(2900);
  duration.start(3300);
  duration.start(3700);
  CHECK(duration.durationMs(100) == 400);
  duration.reset();
  duration.start(1000);
  duration.start(1150);
  CHECK(duration.durationMs(100) == 150);

  duration.reset();
  duration.start(1000, 400);
  CHECK(duration.durationMs(100) == 400);
  CHECK(duration.levelAt(1400, 100, true) == 26);
  CHECK(duration.levelAt(1800, 100, false) == 255);
  duration.start(1500, 600);
  CHECK(duration.durationMs(50) == 340);
  CHECK(duration.levelAt(1800, 100, true) == 141);

  duration.reset();
  duration.start(0xffffff00u);
  duration.start(0x000000f4u);
  CHECK(duration.durationMs(100) == 500);
  CHECK(duration.levelAt(0x000001f4u, 100, true) > 0);
  duration.reset();
  CHECK(duration.durationMs(100) == 80);
  return 0;
}

#ifdef FLASH_TEST_DLL
extern "C" int DllMainCRTStartup(void *, unsigned long, void *) { return 1; }
#else
int main() {
  return runFlashDurationTests();
}
#endif
