import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:music_led_2_1/bluetooth_service.dart';
import 'package:music_led_2_1/home_screen.dart';

class FakeBluetoothService extends BluetoothService {
  final List<(int, bool, int, int)> sentSettings = [];
  bool fail = false;

  @override
  Future<void> sendMusicConfig({
    required int musicSubmode,
    required double musicStepMs,
    required int flashDurationPercent,
    required bool flashFadeEnabled,
    required int flashTransitionPercent,
    required int musicBrightnessPercent,
  }) async {
    if (fail) throw StateError('Error de prueba');
    sentSettings.add((
      flashDurationPercent,
      flashFadeEnabled,
      flashTransitionPercent,
      musicBrightnessPercent,
    ));
  }
}

void main() {
  test('el comando BLE incluye todos los controles y cabe en 20 bytes', () {
    expect(
      musicConfigCommand(
        musicSubmode: 1,
        musicStepMs: 5000,
        flashDurationPercent: 100,
        flashFadeEnabled: false,
        flashTransitionPercent: 0,
        musicBrightnessPercent: 0,
      ),
      'M2,1,3UW,2S,0,0,0',
    );
    expect(
      musicConfigCommand(
        musicSubmode: 1,
        musicStepMs: 5000,
        flashDurationPercent: 100,
        flashFadeEnabled: true,
        flashTransitionPercent: 100,
        musicBrightnessPercent: 100,
      ).length,
      lessThanOrEqualTo(20),
    );
    expect(
      musicConfigCommand(
        musicSubmode: 1,
        musicStepMs: 5000,
        flashDurationPercent: 100,
        flashFadeEnabled: true,
        flashTransitionPercent: 100,
        musicBrightnessPercent: 100,
      ),
      'M2,1,3UW,2S,1,2S,2S',
    );
    expect(
      () => musicConfigCommand(
        musicSubmode: 0,
        musicStepMs: 200,
        flashDurationPercent: 101,
        flashFadeEnabled: false,
        flashTransitionPercent: 100,
        musicBrightnessPercent: 100,
      ),
      throwsArgumentError,
    );
    expect(
      () => musicConfigCommand(
        musicSubmode: 0,
        musicStepMs: 200,
        flashDurationPercent: 0,
        flashFadeEnabled: true,
        flashTransitionPercent: 100,
        musicBrightnessPercent: -1,
      ),
      throwsArgumentError,
    );
  });

  testWidgets('el slider se aplica y se envía en cambio dinámico', (
    tester,
  ) async {
    final service = FakeBluetoothService();
    double duration = 0;
    bool fade = false;
    double transition = 100;
    double brightness = 100;
    await tester.binding.setSurfaceSize(const Size(400, 800));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(
      MaterialApp(
        home: Scaffold(
          body: SingleChildScrollView(
            child: StatefulBuilder(
              builder: (context, setState) => MusicControlSection(
                btService: service,
                isConnected: true,
                flashDuration: duration,
                onFlashDurationChanged: (value) =>
                    setState(() => duration = value),
                flashFadeEnabled: fade,
                onFlashFadeChanged: (value) => setState(() => fade = value),
                flashTransition: transition,
                onFlashTransitionChanged: (value) =>
                    setState(() => transition = value),
                brightness: brightness,
                onBrightnessChanged: (value) =>
                    setState(() => brightness = value),
              ),
            ),
          ),
        ),
      ),
    );

    final durationSlider = find.byKey(const ValueKey('flashDuration'));
    final transitionSlider = find.byKey(const ValueKey('flashTransition'));
    final brightnessSlider = find.byKey(const ValueKey('musicBrightness'));
    expect(tester.widget<Slider>(transitionSlider).onChanged, isNull);
    tester.widget<Slider>(durationSlider).onChanged!(100);
    await tester.pump();
    await tester.ensureVisible(find.text('Aplicar configuración'));
    await tester.tap(find.text('Aplicar configuración'));
    await tester.pump();
    expect(service.sentSettings, [(100, false, 100, 100)]);

    await tester.ensureVisible(find.text('Apagado gradual: Desactivado'));
    await tester.tap(find.text('Apagado gradual: Desactivado'));
    await tester.pump();
    expect(find.text('Apagado gradual: Activado'), findsOneWidget);
    tester.widget<Slider>(transitionSlider).onChanged!(0);
    tester.widget<Slider>(brightnessSlider).onChanged!(0);
    await tester.pump();
    await tester.ensureVisible(find.text('Aplicar configuración'));
    await tester.tap(find.text('Aplicar configuración'));
    await tester.pump();
    expect(service.sentSettings, [(100, false, 100, 100), (100, true, 0, 0)]);

    await tester.tap(find.text('Cambio dinámico'));
    await tester.pump();
    tester.widget<Slider>(durationSlider).onChanged!(40);
    tester.widget<Slider>(transitionSlider).onChanged!(100);
    tester.widget<Slider>(brightnessSlider).onChanged!(45);
    await tester.pump(const Duration(milliseconds: 151));
    expect(service.sentSettings.last, (40, true, 100, 45));

    await tester.ensureVisible(find.text('Apagado gradual: Activado'));
    await tester.tap(find.text('Apagado gradual: Activado'));
    await tester.pump(const Duration(milliseconds: 151));
    expect(service.sentSettings.last, (40, false, 100, 45));
    expect(tester.widget<Slider>(transitionSlider).onChanged, isNull);

    service.fail = true;
    tester.widget<Slider>(brightnessSlider).onChanged!(30);
    await tester.pump(const Duration(milliseconds: 151));
    await tester.pump();
    expect(find.textContaining('No se pudo enviar'), findsOneWidget);
  });
}
