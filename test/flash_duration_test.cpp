#include "../src/flash_duration.h"
#include "../src/music_config.h"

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
  CHECK(duration.levelAt(1780, 50, true, 0) == 255);
  CHECK(duration.levelAt(1790, 50, true, 0) == 0);
  CHECK(duration.levelAt(1645, 50, true, 50) == 255);
  CHECK(duration.levelAt(1718, 50, true, 50) < 255);
  CHECK(duration.levelAt(1718, 50, true, 50) > 1);
  CHECK(duration.levelAt(1780, 50, false, 100) == 255);
  CHECK(duration.levelAt(1790, 50, false, 100) == 0);
  CHECK(duration.levelAt(1750, 100, true, 100) == 141);
  CHECK(duration.levelAt(2000, 100, true, 0) == 26);
  CHECK(FlashDuration::scaleChannel(255, 255, 0) == 0);
  CHECK(FlashDuration::scaleChannel(255, 255, 50) == 127);
  CHECK(FlashDuration::scaleChannel(255, 255, 100) == 255);
  CHECK(FlashDuration::scaleChannel(255, 26, 50) == 13);
  CHECK(FlashDuration::scaleChannel(0, 255, 100) == 0);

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

  MusicConfig config = {};
  const char full[] = "M2,1,3UW,2S,1,2S,2S";
  CHECK(parseMusicConfig(full, sizeof(full) - 1, config));
  CHECK(config.submode == 1 && config.stepMs == 5000 && config.durationPercent == 100);
  CHECK(config.fadeEnabled && config.transitionPercent == 100 && config.brightnessPercent == 100);
  const char minimum[] = "M2,0,5,0,0,0,0";
  CHECK(parseMusicConfig(minimum, sizeof(minimum) - 1, config));
  CHECK(config.stepMs == 5 && !config.fadeEnabled && config.brightnessPercent == 0);
  const char invalid[] = "M2,1,3UW,2T,1,2S,2S";
  CHECK(!parseMusicConfig(invalid, sizeof(invalid) - 1, config));
  CHECK(config.stepMs == 5 && config.brightnessPercent == 0);
  const char missing[] = "M2,1,5,0,1,,2S";
  CHECK(!parseMusicConfig(missing, sizeof(missing) - 1, config));
  const char excess[] = "M2,1,5,0,1,2S,2S,0";
  CHECK(!parseMusicConfig(excess, sizeof(excess) - 1, config));
  const char invalidStep[] = "M2,1,4,0,1,2S,2S";
  CHECK(!parseMusicConfig(invalidStep, sizeof(invalidStep) - 1, config));
  const char invalidCharacter[] = "M2,0,5,0,0,0,!";
  CHECK(!parseMusicConfig(invalidCharacter, sizeof(invalidCharacter) - 1, config));
  const char tooLong[] = "M2,0,0000000005,0,0,0,0";
  CHECK(!parseMusicConfig(tooLong, sizeof(tooLong) - 1, config));
  return 0;
}

#ifdef FLASH_TEST_DLL
extern "C" int DllMainCRTStartup(void *, unsigned long, void *) { return 1; }
#else
int main() {
  return runFlashDurationTests();
}
#endif
