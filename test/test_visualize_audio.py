import math
import os
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["MPLBACKEND"] = "Agg"
import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from visualize_audio import (
    ALPHABET, BANDS, SAMPLE_RATE, SAMPLES, ScrollClock, SerialLineReader,
    TraceHistory, band_levels, build_summary_figure, detection_summary,
    main, parse_trace, run_visualizer, estimate_tempo, save_capture,
    capture_filename, parse_capture_metadata, update_capture_metadata,
)


def frame_line(sequence=1, first=1000, last=64750, payload=None):
    if payload is None:
        samples = [0, 4095] + list(range(SAMPLES - 2))
        payload = "".join(ALPHABET[value >> 6] + ALPHABET[value & 63] for value in samples)
    return (
        f"[TRACE1] {sequence} {first} {last} 0 0 MUSIC 1 "
        f"100.0 50.0 20.0 10.0 0.750 2 {payload}\n"
    )


class VisualizerTests(unittest.TestCase):
    def test_decodes_raw_adc_values_and_measurements(self):
        frame = parse_trace(frame_line())
        self.assertEqual(frame.samples[:3], (0, 4095, 0))
        self.assertEqual(len(frame.samples), SAMPLES)
        self.assertTrue(frame.beat)
        self.assertEqual(frame.bass_share, 0.75)
        self.assertEqual(frame.clipped, 2)

    def test_rejects_bad_payload_and_values(self):
        for line in (
            frame_line(payload="A"),
            frame_line(payload="?" * (SAMPLES * 2)),
            frame_line().replace("0.750", "nan"),
            frame_line().replace("MUSIC", "INVALID"),
        ):
            with self.subTest(line=line[:50]), self.assertRaises(ValueError):
                parse_trace(line)

    def test_gaps_and_wrap_are_visible(self):
        history = TraceHistory()
        history.add(parse_trace(frame_line(sequence=0xFFFFFFFF, first=0xFFFF0000, last=0xFFFFFF06)))
        history.add(parse_trace(frame_line(sequence=1, first=1000, last=64750)))
        self.assertEqual(history.missing_frames, 1)
        self.assertTrue(math.isnan(history.times[1]))
        self.assertTrue(all(math.isnan(band[1]) for band in history.band_levels))
        self.assertTrue(math.isnan(history.wave_times[SAMPLES + 1]))
        self.assertGreater(history.times[-1], history.times[0])

    def test_rejects_restart_or_duplicate(self):
        history = TraceHistory()
        history.add(parse_trace(frame_line()))
        with self.assertRaises(ValueError):
            history.add(parse_trace(frame_line(first=2000, last=65750)))
        self.assertEqual(history.start_time, 0)

    def test_frequency_bands_detect_sine_waves(self):
        for bin_number, expected in ((8, True), (24, False), (48, False), (96, False)):
            with self.subTest(frequency=bin_number * SAMPLE_RATE / SAMPLES):
                samples = tuple(
                    int(round(2048 + 500 * math.sin(2 * math.pi * bin_number * i / SAMPLES)))
                    for i in range(SAMPLES)
                )
                levels = band_levels(samples)
                self.assertEqual(len(levels), len(BANDS))
                if expected:
                    self.assertAlmostEqual(levels[0], 500 / math.sqrt(2), delta=5)
                else:
                    self.assertLess(levels[0], 1)

    def test_constant_signal_has_no_band_energy(self):
        self.assertTrue(all(level == 0 for level in band_levels((2048,) * SAMPLES)))

    def test_scroll_moves_smoothly_and_stops_without_data(self):
        clock = ScrollClock()
        self.assertEqual(clock.update(1.0, 10.0), 1.0)
        self.assertAlmostEqual(clock.update(1.0, 10.033), 1.033)
        self.assertAlmostEqual(clock.update(1.0, 10.066), 1.066)
        self.assertAlmostEqual(clock.update(1.0, 10.200), 1.075)
        self.assertAlmostEqual(clock.update(3.0, 10.233), 1.11625)
        clock.reset()
        self.assertEqual(clock.update(3.0, 10.3), 3.0)

    def test_partial_serial_lines_are_reassembled(self):
        class FakeSerial:
            chunks = iter([b"[TRACE", b"1] example", b"\n"])

            def read_until(self, *_args):
                return next(self.chunks)

        reader = SerialLineReader(FakeSerial())
        self.assertEqual(reader.read_line(), "")
        self.assertEqual(reader.read_line(), "")
        self.assertEqual(reader.read_line(), "[TRACE1] example\n")

    def test_graph_renders_trace(self):
        received = threading.Event()

        class FakeReader:
            def read_line(self):
                received.set()
                time.sleep(0.01)
                return ""

        class FakeAnimation:
            def __init__(self, fig, callback, **_kwargs):
                if not received.wait(1):
                    raise AssertionError("El hilo de lectura no procesó el puerto")
                if not _kwargs.get("blit"):
                    raise AssertionError("La gráfica debe usar actualización parcial")
                artists = callback(0)
                if len(fig.axes) != 4 or len(fig.axes[3].lines) != 1:
                    raise AssertionError("Se esperaba solo la curva de graves")
                if len(artists) != 13:
                    raise AssertionError("Faltan elementos en la actualización parcial")
                fig.canvas.draw()

        with patch("visualize_audio.FuncAnimation", FakeAnimation), patch("visualize_audio.plt.show"):
            history = run_visualizer(FakeReader(), parse_trace(frame_line()))
            self.assertEqual(len(history.beats), 1)

    def test_complete_history_is_not_truncated(self):
        history = TraceHistory(complete=True)
        for i in range(510):
            history.add(parse_trace(frame_line(i, 1000 + i * 74000, 64750 + i * 74000)))
        self.assertEqual(len(history.times), 510)
        self.assertEqual(len(history.beats), 510)
        self.assertEqual(len(history.wave_times), 510 * (SAMPLES + 1))

    def test_remaining_frames_are_drained_on_close(self):
        queued = threading.Event()

        class FakeReader:
            calls = 0

            def read_line(self):
                self.calls += 1
                if self.calls == 1:
                    return frame_line(2, 501000, 564750)
                queued.set()
                time.sleep(0.01)
                return ""

        class FakeAnimation:
            def __init__(self, *_args, **_kwargs):
                pass

        def close_window():
            self.assertTrue(queued.wait(1))

        with patch("visualize_audio.FuncAnimation", FakeAnimation), patch("visualize_audio.plt.show", close_window):
            history = run_visualizer(FakeReader(), parse_trace(frame_line()))
        self.assertEqual(len(history.times), 2)
        self.assertAlmostEqual(history.beats[-1], 0.56375)

    def test_bpm_and_intervals_exclude_missing_frames(self):
        history = TraceHistory(complete=True)
        self.assertEqual(detection_summary(history), ([], None))
        history.add(parse_trace(frame_line(0, 0, 63750)))
        self.assertEqual(detection_summary(history), ([], None))
        history.add(parse_trace(frame_line(1, 500000, 563750)))
        history.add(parse_trace(frame_line(3, 1500000, 1563750)))
        intervals, bpm = detection_summary(history)
        self.assertAlmostEqual(intervals[0].seconds, 0.5)
        self.assertFalse(intervals[0].crosses_gap)
        self.assertTrue(intervals[1].crosses_gap)
        self.assertAlmostEqual(bpm, 120.0)
        history.gaps.append((intervals[0].start, intervals[0].end))
        self.assertIsNone(detection_summary(history)[1])

    def test_serial_is_closed_before_summary(self):
        events = []
        history = TraceHistory(complete=True)

        class FakeConnection:
            def __init__(self, *_args, **_kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                events.append("closed")

            def write(self, value):
                events.append(value)

        def display(result):
            self.assertIs(result, history)
            events.append("summary")

        with patch("sys.argv", ["visualize_audio.py", "--port", "COM3", "--no-save"]), \
             patch("visualize_audio.serial.Serial", FakeConnection), \
             patch("visualize_audio.start_trace", return_value=parse_trace(frame_line())), \
             patch("visualize_audio.run_visualizer", return_value=history), \
             patch("visualize_audio.show_summary", side_effect=display):
            self.assertEqual(main(), 0)
        self.assertEqual(events, [b"TRACE 0\n", "closed", "summary"])

    def test_capture_is_saved_with_raw_samples(self):
        import tempfile
        history = TraceHistory(complete=True)
        history.add(parse_trace(frame_line(0, 0, 63750)))
        history.add(parse_trace(frame_line(1, 500000, 563750)))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "toma.npz"
            save_capture(history, path, "prueba", 124.0)
            with np.load(path) as data:
                self.assertEqual(data["samples"].shape, (2, SAMPLES))
                self.assertEqual(float(data["real_bpm"]), 124.0)
                self.assertEqual(str(data["label"]), "prueba")
                self.assertEqual(list(data["beat"]), [True, True])
        with self.assertRaises(ValueError):
            save_capture(TraceHistory(complete=True), Path("x.npz"), "vacia", None)

    def test_metadata_accepts_unknown_and_validates_bpm(self):
        self.assertEqual(parse_capture_metadata("  Silencio ", ""), ("Silencio", None))
        self.assertEqual(parse_capture_metadata(" Tema ", " 124,5 "), ("Tema", 124.5))
        for value in ("texto", "nan", "inf", "29", "301"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                parse_capture_metadata("Tema", value)

    def test_metadata_update_preserves_samples_and_original_on_error(self):
        import tempfile
        history = TraceHistory(complete=True)
        history.add(parse_trace(frame_line(0, 0, 63750)))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "20261203_221551_503685_volumen_bajo.npz"
            save_capture(history, path, "volumen_bajo", None)
            before = path.read_bytes()
            with patch("visualize_audio.save_capture", side_effect=OSError("disco lleno")):
                with self.assertRaises(OSError):
                    update_capture_metadata(history, path, "volumen_bajo", "Canción", 124)
            self.assertEqual(path.read_bytes(), before)
            self.assertEqual(list(Path(folder).iterdir()), [path])
            target = update_capture_metadata(history, path, "volumen_bajo", "Canción", 124)
            self.assertEqual(target.name, "20261203_221551_503685_Canción_124_BPM.npz")
            self.assertFalse(path.exists())
            with np.load(target, allow_pickle=False) as data:
                self.assertEqual(str(data["label"]), "volumen_bajo")
                self.assertEqual(str(data["song_name"]), "Canción")
                self.assertEqual(float(data["real_bpm"]), 124)
                self.assertEqual(data["samples"][0].tolist(), list(history.frames[0].samples))
            target = update_capture_metadata(history, target, "volumen_bajo", "Silencio", None)
            self.assertEqual(target.name, "20261203_221551_503685_Silencio_sin_bpm.npz")
            with np.load(target, allow_pickle=False) as data:
                self.assertTrue(math.isnan(float(data["real_bpm"])))

    def test_capture_filename_sanitizes_and_preserves_decimal_bpm(self):
        stamp = "20261203_221551_503685"
        self.assertEqual(capture_filename(stamp, "Sunrise Remix", 118.0),
                         f"{stamp}_Sunrise_Remix_118_BPM.npz")
        self.assertEqual(capture_filename(stamp, "../a:b", 124.5),
                         f"{stamp}_a_b_124.5_BPM.npz")
        self.assertEqual(capture_filename(stamp, " ", None),
                         f"{stamp}_sin_nombre_sin_bpm.npz")
        with self.assertRaises(ValueError):
            capture_filename("fecha inválida", "tema", 124)

    def test_metadata_update_does_not_overwrite_existing_capture(self):
        import tempfile
        history = TraceHistory(complete=True)
        history.add(parse_trace(frame_line(0, 0, 63750)))
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "20261203_221551_503685_captura.npz"
            save_capture(history, path, "captura", None)
            occupied = Path(folder) / "20261203_221551_503685_Tema_124_BPM.npz"
            occupied.write_bytes(b"existing")
            result = update_capture_metadata(history, path, "captura", "Tema", 124)
            self.assertEqual(occupied.read_bytes(), b"existing")
            self.assertEqual(result.name, "20261203_221551_503685_Tema_124_BPM_1.npz")
            self.assertFalse(path.exists())

    def test_tempo_estimate_survives_quantization_and_false_hits(self):
        self.assertIsNone(estimate_tempo([0.0, 0.5, 1.0]))
        period = 60 / 124
        beats = [round(i * period / 0.075) * 0.075 for i in range(200)]
        beats += [t + 0.15 for t in beats[::7]]
        beats.sort()
        bpm, strength = estimate_tempo(beats)
        self.assertAlmostEqual(bpm, 124, delta=0.5)
        self.assertGreater(strength, 0.6)

    def test_summary_graph_has_all_detections_and_one_bass_line(self):
        history = TraceHistory(complete=True)
        history.add(parse_trace(frame_line(0, 0, 63750)))
        history.add(parse_trace(frame_line(1, 500000, 563750)))
        fig = build_summary_figure(history)
        self.assertEqual(len(fig.axes), 4)
        self.assertEqual(len(fig.axes[3].lines), 1)
        self.assertEqual([label.get_text() for label in fig.axes[3].texts], ["0.06", "0.56"])
        self.assertEqual(len(fig.axes[0].collections[0].get_segments()), 2)
        FigureCanvasAgg(fig).draw()


if __name__ == "__main__":
    unittest.main()
