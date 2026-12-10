import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from compare_negative_capture import compare_negative


def save_capture(path, sequence):
    np.savez(path, sequence=sequence, first_us=[0, 600000, 800000, 1200000, 2000000],
             last_us=[1000, 601000, 801000, 1201000, 2001000],
             rms=[0, 30, 30, 30, 30], noise=[1] * 5, onset=[5] * 5,
             threshold=[1] * 5, bass_share=[0, .5, .9, .3, .9],
             beat=[False, False, True, False, True])


class CompareNegativeTests(unittest.TestCase):
    def test_counts_only_requested_interval(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.npz"
            save_capture(path, [0, 1, 2, 3, 4])
            result = compare_negative(path, .5, 1.5)
            self.assertEqual(result["ventanas"], 3)
            self.assertEqual(result["original"], 1)
            self.assertEqual(result["desacuerdos_baseline"], 0)
            self.assertEqual([x["eventos"] for x in result["variantes"]], [1, 2, 2, 3, 3])

    def test_rejects_lost_windows_before_interval_end(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.npz"
            save_capture(path, [0, 1, 3, 4, 5])
            with self.assertRaisesRegex(ValueError, "ventanas perdidas"):
                compare_negative(path, 1.0, 1.5)
            self.assertEqual(compare_negative(path, 0.1, 0.7)["ventanas"], 1)

    def test_rejects_invalid_interval(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "capture.npz"
            save_capture(path, [0, 1, 2, 3, 4])
            for start, end in ((1, 1), (-1, 1), (float("nan"), 1), (0, 10)):
                with self.subTest(start=start, end=end), self.assertRaises(ValueError):
                    compare_negative(path, start, end)


if __name__ == "__main__":
    unittest.main()
