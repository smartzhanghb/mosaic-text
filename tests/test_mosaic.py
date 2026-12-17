"""Font-free tests using synthetic tiles. No real screenshots or passphrases."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
from PIL import Image

from scripts.read_mosaic import lattice, observe, rows

ROOT = Path(__file__).resolve().parents[1]


class MosaicTests(unittest.TestCase):
    def test_grid_phase(self):
        transitions = np.zeros(400)
        transitions[2::8] = 100
        pitch, phase, score = lattice(transitions, 8)
        self.assertAlmostEqual(pitch, 8)
        self.assertAlmostEqual(phase, 3)
        self.assertGreater(score, 0.95)

    def test_layout(self):
        # Draw abstract square patches, average into blocks, then repeat each block.
        for p in (6, 8):
            with self.subTest(block=p):
                rgb = np.full((15 * p, 71 * p, 3), 255, dtype=np.float32)
                for n, cy in [(9, 4), (7, 11)]:
                    for k in range(n):
                        x = round((35.5 + (k - n // 2) * 7.263) * p)
                        y = round(cy * p)
                        rgb[y - 3 * p : y + 3 * p, x - 3 * p : x + 3 * p] = (255, 0, 64)
                        rgb[y - p : y + p, x - p : x + p] = (255, 80, 122)
                blocks = rgb.reshape(15, p, 71, p, 3).mean((1, 3))
                pixels = blocks.repeat(p, axis=0).repeat(p, axis=1)
                layout = rows(pixels)
                self.assertEqual([row[4] for row in layout], [9, 7])
                for row in layout:
                    samples = list(observe(pixels, row))
                    self.assertEqual(len(samples), row[4])
                    self.assertTrue(all(s[0].shape == (4, 5) for s in samples))

    def test_batch_reports_each_failure(self):
        with tempfile.TemporaryDirectory() as folder:
            blank = Path(folder) / "blank.png"
            Image.new("RGB", (300, 100), "white").save(blank)
            result = subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "scripts" / "read_mosaic.py"),
                    "--json",
                    str(blank),
                    str(blank.with_name("missing.png")),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(result.returncode, 1)
            records = json.loads(result.stdout)
            self.assertEqual(len(records), 2)
            self.assertTrue(
                all("error" in item and "text" not in item for item in records)
            )


if __name__ == "__main__":
    unittest.main()
