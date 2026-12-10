import hashlib
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ["MPLBACKEND"] = "Agg"
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from simulate_predicted_flashes import evaluate, match_pairs, simulate_flashes
from simulate_tempo import simulate_capture
from test_simulate_tempo import write_capture


def row(time, locked=False, candidate=False, gap=False, bpm=120, phase=0):
    return {"segundos": time, "enganche": locked, "candidato": candidate,
            "salto": gap, "bpm": bpm, "fase": phase}


class PredictedFlashTests(unittest.TestCase):
    def test_silence_continues_after_lock_but_no_prelock_prediction(self):
        rows = [row(.1, candidate=True), row(.2, locked=True),
                row(1.7), row(2.2)]
        flashes = simulate_flashes(rows)
        self.assertEqual(flashes, [(0.1, "detector"), (0.5, "predicho"),
                                   (1.0, "predicho"), (1.5, "predicho"), (2.0, "predicho")])

    def test_no_double_flash_before_or_after_grid(self):
        rows = [row(.2, locked=True), row(.45, candidate=True),
                row(.6, candidate=True), row(1.01, candidate=True), row(1.2)]
        self.assertEqual(simulate_flashes(rows),
                         [(0.45, "detector"), (1.0, "predicho")])

    def test_gap_cancels_pending_timers_and_reacquires(self):
        rows = [row(.2, locked=True), row(1.2, gap=True),
                row(1.3, candidate=True), row(1.4, locked=True), row(2.1)]
        self.assertEqual(simulate_flashes(rows),
                         [(1.3, "detector"), (1.5, "predicho"), (2.0, "predicho")])

    def test_future_cannot_change_existing_flashes(self):
        before = [row(.2, locked=True), row(1.2)]
        after = before + [row(1.7, locked=True, bpm=150, phase=1.6), row(2.0)]
        self.assertEqual(simulate_flashes(before),
                         [item for item in simulate_flashes(after) if item[0] <= 1.2])

    def test_matching_is_one_to_one(self):
        self.assertEqual(match_pairs([1, 1.5], [.99, 1.01, 1.51], .1), [(0, 0), (1, 2)])

    def test_capture_future_and_reference_bpm_do_not_affect_previous_flashes(self):
        with tempfile.TemporaryDirectory() as directory:
            a, b = Path(directory) / "a.npz", Path(directory) / "b.npz"
            times = np.arange(0, 15, .25)
            beats = (np.arange(len(times)) % 2 == 0) & (times < 12)
            write_capture(a, times, beats, bpm=80)
            write_capture(b, np.r_[times, [15, 15.25]], np.r_[beats, [True, False]], bpm=175)
            original = simulate_flashes(simulate_capture(a)[0])
            extended = simulate_flashes(simulate_capture(b)[0])
            self.assertTrue(any(kind == "predicho" for _, kind in original))
            self.assertEqual(original, [flash for flash in extended if flash[0] <= times[-1] + .001])

    def test_grid_updates_only_after_new_estimate(self):
        rows = [row(.1, locked=True), row(.8),
                row(1.1, locked=True, bpm=150, phase=1.1), row(2.0)]
        self.assertEqual(simulate_flashes(rows),
                         [(0.5, "predicho"), (1.0, "predicho"),
                          (1.5, "predicho"), (1.9, "predicho")])

    def test_reference_hash_boundaries_and_capture_gaps(self):
        with tempfile.TemporaryDirectory() as directory:
            capture, reference = Path(directory) / "capture.npz", Path(directory) / "reference.json"
            times = np.arange(0, 5, .25)
            beats = np.arange(len(times)) % 2 == 0
            write_capture(capture, times, beats)
            ref = {"version": 1, "capture_sha256": hashlib.sha256(capture.read_bytes()).hexdigest(),
                   "capture_start_seconds": 0, "capture_end_seconds": 3,
                   "beat_times_seconds": [.05, .501, 1.001, 2.95]}
            reference.write_text(json.dumps(ref), encoding="utf-8")
            result = evaluate(capture, reference)
            self.assertEqual((result["marcas"], result["excluidas"]), (2, 2))
            self.assertEqual(result["original_coinciden"], 2)
            self.assertEqual(result["original_sin_pareja_interior"], 3)
            self.assertEqual(result["hibrido_sin_pareja_interior"], 3)
            self.assertEqual(len(result["errores_original_ms"]), 2)
            self.assertTrue(all(abs(error) < 0.01 for error in result["errores_original_ms"]))
            ref["capture_sha256"] = "invalid"
            reference.write_text(json.dumps(ref), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Referencia incompatible"):
                evaluate(capture, reference)
            sequence = np.arange(len(times), dtype=np.uint32)
            sequence[5:] += 1
            write_capture(capture, times, beats, sequence=sequence)
            ref["capture_sha256"] = hashlib.sha256(capture.read_bytes()).hexdigest()
            reference.write_text(json.dumps(ref), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "pérdidas"):
                evaluate(capture, reference)

    def test_rejects_bad_time_and_phase(self):
        with self.assertRaises(ValueError):
            simulate_flashes([row(.3), row(.2)])
        with self.assertRaises(ValueError):
            simulate_flashes([row(.1, locked=True, bpm=0)])


if __name__ == "__main__":
    unittest.main()
