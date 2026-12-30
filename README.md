# Music LED 2.1

Music LED 2.1 controla una tira RGB de 24 V mediante una aplicación Flutter y un
ESP32. La aplicación envía las configuraciones por Bluetooth Low Energy (BLE);
el ESP32 controla cada canal de la tira mediante PWM y tres MOSFET. Un
micrófono MAX9814 capta el sonido ambiente para que el modo música pueda
reaccionar a los ataques de graves.

El proyecto ofrece tres modos:

- **Manual:** permite seleccionar un color desde la aplicación.
- **Música:** genera destellos al detectar ataques de graves; puede usar un
  color o cambiar entre colores.
- **Arcoíris:** recorre los colores con velocidad y brillo configurables.

Está pensado para música electrónica con bombos regulares. El micrófono
escucha el sonido ambiente: la aplicación no reproduce ni envía audio al ESP32.
La versión usada para este proyecto es el entorno **`esp32dev_predictivo`**,
que intenta seguir el ritmo y completar golpes no detectados. La predicción es
experimental y no garantiza que todos los destellos coincidan con los bombos.

## Cómo funciona el sistema

```text
                         Bluetooth Low Energy
Aplicación Flutter  ------------------------------>  ESP32
                                                     │
Música -> micrófono MAX9814 -> entrada ADC GPIO 35 -> │ análisis de graves
                                                     │ detección y predicción
                                                     │
                         GPIO 26 / 27 / 33 (PWM) <---┘
                                  │
                             MOSFET R/G/B
                                  │
                         tira RGB analógica de 24 V
```

La app selecciona modos y envía parámetros por BLE. El ESP32 lee el micrófono,
procesa el audio y decide cuándo encender la tira. Las tres salidas PWM regulan
los MOSFET, que conmutan los canales de una tira RGB **analógica de positivo
común**; no se controlan LED individuales. El adaptador de 24 V alimenta la
tira y un convertidor proporciona los 3,3 V para el ESP32 y el micrófono.

## Elementos

| Elemento | Función |
| --- | --- |
| Placa de desarrollo con ESP32-WROOM-32D y USB | Ejecuta el firmware y recibe comandos BLE. |
| Módulo de micrófono MAX9814 | Entrega al ESP32 una señal analógica del sonido. |
| Tira LED RGB de 24 V CC, de cuatro conexiones | Iluminación: positivo común y canales R, G y B. |
| Adaptador de 24 V CC | Alimenta la tira y la entrada del convertidor. |
| Convertidor de 24 V a 3,3 V CC | Alimenta el ESP32 y el MAX9814. Su modelo no está identificado. |
| Tres MOSFET IRLZ44N | Conmutan independientemente los canales R, G y B. |
| Tres resistencias de 220 Ω | Una entre cada GPIO de control y su Gate. |
| Tres resistencias de 10 kΩ | Una entre cada Gate y GND como resistencia pulldown. |
| Dispositivo con la aplicación Flutter y BLE | Permite seleccionar los modos y enviar la configuración. |

El modelo exacto de la placa de desarrollo, las especificaciones del adaptador
y del convertidor, y la longitud o consumo de la tira no están registrados.

## Conexiones

### Alimentación y tierra común

Todas estas conexiones se realizan con el adaptador desenchufado y el USB
desconectado. Los terminales de **GND deben estar conectados entre sí** para que
las señales del micrófono y de los MOSFET tengan una referencia común.

| Origen | Destino |
| --- | --- |
| +24 V del adaptador | Positivo común de la tira RGB y entrada de 24 V del convertidor. |
| GND del adaptador | GND de entrada del convertidor y GND común del circuito. |
| Salida +3,3 V del convertidor | Pin **3V3** del ESP32 y pin **VCC** del MAX9814. |
| Salida GND del convertidor | Pin **GND** del ESP32, pin **GND** del MAX9814 y GND común. |
| GND común | Source de cada MOSFET y extremo inferior de cada resistencia pulldown de 10 kΩ. |

El convertidor debe estar ajustado y verificado a 3,3 V antes de conectarlo al
ESP32 y al micrófono. **No conectar los 24 V a los pines 3V3 ni GPIO del
ESP32**, ni conectar la tira directamente a un GPIO.

### Micrófono MAX9814

| Pin del módulo | Conexión |
| --- | --- |
| VCC | Salida de 3,3 V del convertidor. |
| GND | Tierra común. |
| OUT | **GPIO 35** del ESP32, entrada analógica. |
| GAIN | Sin conexión en el montaje actual. |
| AR | Sin conexión en el montaje actual. |

El MAX9814 está situado junto al parlante. Su salida debe permanecer dentro del
rango admisible de la entrada analógica del ESP32. El módulo incluye control
automático de ganancia; la distancia al parlante, el ruido y una posible
saturación influyen en la detección.

### Tira RGB y MOSFET

La tira tiene un **positivo común de 24 V** y tres terminales de color. Cada
MOSFET conmuta el lado de tierra de un canal:

| Canal de la tira | GPIO del ESP32 | Gate del IRLZ44N | Drain del IRLZ44N | Source del IRLZ44N |
| --- | --- | --- | --- | --- |
| R, rojo | GPIO 26 | GPIO 26 a través de 220 Ω; pulldown de 10 kΩ a GND. | Terminal R de la tira. | GND común. |
| G, verde | GPIO 27 | GPIO 27 a través de 220 Ω; pulldown de 10 kΩ a GND. | Terminal G de la tira. | GND común. |
| B, azul | GPIO 33 | GPIO 33 a través de 220 Ω; pulldown de 10 kΩ a GND. | Terminal B de la tira. | GND común. |

Esquema de conexiones, repetido para cada color:

```text
+24 V ── positivo común de la tira RGB
                 terminal R/G/B ── Drain [IRLZ44N] Source ── GND común
                                             Gate
                                              │
GPIO correspondiente ── 220 Ω ────────────────┤
                                              │
                                            10 kΩ
                                              │
                                          GND común

+24 V ──────────── entrada +24 V del convertidor
GND común ──────── entrada GND del convertidor
salida +3,3 V ──── ESP32 3V3 y MAX9814 VCC
salida GND ─────── ESP32 GND, MAX9814 GND y GND común
MAX9814 OUT ────── ESP32 GPIO 35
```

Los nombres Gate, Drain y Source son funciones eléctricas: comprueba la
disposición física de las patas en la ficha del componente y su orientación
antes de cablear. Verifica también que los MOSFET, resistencias, cables,
convertidor y fuente sean adecuados para la corriente y disipación reales de
la tira, especialmente con el Gate controlado a 3,3 V.

## Uso desde el teléfono

1. Alimenta el montaje y habilita Bluetooth y la ubicación (GPS) en el
   teléfono. Abre **Ritmo RGB** y concede los permisos de **Dispositivos
   cercanos** y **Ubicación**; Android los necesita para buscar el ESP32.
2. La app busca el ESP32 anunciado como `MusicLED-ESP32`. Si no conecta, la
   pantalla indica el motivo cuando lo conoce; usa **Reintentar** y comprueba la
   alimentación y la cercanía del dispositivo.
3. Selecciona la pantalla **Manual**, **Música** o **Arcoíris**. La selección
   de pantalla por sí sola no cambia la salida: envía la configuración con el
   botón de aplicación correspondiente o activa **Cambio dinámico**.
4. Con cambio dinámico desactivado, los ajustes se envían al pulsar **Aplicar
   color** o **Aplicar configuración**. Al activarlo, la app envía los cambios
   automáticamente tras un breve intervalo.

### Manual

La rueda permite seleccionar un color RGB y enviarlo para mantenerlo encendido.
En la implementación actual, el comando manual enviado por la app no establece
el color de música monocolor: al arrancar, este es azul. El ajuste manual y el
modo música son controles distintos.

### Música

Selecciona **Monocolor** o **Multicolor**. En multicolor, **Velocidad** ajusta
el tiempo entre pasos de color: un valor menor produce cambios más rápidos.
**Duración del destello** ajusta el tiempo encendido y **Apagado gradual**
activa o desactiva la transición de brillo. **Transición de apagado** regula
cuánto dura esa bajada y **Brillo de música** ajusta la intensidad final de
ambos submodos. El brillo de cada destello también depende del nivel de audio
medido.

### Arcoíris

La tira recorre los colores continuamente. **Velocidad** ajusta el tiempo entre
pasos y **Brillo** el nivel de salida. El control de brillo muestra 0–100 %, pero
el firmware limita su mínimo efectivo al 5 %.

## Modo música

La sensibilidad se ajusta automáticamente. El detector compara el aumento de
energía en graves con su historial reciente, el nivel de fondo y la energía de
otras frecuencias. Prioriza evitar destellos falsos, por lo que puede omitir
bombos suaves o confundirse con otros sonidos graves. Los primeros 500 ms tras
entrar en el modo sirven para iniciar la adaptación y no producen destellos.
Para una referencia de ruido más fiable, inicia el modo con el parlante en
silencio y comienza la reproducción después de ese intervalo.
El rango útil depende del ruido, la posición del micrófono y la saturación del
ADC; no puede recuperar información de una señal saturada o bajo el ruido.

**Estado experimental:** al activar el modo con la música ya sonando, el
detector puede tomarla como ruido de fondo y rechazar bombos. La versión
predictiva incorpora una recuperación experimental descrita abajo; la versión
normal mantiene el detector anterior. Ambas requieren comprobación con el
montaje y nivel de audio reales.

El control **Duración del destello** de la app va de 0 a 100 %. Al 0 % se
mantienen los 80 ms anteriores. El máximo se adapta al período estimado por el
predictor; antes de disponer de una predicción se usa la mediana de hasta cinco
intervalos entre destellos, o 80 ms si todavía no hay un intervalo válido.
Los valores intermedios se interpolan. Al 100 % la luz permanece encendida
hasta el siguiente destello o hasta cambiar de modo, incluso si este se retrasa.

El botón **Apagado gradual** activa o desactiva la bajada lineal. Con el botón
activado, **Transición de apagado** define qué porcentaje de la duración del
destello se dedica a esa bajada: 0 % equivale a un corte inmediato y 100 % a
atenuar durante todo el destello. Los valores intermedios mantienen primero el
brillo y atenúan al final. La transición nunca alarga la duración seleccionada;
por tanto, si el destello es corto, también lo es su transición máxima. Si el
botón está desactivado, el slider no modifica la salida.

Con **Duración del destello** al 100 %, el apagado gradual llega aproximadamente
al 10 % del brillo inicial y lo mantiene hasta el siguiente destello; la
visibilidad de ese mínimo depende de la tira. Sin transición, el brillo
permanece constante. **Brillo de música** multiplica la salida de 0 a 100 %:
0 % apaga los LED y 100 % conserva el brillo anterior. No modifica la detección
de audio ni el seguimiento de tempo.
Al abrir la app, la transición y el brillo comienzan en 100 %; el apagado
gradual comienza desactivado.

Los cambios se aplican con **Aplicar configuración** o automáticamente con
**Cambio dinámico**. Las selecciones de duración, transición y brillo se
conservan al cambiar de pantalla mientras la app siga abierta.

El siguiente bombo no se conoce de antemano: cambios de tempo, golpes perdidos,
falsos o irregulares y el tiempo de procesamiento pueden hacer que la duración
estimada no coincida exactamente con el próximo golpe. Al 100 % no se apaga
por temporizador; sin nuevos destellos puede permanecer encendido indefinidamente.
La predicción también puede continuar durante silencios, como se indica abajo.

La app actual envía la configuración musical con `M2`; el firmware conserva
además el comando `MUSIC` para aplicaciones anteriores. Se necesitan la app y
el firmware actualizados para usar los nuevos controles de transición y brillo.

### Firmware experimental con predicción de ritmo

Hay dos entornos de PlatformIO que usan la misma aplicación y los mismos
comandos BLE:

- `esp32dev`: comportamiento habitual, destellos solo al detectar un golpe.
- `esp32dev_predictivo`: versión experimental que estima tempo y fase a partir
  de las detecciones y añade pulsos entre ellas. La búsqueda se reparte entre
  varias ventanas para reducir la carga por ventana; no es idéntica a la
  simulación de Python y todavía requiere comprobación en el hardware.

Si el nivel inicial de música queda confundido con ruido, la versión predictiva
busca una secuencia suficientemente coherente de ataques de graves que cumplen
los umbrales de ataque y proporción de graves. Una vez identificada, permite
esas detecciones aunque el nivel no supere el umbral normal de actividad. Esta
recuperación puede tardar varios segundos, no garantiza el reconocimiento con
cualquier canción o señal saturada y puede activarse ante sonidos repetitivos
que no son bombos. El sistema continúa sin control manual de sensibilidad.
El informe serie `STATS` indica `recovered=1` cuando la última detección pasó
por esta vía; `silent` sigue indicando el umbral normal de actividad.

Antes del primer enganche se usan las detecciones; con una rejilla válida se
filtran las que se alejan más de 75 ms y se programan pulsos. Se evita repetir
un destello dentro de 150 ms. El historial conserva hasta 12 s y el cálculo
busca tempos de aproximadamente 70 a 180 BPM. Puede tardar varios segundos en
engancharse y confundirse con ritmos distintos o detecciones falsas. La última
rejilla continúa si faltan detecciones, incluso durante silencio o si cambia
la canción; esta conducta es provisional. Salir y volver al modo música
reinicia el seguimiento. El brillo de los pulsos usa el último nivel de audio
medido y puede cambiar durante un descanso.

La selección del entorno se realiza al compilar y cargar, no desde la app. El
comando serie `HELP` indica cuál de las dos versiones está activa. Cambiar entre
entornos no requiere reinstalar la app; para los controles de duración y
apagado gradual sí se necesitan versiones compatibles de app y firmware.

La marca `beat` de `TRACE1` representa las detecciones que recibe el seguidor,
incluidas las recuperadas, no los pulsos predichos ni los destellos reales.
Las comparaciones offline de umbrales que suponen el detector anterior no
reproducen las detecciones recuperadas. Las pérdidas de tramas USB no
implican que el ESP32 haya perdido sus propias mediciones: el reinicio del
simulador al encontrar huecos de captura es una limitación del análisis, no
una acción del firmware. El cálculo y el temporizador pueden retrasarse por
FFT, BLE y otras tareas; no se ha medido su latencia ni la carga real en placa.
Verifica visualmente el ritmo y la saturación del micrófono antes de usarlo en
un evento.

## Comunicación Bluetooth

El ESP32 publica el servicio `0000ffe0-0000-1000-8000-00805f9b34fb` y la
característica de escritura `0000ffe1-0000-1000-8000-00805f9b34fb`. La app usa
escrituras BLE con respuesta; no transmite audio. El firmware no configura
autenticación BLE adicional, por lo que conviene usarlo en un entorno controlado.

| Comando | Función |
| --- | --- |
| `MANUAL,R,G,B` | Cambia a manual y aplica canales entre 0 y 255. |
| `M2,submodo,paso,duracion,fade,transicion,brillo` | Configura música con los valores numéricos en base 36. |
| `MUSIC,opcion,submodo,paso_ms,duracion` | Formato anterior para configurar música. |
| `RAINBOW,paso_ms,brillo` | Activa arcoíris con intervalo en milisegundos y brillo porcentual. |
| `COLOR,R,G,B` | Alternativa de texto para cambiar a manual. |
| `DEBUG,0` / `DEBUG,1` | Desactiva o activa los registros de diagnóstico. |

En `M2`, `submodo` y `fade` son 0 o 1; `paso` representa 5–5000 ms, y
`duracion`, `transicion` y `brillo` representan 0–100 %. Todos se codifican en
base 36 para mantener el mensaje dentro de 20 bytes BLE; por ejemplo,
`M2,1,3UW,2S,1,2S,2S` representa paso 5000 y los tres porcentajes en 100.
En el formato anterior `MUSIC`, `opcion` es 400 sin apagado gradual o 401 con
él; al usarlo, transición y brillo quedan al 100 %. Si falta la duración, se
usa 0 %. Una app antigua funciona con el firmware nuevo, pero una app nueva
requiere el firmware nuevo: una respuesta de escritura BLE no confirma que
un firmware anterior haya entendido `M2`. La app y el ESP32 no sincronizan
ajustes guardados entre reinicios; vuelve a enviar la configuración deseada.

## Compilación y carga

### Firmware ESP32

Se necesita PlatformIO con la placa `esp32dev`. El archivo `platformio.ini` fija
Espressif 32 6.12.0, utiliza Arduino para ESP32 y la biblioteca BLE incluida en
ese framework; `arduinoFFT` se instala como dependencia de PlatformIO.

Desde la carpeta del proyecto, compila el entorno predictivo sin cargarlo:

```powershell
pio run -e esp32dev_predictivo
```

Para cargarlo por USB, sustituye `COM5` por el puerto real:

```powershell
pio run -e esp32dev_predictivo -t upload --upload-port COM5
```

Si `pio` no está en el `PATH` en Windows, puedes usar en su lugar
`& "$env:USERPROFILE\.platformio\penv\Scripts\platformio.exe"` seguido de los
mismos argumentos. Antes de conectar USB, sigue las precauciones de alimentación
al final de este documento. No se debe cargar el entorno `esp32dev` por error
cuando se quiera conservar el seguimiento predictivo.

### Aplicación Android

El entorno utilizado para preparar la app es Flutter 3.38.7 con Dart 3.10.7,
Java 21 y el SDK de Android. Con Flutter disponible en el `PATH`:

```powershell
flutter pub get
flutter test test\music_control_test.dart
flutter build apk --release
```

La APK se genera en `build/app/outputs/flutter-apk/app-release.apk` y se puede
transferir al teléfono para instalarla. El proyecto configura actualmente la
firma de **depuración** también para `release`: es apropiada para pruebas
locales, no para distribución definitiva. Android solo puede actualizar una app
existente si la firma es compatible. Los directorios de otras plataformas son
parte del proyecto Flutter, pero aquí la preparación y la prueba se refieren a
Android.

## Organización del repositorio

| Ruta | Contenido |
| --- | --- |
| [`src/main.ino`](src/main.ino) | Pines, BLE, modos, muestreo de audio y salidas PWM. |
| [`src/beat_detector.h`](src/beat_detector.h) | Detección adaptativa de ataques de graves. |
| [`src/tempo_tracker.h`](src/tempo_tracker.h) y [`src/beat_recovery.h`](src/beat_recovery.h) | Seguimiento predictivo del tempo y recuperación experimental de golpes. |
| [`src/flash_duration.h`](src/flash_duration.h) | Duración y curva de atenuación de los destellos. |
| [`src/music_config.h`](src/music_config.h) | Decodificación y validación de los ajustes musicales recibidos por BLE. |
| [`lib/`](lib/) | Interfaz Flutter, selector de color y comunicación BLE. |
| [`android/`](android/) | Configuración de compilación de la aplicación Android. |
| [`test/`](test/) | Pruebas de los controles y de los algoritmos. |
| [`capturas/`](capturas/) | Capturas de audio y referencias usadas para análisis. |
| `visualize_audio.py`, `simulate_tempo.py` y otros scripts Python | Visualización, simulación y comparación de detecciones. |

## Diagnóstico

El monitor serie funciona a 115200 baudios. `MODE MUSIC` activa el modo música,
`MODE MANUAL` vuelve al modo manual, `STATS` imprime la última medición y
`DEBUG 0` o `DEBUG 1` desactiva o activa los registros. La línea `[MEAS]`
incluye el nivel de fondo estimado (`noise`), ataque y umbral de graves
(`onset`, `threshold`), proporción de graves (`bass`) y número de muestras
próximas a los extremos del ADC (`clipped`) por ventana. Las muestras cercanas
a los extremos indican posible saturación, que debe verificarse en el equipo.

### La app envía la configuración pero la luz no cambia

«Configuración enviada» solo indica que la escritura BLE fue aceptada. Con el
monitor serie abierto, pulsa **Aplicar configuración**:

- `[BLE] MUSIC sub=...` confirma que el firmware aplicó los ajustes.
- `[BLE] Comando no reconocido` indica un firmware que no entiende `M2`. Haz una
  compilación limpia y vuelve a cargarlo:

  ```powershell
  pio run -e esp32dev_predictivo -t clean
  pio run -e esp32dev_predictivo -t upload --upload-port COM5
  ```

- Si no aparece ninguna línea `[BLE]`, comprueba que la app esté conectada a
  esta placa.

### Visualización de audio en el PC

El visualizador requiere el firmware actualizado con el comando `TRACE` y
Python 3.10 o posterior con `pyserial`, `matplotlib` y `numpy`. Si no están instalados
en el Python que se utilizará, instala los tres paquetes con
`python -m pip install pyserial matplotlib numpy`.

1. Conecta el ESP32 por USB siguiendo las precauciones de alimentación de la
   sección siguiente. Cierra cualquier monitor serie que esté usando el puerto.
2. Desde la carpeta del proyecto, ejecuta:

   ```powershell
   python .\visualize_audio.py --port COM3
   ```

   Sustituye `COM3` por el puerto del ESP32. Si hay un único puerto disponible,
   puedes omitir `--port COM3`.
3. Selecciona el modo música con la aplicación. El visualizador no cambia el
   modo automáticamente: indica el modo actual en la parte superior. Al abrir
   el puerto USB, algunas placas pueden reiniciarse.
4. El gráfico superior muestra las muestras ADC originales; el segundo, el RMS,
   el ruido estimado y el umbral de actividad; el tercero, el ataque de graves
   y su umbral. El cuarto presenta únicamente la energía de los graves, en rojo.
   Las marcas verdes señalan ventanas con detección y las cruces
   rojas indican posibles recortes del ADC. Pulsa **P** para congelar o
   reanudar el gráfico; la captura continúa durante la pausa y puedes usar el
   zoom de Matplotlib. Cierra la ventana para terminar la captura.
5. Se libera el puerto y aparece una ventana con las cuatro gráficas completas,
   marcas verdes y tiempos de detección. La lista lateral desplazable muestra
   todas las detecciones y las diferencias entre detecciones consecutivas. Usa
   el zoom para distinguir las etiquetas cuando estén muy juntas. Cierra esta
   ventana para introducir el nombre de la canción y el BPM real, si lo
   conoces, y después guardar los datos y salir. Puedes volver al resumen sin
   cerrar el programa; si no conoces el nombre o BPM, deja el campo vacío.

El PC calcula los graves a partir de las muestras de cada ventana: resta el
promedio, aplica una ventana Hamming y calcula la FFT. La línea representa
el nivel RMS estimado de los bins de 62,5 a 234,4 Hz en unidades ADC, no
decibelios ni una medición calibrada. La resolución es de 15,625 Hz por bin y
la ventana puede repartir energía entre frecuencias adyacentes. El cálculo
visual en el PC no cambia el detector del ESP32.
El eje horizontal muestra segundos respecto al presente; el desplazamiento
se anima entre ventanas sin inventar mediciones nuevas. En el resumen, los
segundos se cuentan desde la primera muestra recibida.

El BPM estimado busca, entre 70 y 180 BPM, el tempo con el que mejor encajan todas
las detecciones en una rejilla periódica (coherencia de fase). Indica una
confianza (alta ≥ 0,6; media ≥ 0,35). Con la captura de prueba de 124 BPM reales
entrega 124,0 BPM, frente a 133,3 BPM de la mediana de intervalos, que también
se muestra como referencia porque las detecciones se marcan en pasos de unos
75 ms. Se necesitan al menos 8 detecciones y 4 s. Puede confundirse con el doble
o la mitad del tempo, y detecciones falsas, pausas o cambios de tempo lo
degradan. Se usan todas las detecciones, también las que cruzan datos perdidos, pues
sus tiempos son reales. Se muestran todos los intervalos, pero se advierte cuáles
atraviesan saltos de secuencia y se excluyen de la mediana. Se incluyen detecciones del
diagnóstico en cualquier modo; fuera del modo música no implican un destello.

La captura completa permanece en memoria hasta cerrar el resumen. El uso de
memoria y el tiempo para mostrarlo crecen con la duración; para sesiones muy
largas conviene hacer varias capturas.

La señal se toma en ventanas de 256 muestras a 4 kHz nominales. El eje temporal
de cada ventana se interpola entre las marcas de tiempo de su primera y última
muestra; no es una medición individual de tiempo de cada muestra. El cálculo
entre ventanas deja huecos reales, representados como discontinuidades; no es
una grabación continua ni captura de audio. La marca verde se dibuja al final de
la ventana analizada, no en el instante exacto del golpe. Los contadores muestran
muestras tardías, ventanas omitidas por el ESP32 y secuencias perdidas en la
recepción; el resumen también advierte de pérdidas y errores conocidos, incluso
si ocurren al final. Los umbrales y
recortes son indicadores, no una prueba infalible de que un sonido sea bombo.

Al cerrar la ventana en vivo se guarda la captura cruda (muestras ADC y
mediciones del ESP32) como archivo provisional en la carpeta `capturas`, para
repetir el análisis en el PC sin el hardware. Al cerrar el resumen se preguntan
el nombre de la canción y su BPM real. Al guardar, el nombre definitivo tiene el
formato `AAAAMMDD_HHMMSS_microsegundos_<canción>_<BPM>_BPM.npz`; los caracteres
no aptos para el nombre de archivo se sustituyen por guiones bajos. Si ya existe
un archivo con ese nombre, se añade un número para no sobrescribirlo.
Ambos campos se pueden dejar vacíos; se usan `sin_nombre` o `sin_bpm` en el
nombre del archivo. Usa «silencio»
como nombre para una toma de silencio. El BPM real se guarda como referencia y
no influye en el cálculo del BPM estimado. Si el guardado falla se muestra un
error y puedes volver a intentarlo sin cerrar el resumen.

Opciones: `--label` (etiqueta de la toma, distinta del nombre de la canción),
`--bpm` (valor inicial del BPM real, editable en el diálogo), `--save-dir` y
`--no-save` (no guarda ni muestra el diálogo). Ejemplo:

```powershell
python .\visualize_audio.py --port COM3 --label cancion_vol_medio --bpm 124
```

Cada toma guarda todas las ventanas en memoria hasta cerrar; en sesiones muy
largas conviene hacer varias tomas. Si la captura tiene saltos de secuencia,
revisa el aviso del resumen antes de usarla para ajustar el detector.

#### Simulación experimental de tempo y fase

Para analizar capturas existentes sin conectar el ESP32, desde la carpeta del
proyecto ejecuta, por ejemplo:

```powershell
python .\simulate_tempo.py ".\capturas\NOMBRE_DE_LA_CAPTURA.npz" --csv ".\detalle.csv"
```

Reemplaza `NOMBRE_DE_LA_CAPTURA.npz` por el nombre real. Se pueden pasar varias
capturas para obtener un resumen en consola; `--csv` es opcional, solo admite
una captura y no sobrescribe archivos existentes. El detalle contiene una fila
por ventana, con detección original, enganche **previo** a esa ventana, BPM,
coherencia, error de fase y decisión candidata.

La simulación usa únicamente las detecciones ya guardadas: no recalcula el
detector de audio ni adapta su sensibilidad al volumen. Procesa los eventos en
orden y recalcula el tempo y la fase con hasta 12 s de detecciones anteriores,
aproximadamente una vez por segundo. El BPM real guardado se usa solo para
comparar resultados, nunca para tomar decisiones. Se engancha con al menos
8 detecciones en 4 s y coherencia de 0,60; mantiene el enganche desde 0,40.
Si hay un salto de secuencia o pasan 1,8 s sin detecciones, reinicia el
enganche. Ante un salto se borra el historial; en una pausa sin detecciones
el historial se conserva hasta que sus eventos superen los 12 s. No se
reengancha hasta recibir una detección nueva. Mientras está enganchado clasifica como candidatas las detecciones
a ±75 ms de la rejilla; sin enganche conserva las detecciones originales. No
añade destellos predichos ni controla los LED.

Para detectar una rejilla desactualizada, si al menos cuatro de las últimas
cinco detecciones durante el enganche quedan fuera de ±75 ms en un plazo de
3 s, el prototipo libera el enganche y conserva esas detecciones recientes
para estimar el nuevo ritmo. La detección que provoca la liberación se conserva.
Esto también puede ocurrir con síncopas o falsas detecciones: no prueba un
cambio de tempo.

Para comparar con la versión anterior sin esta regla, agrega `--tracker estable`.
La opción `--tracker anterior` compara además con la primera versión, que
borraba todo el historial tras 1,8 s sin detecciones. Los tres métodos son causales.
Los cambios de volumen durante las tomas no tienen marcas temporales, por lo
que no permiten medir por separado la adaptación al volumen. Ante un cambio
brusco de tempo, el historial puede mantener una rejilla incorrecta y rechazar
detecciones válidas; no debe usarse para controlar LED sin más validación.

Los parámetros son experimentales. El porcentaje de ventanas enganchadas es
sobre las ventanas recibidas, no sobre todo el tiempo: en los huecos no hay
datos. El archivo actual no conserva el modo, avisos de captura ni pérdidas
después de la última trama recibida. Una detección fuera de la rejilla no es
necesariamente falsa, y una posición sin detección no demuestra un bombo
perdido. Sin una referencia de golpes reales, BPM conocido y coincidencia de
fase no permiten medir aciertos, latencia real ni garantizar que la luz se
apague en un descanso. La simulación no cambia el firmware.

#### Simulación de destellos con predicción

Para comparar el detector original con una rejilla experimental y marcas
manuales de la misma captura:

```powershell
python .\simulate_predicted_flashes.py ".\capturas\CAPTURA.npz" ".\capturas\referencia.json"
```

Reemplaza los nombres por los archivos correspondientes. La comparación
comprueba el hash de la captura, procesa desde el principio y usa únicamente
el tempo y la fase conocidos en cada instante. El BPM declarado y las marcas
manuales no se usan para generar los destellos. El emparejamiento es uno a uno
con tolerancia de 100 ms; `--tolerancia 0.075` permite evaluar 75 ms. Las marcas
demasiado próximas a los bordes se excluyen y los destellos sin pareja no son
necesariamente errores, ya que las marcas son aproximadas.
El informe cuenta los eventos sin pareja solo en el interior con margen de
tolerancia; los eventos cercanos al borde pueden emparejarse, pero no se
consideran errores por falta de marcas fuera del fragmento. El desfase mediano
se calcula solo con parejas dentro de la tolerancia, por lo que no representa
los eventos no emparejados. Un valor positivo indica un evento posterior a la
marca, no necesariamente la latencia real del dispositivo.

Antes del primer enganche se usan las detecciones candidatas. Después, se
agregan pulsos de un temporizador ideal en la rejilla, y se suprime cualquier
destello a menos de 150 ms del anterior para evitar duplicados. Si el seguimiento
pierde el enganche, la última rejilla continúa incluso durante silencio o
desacuerdos, hasta que se obtenga una nueva estimación; es una hipótesis de
prueba, no una política definitiva para pausas largas o cambios de canción.
Un salto de secuencia cancela la rejilla; la comparación rechaza capturas con
pérdidas antes del fin del fragmento.

Los pulsos entre ventanas son ideales y la fase se calcula con tiempos de fin
de ventana: no se modela la latencia real del ESP32 ni de los LED. La captura
y el audio reconstruido pueden contener recortes y huecos. Esta prueba no
modifica ni controla el firmware y no garantiza un buen resultado con otras
canciones, cambios de tempo o secciones sin bombo.

#### Referencia manual de bombos

En Windows, `mark_beats.py` permite marcar un fragmento WAV de la captura sin
mostrar las detecciones del firmware. Es necesario proporcionar el archivo
`.npz`, un WAV mono de 16 bits generado a partir de ese archivo, el instante de
inicio del WAV en la captura y una ruta de salida nueva:

```powershell
python .\mark_beats.py ".\capturas\CAPTURA.npz" ".\capturas\FRAGMENTO.wav" --offset 20 --output ".\capturas\referencia.json"
```

Reproduce cada tramo de cuatro segundos; clic izquierdo añade una marca y clic
derecho cerca de una marca la elimina. Escucha y revisa todo el fragmento antes
de guardar. El cursor de reproducción puede retrasarse respecto al sonido: las
marcas manuales son aproximadas. El JSON guarda el intervalo evaluado, los
tiempos referidos a la captura y hashes para identificar los archivos de origen.
No se sobrescribe una referencia existente. El WAV reconstruido puede tener
huecos y recortes; si un golpe no se distingue, no debe tratarse su ausencia
como certeza al evaluar.

#### Comparar umbrales de graves

Para explorar el umbral mínimo de proporción de graves con una referencia
manual de una captura sin saltos de secuencia:

```powershell
python .\compare_bass_thresholds.py ".\capturas\CAPTURA.npz" ".\capturas\referencia.json"
```

El programa comprueba el hash y compara los umbrales 0,55, 0,50, 0,40, 0,30 y
0,20 con emparejamiento uno a uno y tolerancia de 100 ms (`--tolerancia` permite
cambiarla). Se excluyen marcas a menos de esa tolerancia del borde del intervalo,
porque no se dispone de una referencia completa alrededor de ellas. Los eventos
sin pareja se cuentan en todo el intervalo y pueden incluir eventos en esos
bordes. El resumen también muestra la discrepancia de la simulación 0,55 frente
a las detecciones realmente registradas hasta el final de la referencia.

Esta comparación usa RMS, ruido, ataque y umbral registrados por el detector
original, redondeados, y calcula de nuevo el período refractario. **No es una
reproducción exacta**: un umbral diferente podría alterar la evolución del
ruido, el estado inicial y los tiempos de ejecución. La correspondencia con una
marca manual es aproximada; un evento sin pareja no es necesariamente falso.
No demuestra cómo se comporta el umbral en silencio ni en música sin bombo.
No cambia ni instala firmware.

Para explorar un intervalo que el usuario haya identificado como silencio o
música sin bombo, sin marcas individuales, también se puede ejecutar:

```powershell
python .\compare_negative_capture.py ".\capturas\CAPTURA.npz" --inicio 35 --fin 55
```

El intervalo es `[inicio, fin)` en segundos desde la primera muestra observada.
El programa cuenta las detecciones originales y las simuladas, incluyendo
cambios respecto a 0,55. La simulación parte del inicio de la captura y rechaza
datos si hay saltos de secuencia antes del final indicado. La ausencia de
saltos no prueba que exista el estado inicial ni que los datos redondeados
reproduzcan el firmware: los desacuerdos de 0,55 se muestran como advertencia.
La clasificación «sin bombo» y los tiempos de inicio y fin deben confirmarse
externamente; los recuentos no certifican falsos positivos por sí mismos.

El visualizador habilita `TRACE 1` y envía `TRACE 0` al cerrar. Mientras `TRACE`
está activo se suspenden los registros periódicos de diagnóstico, sin cambiar
el algoritmo de detección. Si se interrumpe el programa de forma abrupta,
envía `TRACE 0` por el monitor serie o reinicia el ESP32.

El script anterior `plot_music_mode.py` sigue disponible para graficar los
mensajes de diagnóstico habituales. Su puerto se configura dentro del script y,
al iniciar, sobrescribe `music_mode_beats_log.txt`.

## Alimentación al probar por USB

No conectar simultáneamente una fuente externa al pin 3V3 y USB sin comprobar
el circuito de alimentación de la placa. Si 3V3 proviene de un convertidor
externo, desenchufar el sistema y aislar la salida positiva del convertidor
antes de alimentar por USB; no encender la fuente externa durante la prueba.
Mantener las tierras necesarias del ESP32 y micrófono conectadas y verificar
las tensiones con un multímetro. La conexión concreta depende del hardware.
