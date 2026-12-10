import hashlib
import io
import json
import math
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mark_beats import load_audio, make_reference, wav_bytes


class MarkBeatsTests(unittest.TestCase):
    def test_roundtrip_audio_and_fragment_coordinates(self):
        samples = np.array([-1000, 0, 1000, 50], dtype=np.int16)
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "fragmento.wav"
            path.write_bytes(wav_bytes(samples, 4000))
            loaded, rate = load_audio(path)
            self.assertEqual(rate, 4000)
            np.testing.assert_array_equal(loaded, samples)
            capture = Path(folder) / "captura.npz"
            capture.write_bytes(b"capture")
            ref = make_reference(capture, path, 20.0, 20.0, [0.25, 19.9])
            self.assertEqual(ref["beat_times_seconds"], [20.25, 39.9])
            self.assertEqual(ref["capture_end_seconds"], 40.0)
            self.assertEqual(ref["capture_sha256"], hashlib.sha256(b"capture").hexdigest())
            self.assertEqual(json.loads(json.dumps(ref))["version"], 1)

    def test_rejects_bad_markers_and_offset(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "x"
            path.write_bytes(b"x")
            for offset, duration, markers in (
                (-1, 10, []), (0, math.nan, []), (0, 10, [10]),
                (0, 10, [-0.1]), (0, 10, [1, 1]), (0, 10, [2, 1]),
                (0, 10, [math.nan]),
            ):
                with self.subTest(offset=offset, duration=duration, markers=markers):
                    with self.assertRaises(ValueError):
                        make_reference(path, path, offset, duration, markers)

    def test_invalid_audio_is_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "stereo.wav"
            with wave.open(str(path), "wb") as w:
                w.setnchannels(2)
                w.setsampwidth(2)
                w.setframerate(4000)
                w.writeframes(b"\0" * 8)
            with self.assertRaises(ValueError):
                load_audio(path)


if __name__ == "__main__":
    unittest.main()
