#pragma once

#include <stddef.h>
#include <stdint.h>

struct MusicConfig {
  uint8_t submode;
  uint16_t stepMs;
  uint8_t durationPercent;
  bool fadeEnabled;
  uint8_t transitionPercent;
  uint8_t brightnessPercent;
};

inline bool parseMusicConfig(const char *data, size_t length, MusicConfig &config) {
  if (length < 4 || length > 20 || data[0] != 'M' || data[1] != '2' || data[2] != ',') {
    return false;
  }
  const uint32_t limits[] = {1, 5000, 100, 1, 100, 100};
  uint32_t values[6] = {};
  size_t pos = 3;
  for (size_t field = 0; field < 6; ++field) {
    size_t digits = 0;
    while (pos < length && data[pos] != ',') {
      const char c = data[pos++];
      uint32_t digit;
      if (c >= '0' && c <= '9') digit = c - '0';
      else if (c >= 'A' && c <= 'Z') digit = c - 'A' + 10;
      else if (c >= 'a' && c <= 'z') digit = c - 'a' + 10;
      else return false;
      if (digit > limits[field] || values[field] > (limits[field] - digit) / 36) {
        return false;
      }
      values[field] = values[field] * 36 + digit;
      ++digits;
    }
    if (digits == 0 || (field < 5 && pos == length) || (field == 5 && pos != length)) {
      return false;
    }
    if (field < 5) ++pos;
  }
  if (values[1] < 5) return false;
  config = {static_cast<uint8_t>(values[0]), static_cast<uint16_t>(values[1]),
            static_cast<uint8_t>(values[2]), values[3] != 0,
            static_cast<uint8_t>(values[4]), static_cast<uint8_t>(values[5])};
  return true;
}
