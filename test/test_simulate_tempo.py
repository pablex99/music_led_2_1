import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["MPLBACKEND"] = "Agg"
import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from simulate_tempo import TempoTracker, main, simulate_capture


def write_capture(path, times, beats, sequence=None, bpm=124.0):
    first = np.asarray(np.round(np.asarray(times) * 1_000_000), dtype=np.uint32)
    if sequence is None:
        sequence = np.arange(len(times), dtype=np.uint32)
    np.savez_compressed(path, sequence=sequence, first_us=first, last_us=first + 1000,
                        beat=beats, rms=np.full(len(times), 40.0),
                        clipped=np.zeros(len(times)), song_name="Prueba", real_bpm=bpm)


class TempoSimulationTests(unittest.TestCase):
    def test_tracker_is_causal_and_does_not_predict_silence(self):
        tracker = TempoTracker()
        decisions = [tracker.process(i * 0.5, True) for i in range(25)]
        self.assertTrue(any(decision.locked for decision in decisions))
        self.assertAlmostEqual(decisions[-1].bpm, 120.0, delta=0.2)
        offbeat = tracker.process(12.15, True)
        self.assertTrue(offbeat.locked)
        self.assertFalse(offbeat.candidate)
        empty = tracker.process(12.3, False)
        self.assertFalse(empty.candidate)
        after_silence = tracker.process(14.1, False)
        self.assertFalse(after_silence.locked)
        self.assertFalse(after_silence.candidate)
        self.assertFalse(tracker.process(14.2, True).locked)

    def test_gap_resets_before_classifying_new_detection(self):
        tracker = TempoTracker()
        for i in range(25):
            decision = tracker.process(i * 0.5, True)
        self.assertTrue(decision.locked)
        next_decision = tracker.process(12.15, True, gap=True)
        self.assertFalse(next_decision.locked)
        self.assertTrue(next_decision.candidate)

    def test_short_pause_retains_history_but_never_locks_during_pause(self):
        tracker = TempoTracker()
        for i in range(13):
            tracker.process(i * 0.5, True)
        pause = tracker.process(8.0, False)
        self.assertFalse(pause.locked)
        self.assertFalse(pause.candidate)
        for timestamp in (8.02, 8.05, 8.08):
            self.assertFalse(tracker.process(timestamp, False).locked)
        resumed = tracker.process(8.1, True)
        self.assertFalse(resumed.locked)
        self.assertTrue(resumed.candidate)
        self.assertTrue(tracker.process(8.2, False).locked)
        self.assertFalse(tracker.process(21.0, False).locked)
        self.assertFalse(tracker.process(21.1, True).locked)
        self.assertFalse(tracker.process(21.2, False).locked)

    def test_original_tracker_discards_history_at_pause(self):
        tracker = TempoTracker(retain_history=False)
        for i in range(13):
            tracker.process(i * 0.5, True)
        self.assertFalse(tracker.process(8.0, False).locked)
        self.assertFalse(tracker.process(8.1, True).locked)
        self.assertFalse(tracker.process(8.2, False).locked)

    def test_tracker_can_reacquire_after_a_tempo_change(self):
        tracker = TempoTracker()
        for i in range(25):
            tracker.process(i * 0.5, True)
        tracker.process(14.0, False)
        decisions = [tracker.process(14.1 + i * (60 / 150), True) for i in range(35)]
        self.assertTrue(decisions[-1].locked)
        self.assertAlmostEqual(decisions[-1].bpm, 150.0, delta=0.3)

    def test_abrupt_tempo_change_exposes_rejection_before_reacquisition(self):
        results = []
        for enabled in (False, True):
            tracker = TempoTracker(detect_mismatch=enabled)
            for i in range(40):
                tracker.process(i * 0.5, True)
            changed = [tracker.process(20 + i * 0.4, True) for i in range(60)]
            self.assertTrue(changed[-1].locked)
            self.assertAlmostEqual(changed[-1].bpm, 150, delta=0.3)
            results.append(changed)
        previous, current = results
        self.assertLess(sum(not d.candidate for d in current[:20]),
                        sum(not d.candidate for d in previous[:20]))
        self.assertLess(next(i for i, d in enumerate(current) if d.locked and abs(d.bpm - 150) < 1),
                        next(i for i, d in enumerate(previous) if d.locked and abs(d.bpm - 150) < 1))

    def test_sustained_mismatch_unlocks_and_passes_triggering_detection(self):
        tracker = TempoTracker()
        tracker.bpm, tracker.phase, tracker.strength, tracker.last_update = 120, 0, 0.9, 100
        decisions = [tracker.process(t, True) for t in (0.15, 0.65, 1.15, 1.65, 2.15)]
        self.assertTrue(all(d.locked and not d.candidate for d in decisions[:4]))
        self.assertFalse(decisions[-1].locked)
        self.assertTrue(decisions[-1].candidate)
        self.assertEqual(list(tracker.beats), [0.15, 0.65, 1.15, 1.65, 2.15])

    def test_isolated_false_and_one_short_burst_do_not_unlock(self):
        tracker = TempoTracker()
        tracker.bpm, tracker.phase, tracker.strength, tracker.last_update = 120, 0, 0.9, 100
        results = [tracker.process(t, True) for t in (0.15, 0.5, 1.0, 1.5, 1.65, 2.0, 2.5)]
        self.assertTrue(all(d.locked for d in results))
        self.assertFalse(results[0].candidate)
        self.assertFalse(results[4].candidate)
        self.assertTrue(results[-1].candidate)

    def test_gradual_tempo_with_false_hits_reports_both_tradeoffs(self):
        events = []
        time_value = 0.0
        for i in range(90):
            events.append((time_value, True))
            time_value += 60 / (110 + 30 * i / 89)
        events += [(events[i][0] + 0.18, False) for i in range(0, 90, 4)]
        events.sort()
        counts = []
        for enabled in (False, True):
            tracker = TempoTracker(detect_mismatch=enabled)
            rejected = {True: 0, False: 0}
            for timestamp, actual_beat in events:
                decision = tracker.process(timestamp, True)
                rejected[actual_beat] += not decision.candidate
            counts.append(rejected)
        self.assertLess(counts[1][True], counts[0][True])
        self.assertGreater(counts[1][False], 0)
        self.assertLess(counts[1][False], 23)

    def test_only_beat_decisions_depend_on_a_frame(self):
        tracker = TempoTracker()
        with self.assertRaises(ValueError):
            tracker.process(float("nan"), True)
        tracker.process(1.0, True)
        with self.assertRaises(ValueError):
            tracker.process(1.0, True)

    def test_future_and_reference_bpm_cannot_change_past_decisions(self):
        with tempfile.TemporaryDirectory() as folder:
            a, b = Path(folder) / "a.npz", Path(folder) / "b.npz"
            times = np.arange(0, 15, 0.25)
            beats = np.arange(len(times)) % 2 == 0
            write_capture(a, times, beats, bpm=80)
            write_capture(b, np.r_[times, [15.0, 15.25]], np.r_[beats, [True, False]], bpm=175)
            rows_a, summary = simulate_capture(a)
            rows_b, _ = simulate_capture(b)
            self.assertEqual(rows_a, rows_b[:len(rows_a)])
            self.assertEqual(summary["originales"], int(np.count_nonzero(beats)))
            self.assertEqual(summary["perdidas"], 0)

    def test_wrap_and_missing_sequence_and_invalid_clock(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "wrap.npz"
            np.savez_compressed(path, sequence=np.array([0xFFFFFFFF, 1], dtype=np.uint32),
                                first_us=np.array([0xFFFF0000, 1000], dtype=np.uint32),
                                last_us=np.array([0xFFFF1000, 2000], dtype=np.uint32),
                                beat=[True, True], rms=[10, 10], clipped=[0, 0])
            rows, summary = simulate_capture(path)
            self.assertEqual(summary["perdidas"], 1)
            self.assertTrue(rows[1]["salto"])
            self.assertGreater(rows[1]["segundos"], rows[0]["segundos"])
            write_capture(path, [2, 1], [True, True])
            with self.assertRaises(ValueError):
                simulate_capture(path)

    def test_csv_refuses_to_overwrite(self):
        with tempfile.TemporaryDirectory() as folder:
            path, out = Path(folder) / "in.npz", Path(folder) / "out.csv"
            write_capture(path, [0, 0.5], [True, False])
            with patch("sys.argv", ["simulate_tempo.py", str(path), "--csv", str(out)]), \
                 contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(), 0)
                self.assertEqual(main(), 1)
            self.assertIn("deteccion_original", out.read_text(encoding="utf-8-sig"))


if __name__ == "__main__":
    unittest.main()
