import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compare_bass_thresholds import compare, match_count, replay


class CompareBassTests(unittest.TestCase):
    def test_refractory_and_unchanged_threshold(self):
        times = np.array([0.0, 0.6, 0.7, 0.8, 1.0])
        rms = np.array([0, 30, 30, 30, 30])
        noise = np.ones(5)
        onset = np.full(5, 5)
        threshold = np.ones(5)
        share = np.array([0, 0.5, 0.9, 0.9, 0.9])
        self.assertEqual(replay(times, rms, noise, onset, threshold, share, 0.55).tolist(),
                         [False, False, True, False, True])
        self.assertEqual(replay(times, rms, noise, onset, threshold, share, 0.40).tolist(),
                         [False, True, False, True, True])

    def test_one_to_one_matching_and_empty_data(self):
        self.assertEqual(match_count([1.0, 1.15], [1.06, 1.12], 0.1), 2)
        self.assertEqual(match_count([1.0], [1.01, 1.02], 0.1), 1)
        self.assertEqual(match_count([], [1], 0.1), 0)

    def test_validates_hash_edges_and_gap(self):
        with tempfile.TemporaryDirectory() as folder:
            capture = Path(folder) / "capture.npz"
            reference = Path(folder) / "reference.json"

            def save(seq):
                np.savez(capture, sequence=np.asarray(seq, dtype=np.uint32),
                         first_us=np.array([0, 600000, 700000, 1000000, 2000000]),
                         last_us=np.array([1000, 601000, 701000, 1001000, 2001000]),
                         rms=[0, 30, 30, 30, 30], noise=[1] * 5, onset=[5] * 5,
                         threshold=[1] * 5, bass_share=[0, .5, .9, .9, .9],
                         beat=[False, False, True, True, True])

            def save_reference():
                reference.write_text(json.dumps({
                    "version": 1, "capture_sha256": hashlib.sha256(capture.read_bytes()).hexdigest(),
                    "capture_start_seconds": 0.0, "capture_end_seconds": 2.0,
                    "beat_times_seconds": [0.05, 0.701, 1.001, 1.99],
                }), encoding="utf-8")

            save([0, 1, 2, 3, 4])
            save_reference()
            result = compare(capture, reference)
            self.assertEqual(result["marcas"], 2)
            self.assertEqual(result["excluidas_borde"], 2)
            self.assertEqual(result["observado_coincidencias"], 2)
            save([0, 1, 3, 4, 5])
            with self.assertRaisesRegex(ValueError, "referencia no corresponde"):
                compare(capture, reference)
            save_reference()
            with self.assertRaisesRegex(ValueError, "saltos"):
                compare(capture, reference)


if __name__ == "__main__":
    unittest.main()
