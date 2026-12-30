import 'package:flutter_reactive_ble/flutter_reactive_ble.dart';
import 'package:flutter/material.dart';
import 'package:permission_handler/permission_handler.dart';
import 'dart:async';

String musicConfigCommand({
  required int musicSubmode,
  required double musicStepMs,
  required int flashDurationPercent,
  required bool flashFadeEnabled,
  required int flashTransitionPercent,
  required int musicBrightnessPercent,
}) {
  if (musicSubmode < 0 || musicSubmode > 1 ||
      !musicStepMs.isFinite || musicStepMs < 5 || musicStepMs > 5000 ||
      flashDurationPercent < 0 || flashDurationPercent > 100 ||
      flashTransitionPercent < 0 || flashTransitionPercent > 100 ||
      musicBrightnessPercent < 0 || musicBrightnessPercent > 100) {
    throw ArgumentError('Configuración de música fuera de rango');
  }
  String base36(int value) => value.toRadixString(36).toUpperCase();
  return [
    'M2',
    base36(musicSubmode),
    base36(musicStepMs.round()),
    base36(flashDurationPercent),
    flashFadeEnabled ? '1' : '0',
    base36(flashTransitionPercent),
    base36(musicBrightnessPercent),
  ].join(',');
}

class BluetoothService {
    Future<void> ensurePermissions() async {
      final results = await [
        Permission.bluetoothScan,
        Permission.bluetoothConnect,
        // Sin ubicación, Android no entrega resultados de este escaneo.
        Permission.locationWhenInUse,
      ].request();
      if (results.values.any((status) => !status.isGranted)) {
        throw StateError('Permite Ubicación y Dispositivos cercanos en los ajustes de la app');
      }
    }

  Future<void> ensureBluetoothReady() async {
    final status = await ble.statusStream
        .firstWhere((status) => status != BleStatus.unknown)
        .timeout(const Duration(seconds: 5),
            onTimeout: () => throw StateError('Bluetooth no responde'));
    switch (status) {
      case BleStatus.ready:
        return;
      case BleStatus.poweredOff:
        throw StateError('Enciende el Bluetooth');
      case BleStatus.locationServicesDisabled:
        throw StateError('Enciende la ubicación (GPS)');
      case BleStatus.unauthorized:
        throw StateError('Faltan permisos de Bluetooth o ubicación');
      default:
        throw StateError('Bluetooth no disponible');
    }
  }
  late final FlutterReactiveBle ble = FlutterReactiveBle();
  DiscoveredDevice? connectedDevice;
  QualifiedCharacteristic? ledCharacteristic;

  static const String serviceUuid = "0000ffe0-0000-1000-8000-00805f9b34fb";
  static const String charUuid = "0000ffe1-0000-1000-8000-00805f9b34fb";

  Future<List<DiscoveredDevice>> scanForDevices() async {
    await ensurePermissions();
    await ensureBluetoothReady();
    final foundDevices = <DiscoveredDevice>[];
    Object? scanError;
    final subscription = ble.scanForDevices(
      scanMode: ScanMode.lowLatency,
      withServices: [Uuid.parse(serviceUuid)],
    ).listen((device) {
      // Filtrar por nombre o por serviceUuid
      if (((device.name?.toLowerCase() == "musicled-esp32".toLowerCase()) ||
           device.serviceUuids.contains(serviceUuid)) &&
          !foundDevices.any((d) => d.id == device.id)) {
        foundDevices.add(device);
      }
    }, onError: (Object error) {
      scanError = error;
    });
    await Future.delayed(const Duration(seconds: 8));
    // Cancelar puede no completar nunca si el escaneo quedó colgado.
    await subscription.cancel().timeout(const Duration(seconds: 2), onTimeout: () {});
    if (foundDevices.isEmpty && scanError != null) {
      throw StateError('Falló la búsqueda: $scanError');
    }
    return foundDevices;
  }

  StreamSubscription<ConnectionStateUpdate>? _connectionSub;

  Future<bool> connectToDevice(DiscoveredDevice device) async {
    // Mantener la conexión activa durante el uso de la app
    _connectionSub?.cancel();
    final completer = Completer<bool>();
    _connectionSub = ble.connectToDevice(id: device.id).listen((update) async {
      if (update.connectionState == DeviceConnectionState.connected) {
        connectedDevice = device;
        final services = await ble.discoverServices(device.id);
        for (var s in services) {
          if (s.serviceId.toString() == serviceUuid) {
            for (var c in s.characteristics) {
              if (c.characteristicId.toString() == charUuid) {
                ledCharacteristic = QualifiedCharacteristic(
                  serviceId: s.serviceId,
                  characteristicId: c.characteristicId,
                  deviceId: device.id,
                );
                completer.complete(true);
                return;
              }
            }
          }
        }
        if (!completer.isCompleted) completer.complete(false);
      } else if (update.connectionState == DeviceConnectionState.disconnected) {
        ledCharacteristic = null;
        connectedDevice = null;
        if (!completer.isCompleted) completer.complete(false);
      }
    }, onError: (Object error) {
      if (!completer.isCompleted) completer.completeError(error);
    });
    // Esperar resultado de conexión o timeout
    return completer.future.timeout(const Duration(seconds: 10), onTimeout: () => false);
  }

  Future<void> sendColor(Color color) async {
    if (ledCharacteristic != null) {
      // Cambia a modo manual y aplica color
      final cmd = 'MANUAL,${color.red},${color.green},${color.blue}\n';
      await ble.writeCharacteristicWithResponse(
        ledCharacteristic!,
        value: cmd.codeUnits,
      );
    }
  }

  Future<void> sendMusicConfig({
    required int musicSubmode,
    required double musicStepMs,
    required int flashDurationPercent,
    required bool flashFadeEnabled,
    required int flashTransitionPercent,
    required int musicBrightnessPercent,
  }) async {
    final characteristic = ledCharacteristic;
    if (characteristic == null) {
      throw StateError('Bluetooth desconectado');
    }
    final cmd = musicConfigCommand(
      musicSubmode: musicSubmode,
      musicStepMs: musicStepMs,
      flashDurationPercent: flashDurationPercent,
      flashFadeEnabled: flashFadeEnabled,
      flashTransitionPercent: flashTransitionPercent,
      musicBrightnessPercent: musicBrightnessPercent,
    );
    await ble.writeCharacteristicWithResponse(
      characteristic,
      value: cmd.codeUnits,
    );
  }

  Future<void> sendRainbowConfig({required double rainbowSpeed, required double rainbowBrightness}) async {
    if (ledCharacteristic != null) {
      // Cambia a modo arcoíris y aplica configuración
      final cmd = 'RAINBOW,${rainbowSpeed.round()},${rainbowBrightness.round()}\n';
      await ble.writeCharacteristicWithResponse(
        ledCharacteristic!,
        value: cmd.codeUnits,
      );
    }
  }

  void disconnect() {
    _connectionSub?.cancel();
    connectedDevice = null;
    ledCharacteristic = null;
  }
}
