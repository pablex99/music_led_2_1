import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:music_led_2_1/bluetooth_service.dart';
import 'package:music_led_2_1/home_screen.dart';

class FakeBluetoothService extends BluetoothService {
  final List<(int, bool)> sentSettings = [];
  bool fail = false;

  @override
  Future<void> sendMusicConfig({
    required int musicSubmode,
    required double musicStepMs,
    required int flashDurationPercent,
    required bool flashFadeEnabled,
  }) async {
    if (fail) throw StateError('Error de prueba');
    sentSettings.add((flashDurationPercent, flashFadeEnabled));
  }
}

void main() {
  test('el comando BLE incluye la duración y cabe en 20 bytes', () {
    expect(
      musicConfigCommand(
        musicSubmode: 1,
        musicStepMs: 5000,
        flashDurationPercent: 100,
        flashFadeEnabled: false,
      ),
      'MUSIC,400,1,5000,100',
    );
    expect(
      musicConfigCommand(
        musicSubmode: 1,
        musicStepMs: 5000,
        flashDurationPercent: 100,
        flashFadeEnabled: true,
      ).length,
      20,
    );
    expect(
      musicConfigCommand(
        musicSubmode: 1,
        musicStepMs: 5000,
        flashDurationPercent: 100,
        flashFadeEnabled: true,
      ),
      'MUSIC,401,1,5000,100',
    );
    expect(
      () => musicConfigCommand(
        musicSubmode: 0,
        musicStepMs: 200,
        flashDurationPercent: 101,
        flashFadeEnabled: false,
      ),
      throwsArgumentError,
    );
  });

  testWidgets('el slider se aplica y se envía en cambio dinámico', (tester) async {
    final service = FakeBluetoothService();
    double duration = 0;
    bool fade = false;
    await tester.binding.setSurfaceSize(const Size(800, 900));
    addTearDown(() => tester.binding.setSurfaceSize(null));
    await tester.pumpWidget(MaterialApp(
      home: Scaffold(
        body: StatefulBuilder(
          builder: (context, setState) => MusicControlSection(
            btService: service,
            isConnected: true,
            flashDuration: duration,
            onFlashDurationChanged: (value) => setState(() => duration = value),
            flashFadeEnabled: fade,
            onFlashFadeChanged: (value) => setState(() => fade = value),
          ),
        ),
      ),
    ));

    expect(find.text('0%'), findsOneWidget);
    tester.widget<Slider>(find.byType(Slider)).onChanged!(100);
    await tester.pump();
    expect(find.text('100%'), findsOneWidget);
    await tester.tap(find.text('Aplicar configuración'));
    await tester.pump();
    expect(service.sentSettings, [(100, false)]);

    await tester.tap(find.text('Apagado gradual: Desactivado'));
    await tester.pump();
    expect(find.text('Apagado gradual: Activado'), findsOneWidget);
    await tester.tap(find.text('Aplicar configuración'));
    await tester.pump();
    expect(service.sentSettings, [(100, false), (100, true)]);

    await tester.tap(find.text('Cambio dinámico'));
    await tester.pump();
    tester.widget<Slider>(find.byType(Slider)).onChanged!(40);
    await tester.pump(const Duration(milliseconds: 151));
    expect(service.sentSettings, [(100, false), (100, true), (40, true)]);

    await tester.tap(find.text('Apagado gradual: Activado'));
    await tester.pump(const Duration(milliseconds: 151));
    expect(service.sentSettings.last, (40, false));

    service.fail = true;
    tester.widget<Slider>(find.byType(Slider)).onChanged!(30);
    await tester.pump(const Duration(milliseconds: 151));
    await tester.pump();
    expect(find.textContaining('No se pudo enviar'), findsOneWidget);
  });
}
