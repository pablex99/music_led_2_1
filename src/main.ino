
// ===============================
// INCLUDES
// ===============================
#include <Arduino.h>
#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>
#include <arduinoFFT.h>
#include <atomic>
#include <vector>
#include "beat_detector.h"
#include "flash_duration.h"
#include "music_config.h"

#ifndef MUSIC_PREDICTION_EXPERIMENTAL
#define MUSIC_PREDICTION_EXPERIMENTAL 0
#endif
#if MUSIC_PREDICTION_EXPERIMENTAL
#include "tempo_tracker.h"
#include "beat_recovery.h"
#endif
// ===============================
// DEFINES Y UUIDs BLE
// ===============================
#define SERVICE_UUID        "0000ffe0-0000-1000-8000-00805f9b34fb"
#define CHARACTERISTIC_UUID "0000ffe1-0000-1000-8000-00805f9b34fb"

// ===============================
// CONFIGURACIÓN DE PINES
// ===============================
const int micPin = 35;      // Entrada del micrófono (MAX9814 OUT)
const int redPin = 26;      // PWM para canal Rojo
const int greenPin = 27;    // PWM para canal Verde
const int bluePin = 33;     // PWM para canal Azul

// ===============================
// CONFIGURACIÓN PWM
// ===============================
const int pwmFreq = 5000;
const int pwmResolution = 8;
const int pwmMax = 255;
const int redChannel = 0;
const int greenChannel = 1;
const int blueChannel = 2;

// ===============================
// CONFIGURACIÓN FFT (ANÁLISIS DE AUDIO)
// ===============================
const int samples = 256;
const double samplingFrequency = 4000.0;
const unsigned long samplingPeriodUs = static_cast<unsigned long>(1000000.0 / samplingFrequency);
double vReal[samples];
double vImag[samples];
ArduinoFFT<double> FFT(vReal, vImag, samples, samplingFrequency);

struct MeasurementReport {
  double rms = 0.0;
  double rawRms = 0.0;
  double agcGain = 0.0;
  bool audioSilent = true;
  bool beatDetected = false;
  bool beatRecovered = false;
  float beatBrightness = 0.0f;
  float noiseFloor = 0.0f;
  float bassOnset = 0.0f;
  float onsetThreshold = 0.0f;
  float bassShare = 0.0f;
  int clippedSamples = 0;
};

MeasurementReport lastMeasurement;
unsigned long lastMeasurementPrintMs = 0;
const unsigned long measurementPrintIntervalMs = 500;

// ===============================
// VARIABLES DE MODOS DE OPERACIÓN
// ===============================
bool musicMode = false;
bool rainbowMode = false;
bool manualMode = true;
bool debugEnabled = true;
bool traceEnabled = false;
uint32_t traceSequence = 0;
uint32_t traceDropped = 0;
uint16_t traceSamples[samples];

#define DEBUG_PRINTF(...) do { if (debugEnabled && !traceEnabled) Serial.printf(__VA_ARGS__); } while (0)

// ===============================
// VARIABLES PARA MODO ARCOÍRIS
// ===============================
unsigned long lastColorChange = 0;
int rainbowHue = 0;
unsigned long rainbowIntervalMs = 30;
float rainbowBrightness = 1.0f;

// ===============================
// VARIABLES PARA DETECCIÓN DE BEAT
// ===============================
BeatDetector beatDetector;
unsigned long lastBeatFlashOn = 0;
bool beatFlashActive = false;
int flashRed = 0, flashGreen = 0, flashBlue = 0;
uint8_t lastFlashLevel = 255;
uint8_t lastFlashBrightness = 100;
unsigned long lastFlashRenderMs = 0;
FlashDuration flashDuration;
std::atomic<uint8_t> flashDurationPercent{0};
std::atomic<bool> flashFadeEnabled{false};
std::atomic<uint8_t> flashTransitionPercent{100};
std::atomic<uint8_t> musicBrightnessPercent{100};
std::atomic<bool> resetFlashDuration{false};
#if MUSIC_PREDICTION_EXPERIMENTAL
TempoTracker tempoTracker;
BeatRecovery beatRecovery;
float predictedFlashBrightness = 0.2f;
#endif

// ===============================
// CONFIG MUSIC SUBMODE + MULTICOLOR
// ===============================
int musicSubmode = 0; // 0 = monocolor, 1 = multicolor
unsigned long musicStepMs = 200;
int musicHue = 0;
unsigned long lastMusicStepTime = 0;

// ===============================
// VARIABLES DE COLOR MANUAL Y MÚSICA
// ===============================
int redVal = 0, greenVal = 0, blueVal = 0;
int musicRed = 0, musicGreen = 0, musicBlue = 255;

// ===============================
// OBJETOS BLE
// ===============================
BLECharacteristic *pCharacteristic = nullptr;

// ===============================
// PROTOTIPOS
// ===============================
void detectBeatAndReact();
void updateBeatFlash();
float startBeatFlash(unsigned long nowMs, float brightness);
void setManualMode();
void setMusicMode();
void setRainbowMode();
void setColor(int r, int g, int b);
void applyColor(int r, int g, int b);
void applyRainbowColor(int hue);
void hsvHueToRgbInt(int hue, int &outR, int &outG, int &outB, float brightness = 1.0f);
void logMeasurementReport(bool force = false);
void printMeasurementReport();
void sendAudioTrace(uint32_t firstUs, uint32_t lastUs, unsigned int lateSamples);
void handleSerialConsole();
void printSerialHelp();
const char *currentModeLabel();

// ===============================
// UTILIDADES
// ===============================
std::vector<String> split(const String &str, char sep) {
  std::vector<String> tokens;
  int start = 0;
  int idx = str.indexOf(sep, start);
  while (idx >= 0) {
    tokens.push_back(str.substring(start, idx));
    start = idx + 1;
    idx = str.indexOf(sep, start);
  }
  tokens.push_back(str.substring(start));
  return tokens;
}

const char *currentModeLabel() {
  if (musicMode) return "MUSIC";
  if (rainbowMode) return "RAINBOW";
  if (manualMode) return "MANUAL";
  return "IDLE";
}

void printMeasurementReport() {
  Serial.printf(
    "[MEAS] mode=%s beat=%d recovered=%d silent=%d rms=%.1f raw=%.1f gain=%.2f bright=%.2f noise=%.1f onset=%.1f threshold=%.1f bass=%.2f clipped=%d\n",
    currentModeLabel(),
    lastMeasurement.beatDetected,
    lastMeasurement.beatRecovered,
    lastMeasurement.audioSilent,
    lastMeasurement.rms,
    lastMeasurement.rawRms,
    lastMeasurement.agcGain,
    lastMeasurement.beatBrightness,
    lastMeasurement.noiseFloor,
    lastMeasurement.bassOnset,
    lastMeasurement.onsetThreshold,
    lastMeasurement.bassShare,
    lastMeasurement.clippedSamples
  );
}

void logMeasurementReport(bool force) {
  if (traceEnabled && !force) return;
  if (!debugEnabled && !force) return;
  unsigned long now = millis();
  if (!force && (now - lastMeasurementPrintMs) < measurementPrintIntervalMs) return;
  lastMeasurementPrintMs = now;
  printMeasurementReport();
}

void printSerialHelp() {
  Serial.println("[SER] Comandos disponibles por USB:");
  Serial.println("      HELP                -> Muestra este texto");
  Serial.println("      STATS / INFO        -> Imprime la última medición de audio");
  Serial.println("      DEBUG <0|1>         -> Desactiva/activa captura y logs");
  Serial.println("      TRACE <0|1>         -> Desactiva/activa visualización de audio");
  Serial.println("      MODE <MUSIC|RAINBOW|MANUAL> -> Cambia de modo rápidamente");
  Serial.println("      COLOR <R G B>       -> Fuerza color manual (0-255)");
#if MUSIC_PREDICTION_EXPERIMENTAL
  Serial.println("      Firmware experimental: prediccion de ritmo activa en modo MUSIC");
#else
  Serial.println("      Firmware normal: destellos solo por deteccion");
#endif
}

void handleSerialConsole() {
  while (Serial.available()) {
    String line = Serial.readStringUntil('\n');
    line.trim();
    if (line.length() == 0) {
      continue;
    }

    std::vector<String> rawTokens = split(line, ' ');
    std::vector<String> tokens;
    for (const auto &token : rawTokens) {
      if (token.length() > 0) {
        tokens.push_back(token);
      }
    }
    if (tokens.empty()) {
      continue;
    }

    String cmd = tokens[0];
    cmd.toUpperCase();

    if (cmd == "HELP") {
      printSerialHelp();
      continue;
    }

    if (cmd == "STATS" || cmd == "INFO") {
      logMeasurementReport(true);
      continue;
    }

    if (cmd == "DEBUG" && tokens.size() >= 2) {
      debugEnabled = tokens[1].toInt() != 0;
      Serial.printf("[SER] DEBUG %s\n", debugEnabled ? "ON" : "OFF");
      continue;
    }

    if (cmd == "TRACE" && tokens.size() == 2 &&
        (tokens[1] == "0" || tokens[1] == "1")) {
      traceEnabled = tokens[1] == "1";
      traceSequence = 0;
      traceDropped = 0;
      Serial.printf("[SER] TRACE %s\n", traceEnabled ? "ON" : "OFF");
      continue;
    }

    if (cmd == "MODE" && tokens.size() >= 2) {
      String mode = tokens[1];
      mode.toUpperCase();
      if (mode == "MUSIC") {
        setMusicMode();
      } else if (mode == "RAINBOW") {
        setRainbowMode();
      } else if (mode == "MANUAL") {
        setManualMode();
      } else {
        Serial.println("[SER] Modo no reconocido. Usa MUSIC/RAINBOW/MANUAL");
        continue;
      }
      Serial.printf("[SER] Modo cambiado a %s\n", currentModeLabel());
      continue;
    }

    if (cmd == "COLOR" && tokens.size() >= 4) {
      int r = tokens[1].toInt();
      int g = tokens[2].toInt();
      int b = tokens[3].toInt();
      setColor(r, g, b);
      setManualMode();
      Serial.printf("[SER] COLOR manual: %d,%d,%d\n", r, g, b);
      continue;
    }

    Serial.println("[SER] Comando no reconocido. Escribe HELP para ver opciones.");
  }
}

class MyServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer *pServer) override {
    Serial.println("[BLE] Dispositivo conectado");
  }

  void onDisconnect(BLEServer *pServer) override {
    Serial.println("[BLE] Dispositivo desconectado");
    pServer->startAdvertising();
  }
};

class MyCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *pChar) override {
    std::string rxValue = pChar->getValue();
    if (rxValue.empty()) return;

    if (rxValue.length() == 3) {
      int r = static_cast<uint8_t>(rxValue[0]);
      int g = static_cast<uint8_t>(rxValue[1]);
      int b = static_cast<uint8_t>(rxValue[2]);
      setColor(r, g, b);
      musicRed = r;
      musicGreen = g;
      musicBlue = b;
      setManualMode();
      Serial.printf("[BLE] Color manual: %d,%d,%d\n", r, g, b);
      return;
    }

    if (rxValue.length() >= 2 && rxValue[0] == 'M' && rxValue[1] == '2') {
      MusicConfig config;
      if (!parseMusicConfig(rxValue.data(), rxValue.length(), config)) {
        Serial.println("[BLE] Configuracion de musica invalida");
        return;
      }
      musicSubmode = config.submode;
      musicStepMs = config.stepMs;
      flashDurationPercent.store(config.durationPercent);
      flashFadeEnabled.store(config.fadeEnabled);
      flashTransitionPercent.store(config.transitionPercent);
      musicBrightnessPercent.store(config.brightnessPercent);
      setMusicMode();
      Serial.printf("[BLE] MUSIC sub=%d step=%lu duracion=%d%% fade=%d transicion=%d%% brillo=%d%%\n",
                    musicSubmode, musicStepMs, config.durationPercent, config.fadeEnabled,
                    config.transitionPercent, config.brightnessPercent);
      return;
    }

    String cmd = String(rxValue.c_str());
    cmd.trim();
    auto parts = split(cmd, ',');
    if (parts.empty()) return;

    if (parts[0] == "MANUAL" && parts.size() >= 4) {
      int r = parts[1].toInt();
      int g = parts[2].toInt();
      int b = parts[3].toInt();
      setColor(r, g, b);
      setManualMode();
      Serial.printf("[BLE] MANUAL comando: %d,%d,%d\n", r, g, b);
    } else if (parts[0] == "DEBUG" && parts.size() >= 2) {
      debugEnabled = parts[1].toInt() != 0;
      Serial.printf("[BLE] DEBUG %s\n", debugEnabled ? "ON" : "OFF");
    } else if (parts[0] == "MUSIC" && parts.size() >= 4) {
      uint8_t durationPercent = 0;
      if (parts.size() >= 5) {
        const String &value = parts[4];
        bool valid = value.length() > 0 && value.length() <= 3;
        for (unsigned int i = 0; i < value.length(); ++i) {
          if (value[i] < '0' || value[i] > '9') valid = false;
        }
        if (!valid || value.toInt() > 100) {
          Serial.println("[BLE] Duracion de destello invalida (0-100)");
          return;
        }
        durationPercent = static_cast<uint8_t>(value.toInt());
      }
      musicSubmode = parts[2].toInt();
      musicSubmode = constrain(musicSubmode, 0, 1);
      musicStepMs = max(5UL, static_cast<unsigned long>(parts[3].toInt()));
      flashDurationPercent.store(durationPercent);
      flashFadeEnabled.store(parts[1] == "401");
      flashTransitionPercent.store(100);
      musicBrightnessPercent.store(100);
      setMusicMode();
      Serial.printf("[BLE] MUSIC automatico sub=%d step=%lu duracion=%d%% fade=%d\n",
                    musicSubmode, musicStepMs, durationPercent, flashFadeEnabled.load());
    } else if (parts[0] == "RAINBOW" && parts.size() >= 3) {
      rainbowIntervalMs = max(5UL, static_cast<unsigned long>(parts[1].toInt()));
      int bright = parts[2].toInt();
      rainbowBrightness = constrain(bright / 100.0f, 0.05f, 1.0f);
      rainbowHue = 0;
      setRainbowMode();
      Serial.printf("[BLE] RAINBOW speed=%lu brightness=%.2f\n", rainbowIntervalMs, rainbowBrightness);
    } else if (parts[0] == "COLOR" && parts.size() >= 4) {
      int r = parts[1].toInt();
      int g = parts[2].toInt();
      int b = parts[3].toInt();
      setColor(r, g, b);
      setManualMode();
      Serial.printf("[BLE] COLOR comando: %d,%d,%d\n", r, g, b);
    } else {
      Serial.println("[BLE] Comando no reconocido");
    }
  }
};

// ===============================
// FUNCIONES DE COLOR Y MODOS
// ===============================
void setColor(int r, int g, int b) {
  redVal = constrain(r, 0, pwmMax);
  greenVal = constrain(g, 0, pwmMax);
  blueVal = constrain(b, 0, pwmMax);
  applyColor(redVal, greenVal, blueVal);
}

void applyColor(int r, int g, int b) {
  ledcWrite(redChannel, constrain(r, 0, pwmMax));
  ledcWrite(greenChannel, constrain(g, 0, pwmMax));
  ledcWrite(blueChannel, constrain(b, 0, pwmMax));
}

void setManualMode() {
  manualMode = true;
  musicMode = false;
  rainbowMode = false;
}

void setMusicMode() {
  if (!musicMode) {
    beatDetector.reset();
    resetFlashDuration.store(true);
#if MUSIC_PREDICTION_EXPERIMENTAL
    tempoTracker.reset();
    beatRecovery.reset();
    predictedFlashBrightness = 0.2f;
#endif
    beatFlashActive = false;
    applyColor(0, 0, 0);
  }
  manualMode = false;
  musicMode = true;
  rainbowMode = false;
}

void setRainbowMode() {
  manualMode = false;
  musicMode = false;
  rainbowMode = true;
  lastColorChange = millis();
}

// ===============================
// FUNCIONES DE COLOR (HSV/RGB, RAINBOW)
// ===============================
void applyRainbowColor(int hue) {
  float r, g, b;
  int region = hue / 60;
  float f = (hue / 60.0f) - region;
  float q = 1.0f - f;
  switch (region) {
    case 0: r = 1; g = f; b = 0; break;
    case 1: r = q; g = 1; b = 0; break;
    case 2: r = 0; g = 1; b = f; break;
    case 3: r = 0; g = q; b = 1; break;
    case 4: r = f; g = 0; b = 1; break;
    default: r = 1; g = 0; b = q; break;
  }
  int rv = static_cast<int>(r * 255.0f * rainbowBrightness);
  int gv = static_cast<int>(g * 255.0f * rainbowBrightness);
  int bv = static_cast<int>(b * 255.0f * rainbowBrightness);
  applyColor(rv, gv, bv);
}

void hsvHueToRgbInt(int hue, int &outR, int &outG, int &outB, float brightness) {
  float r, g, b;
  int region = hue / 60;
  float f = (hue / 60.0f) - region;
  float q = 1.0f - f;
  switch (region) {
    case 0: r = 1; g = f; b = 0; break;
    case 1: r = q; g = 1; b = 0; break;
    case 2: r = 0; g = 1; b = f; break;
    case 3: r = 0; g = q; b = 1; break;
    case 4: r = f; g = 0; b = 1; break;
    default: r = 1; g = 0; b = q; break;
  }
  outR = static_cast<int>(constrain(r * 255.0f * brightness, 0.0f, static_cast<float>(pwmMax)));
  outG = static_cast<int>(constrain(g * 255.0f * brightness, 0.0f, static_cast<float>(pwmMax)));
  outB = static_cast<int>(constrain(b * 255.0f * brightness, 0.0f, static_cast<float>(pwmMax)));
}

// ===============================
// FUNCIONES DE AUDIO Y BEAT
// ===============================
void renderBeatFlash(uint8_t level, uint8_t brightness) {
  applyColor(FlashDuration::scaleChannel(flashRed, level, brightness),
             FlashDuration::scaleChannel(flashGreen, level, brightness),
             FlashDuration::scaleChannel(flashBlue, level, brightness));
  lastFlashLevel = level;
  lastFlashBrightness = brightness;
}

void updateBeatFlash() {
  if (resetFlashDuration.exchange(false)) flashDuration.reset();
  unsigned long nowMs = millis();
  if (musicMode && beatFlashActive) {
    const uint8_t percent = flashDurationPercent.load();
    const bool fade = flashFadeEnabled.load();
    const uint8_t brightness = musicBrightnessPercent.load();
    if (percent < 100 && nowMs - lastBeatFlashOn >= flashDuration.durationMs(percent)) {
      beatFlashActive = false;
      applyColor(0, 0, 0);
    } else if ((fade || lastFlashLevel != 255 || brightness != lastFlashBrightness) &&
               nowMs - lastFlashRenderMs >= 10) {
      const uint8_t level = flashDuration.levelAt(
          nowMs, percent, fade, flashTransitionPercent.load());
      if (level != lastFlashLevel || brightness != lastFlashBrightness) {
        renderBeatFlash(level, brightness);
      }
      lastFlashRenderMs = nowMs;
    }
  }
#if MUSIC_PREDICTION_EXPERIMENTAL
  if (musicMode) {
    if (tempoTracker.tick(nowMs)) startBeatFlash(nowMs, predictedFlashBrightness);
  }
#endif
}

float startBeatFlash(unsigned long nowMs, float brightness) {
  if (musicSubmode == 1) brightness *= rainbowBrightness;
  brightness = constrain(brightness, 0.15f, 1.0f);
  if (resetFlashDuration.exchange(false)) flashDuration.reset();
  uint32_t predictedPeriodMs = 0;
#if MUSIC_PREDICTION_EXPERIMENTAL
  predictedPeriodMs = tempoTracker.predictedPeriodMs();
#endif
  flashDuration.start(nowMs, predictedPeriodMs);
  lastBeatFlashOn = nowMs;
  lastFlashRenderMs = nowMs;
  beatFlashActive = true;
  flashRed = static_cast<int>(musicRed * brightness);
  flashGreen = static_cast<int>(musicGreen * brightness);
  flashBlue = static_cast<int>(musicBlue * brightness);
  renderBeatFlash(255, musicBrightnessPercent.load());
  return brightness;
}

void sendAudioTrace(uint32_t firstUs, uint32_t lastUs, unsigned int lateSamples) {
  static const char alphabet[] =
    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  char line[768];
  uint32_t sequence = traceSequence++;
  int headerLength = snprintf(
    line, sizeof(line),
    "[TRACE1] %lu %lu %lu %lu %u %s %d %.1f %.1f %.1f %.1f %.3f %d ",
    static_cast<unsigned long>(sequence),
    static_cast<unsigned long>(firstUs),
    static_cast<unsigned long>(lastUs),
    static_cast<unsigned long>(traceDropped),
    lateSamples, currentModeLabel(), lastMeasurement.beatDetected,
    lastMeasurement.rawRms, lastMeasurement.noiseFloor,
    lastMeasurement.bassOnset, lastMeasurement.onsetThreshold,
    lastMeasurement.bassShare, lastMeasurement.clippedSamples);
  if (headerLength < 0 ||
      static_cast<size_t>(headerLength) + samples * 2 + 1 > sizeof(line)) {
    ++traceDropped;
    return;
  }
  size_t length = static_cast<size_t>(headerLength);
  for (int i = 0; i < samples; ++i) {
    line[length++] = alphabet[traceSamples[i] >> 6];
    line[length++] = alphabet[traceSamples[i] & 63];
  }
  line[length++] = '\n';
  if (Serial.availableForWrite() < static_cast<int>(length)) {
    ++traceDropped;
    return;
  }
  Serial.write(reinterpret_cast<const uint8_t *>(line), length);
}

void detectBeatAndReact() {
  static float smoothedRms = 0.0f;
  unsigned long sampleTime = micros();
  int clippedSamples = 0;
  uint32_t firstSampleUs = 0;
  uint32_t lastSampleUs = 0;
  unsigned int lateSamples = 0;

  for (int i = 0; i < samples; ++i) {
    while (micros() - sampleTime < samplingPeriodUs) {
      updateBeatFlash();
    }
    sampleTime += samplingPeriodUs;
    uint32_t actualSampleUs = micros();
    if (i == 0) firstSampleUs = actualSampleUs;
    lastSampleUs = actualSampleUs;
    if (actualSampleUs - sampleTime >= samplingPeriodUs) ++lateSamples;
    double sample = analogRead(micPin);
    if (traceEnabled) traceSamples[i] = static_cast<uint16_t>(sample);
    if (sample <= 5 || sample >= 4090) ++clippedSamples;
    vReal[i] = sample;
    vImag[i] = 0;
  }

  double mean = 0.0;
  for (int i = 0; i < samples; ++i) mean += vReal[i];
  mean /= samples;

  double maxAbs = 1.0;
  double sumSquares = 0.0;
  for (int i = 0; i < samples; ++i) {
    double centered = vReal[i] - mean;
    vReal[i] = centered;
    maxAbs = max(maxAbs, fabs(centered));
    sumSquares += centered * centered;
  }

  double rawRms = sqrt(sumSquares / samples);
  double agcGain = constrain(1300.0 / maxAbs, 0.35, 8.0);
  double rms = rawRms * agcGain;
  smoothedRms = smoothedRms == 0.0f ? rms : 0.85f * smoothedRms + 0.15f * rms;
  float brightness = constrain(smoothedRms / 900.0f, 0.2f, 1.0f);

  FFT.windowing(FFT_WIN_TYP_HAMMING, FFT_FORWARD);
  FFT.compute(FFT_FORWARD);
  FFT.complexToMagnitude();

  double bassPower = 0.0;
  double otherPower = 0.0;
  for (int bin = 3; bin <= 96; ++bin) {
    double power = vReal[bin] * vReal[bin];
    if (bin <= 10) bassPower += power;
    else otherPower += power;
  }

  unsigned long nowMs = millis();
  BeatDetector::Result result = beatDetector.process(
    rawRms, sqrt(bassPower) / samples, sqrt(otherPower) / samples, nowMs);
  bool beat = result.beat;
#if MUSIC_PREDICTION_EXPERIMENTAL
  if (musicMode) beat = beatRecovery.process(result, nowMs);
#endif
  if (musicMode) {
#if MUSIC_PREDICTION_EXPERIMENTAL
    predictedFlashBrightness = brightness;
    if (tempoTracker.process(nowMs, beat)) brightness = startBeatFlash(nowMs, brightness);
#else
    if (result.beat) brightness = startBeatFlash(nowMs, brightness);
#endif
  }
  updateBeatFlash();

  lastMeasurement.rms = smoothedRms;
  lastMeasurement.rawRms = rawRms;
  lastMeasurement.agcGain = agcGain;
  lastMeasurement.beatBrightness = brightness;
  lastMeasurement.audioSilent = !result.audioActive;
  lastMeasurement.beatDetected = beat;
  lastMeasurement.beatRecovered = beat && !result.beat;
  lastMeasurement.noiseFloor = result.noiseFloor;
  lastMeasurement.bassOnset = result.bassOnset;
  lastMeasurement.onsetThreshold = result.onsetThreshold;
  lastMeasurement.bassShare = result.bassShare;
  lastMeasurement.clippedSamples = clippedSamples;
  if (traceEnabled) {
    sendAudioTrace(firstSampleUs, lastSampleUs, lateSamples);
  }
  DEBUG_PRINTF("[DBG] RMSraw=%.1f RMS=%.1f beat=%d recovered=%d hold=150 silent=%d\n",
               rawRms, smoothedRms, beat, beat && !result.beat, !result.audioActive);
  DEBUG_PRINTF("[DBG] Bass onset=%.1f thr=%.1f bass=%.2f noise=%.1f\n",
               result.bassOnset, result.onsetThreshold, result.bassShare, result.noiseFloor);
  logMeasurementReport();
}

// ===============================
// SETUP Y LOOP PRINCIPAL
// ===============================
void setup() {
  size_t txBufferSize = Serial.setTxBufferSize(2048);
  Serial.begin(115200);
  if (txBufferSize < 768) {
    Serial.println("[SER] Error: buffer de transmisión insuficiente para TRACE");
  }
  analogReadResolution(12);
  Serial.println("[SYS] Music LED listo. Escribe HELP en el monitor serial para comandos de depuración.");
  printSerialHelp();

  ledcSetup(redChannel, pwmFreq, pwmResolution);
  ledcAttachPin(redPin, redChannel);
  ledcSetup(greenChannel, pwmFreq, pwmResolution);
  ledcAttachPin(greenPin, greenChannel);
  ledcSetup(blueChannel, pwmFreq, pwmResolution);
  ledcAttachPin(bluePin, blueChannel);
  setColor(0, 0, 0);

  BLEDevice::init("MusicLED-ESP32");
  BLEServer *pServer = BLEDevice::createServer();
  pServer->setCallbacks(new MyServerCallbacks());
  BLEService *pService = pServer->createService(SERVICE_UUID);
  pCharacteristic = pService->createCharacteristic(
    CHARACTERISTIC_UUID,
    BLECharacteristic::PROPERTY_WRITE
  );
  pCharacteristic->addDescriptor(new BLE2902());
  pCharacteristic->setCallbacks(new MyCallbacks());
  pService->start();

  BLEAdvertising *pAdvertising = BLEDevice::getAdvertising();
  pAdvertising->addServiceUUID(SERVICE_UUID);
  pAdvertising->setScanResponse(false);
  pAdvertising->setMinPreferred(0x06);
  pAdvertising->setMinPreferred(0x12);
  pAdvertising->start();
  Serial.println("[BLE] Esperando conexión...");
}

void loop() {
  handleSerialConsole();
  updateBeatFlash();
  unsigned long currentMillis = millis();

  if (musicMode) {
    if (musicSubmode == 1 && (currentMillis - lastMusicStepTime) > musicStepMs) {
      lastMusicStepTime = currentMillis;
      musicHue = (musicHue + 1) % 360;
      int r, g, b;
      hsvHueToRgbInt(musicHue, r, g, b, rainbowBrightness);
      musicRed = r;
      musicGreen = g;
      musicBlue = b;
    }
  } else if (rainbowMode) {
    if (currentMillis - lastColorChange > rainbowIntervalMs) {
      rainbowHue = (rainbowHue + 1) % 360;
      applyRainbowColor(rainbowHue);
      lastColorChange = currentMillis;
    }
  } else if (manualMode) {
    applyColor(redVal, greenVal, blueVal);
  }

  if (musicMode || debugEnabled || traceEnabled) {
    detectBeatAndReact();
  }

  delay(2);
}
