import unittest

import numpy as np

from . import acquire as a
from . import report as r


class Strike(unittest.TestCase):
    def test_changes(self):
        text = a.witness().decode()
        self.assertNotIn("states.f32", text)
        self.assertIn("key.stiffnessN", text)
        self.assertIn("std::cin", text)
        self.assertIn("force45", text)

    def test_pulse(self):
        row = r.contact([0, 2, 2, 0, 4, 0])
        self.assertEqual(row["pieces"], 2)
        self.assertAlmostEqual(row["positive_ms"], 3 / 48)
        self.assertAlmostEqual(row["centroid_ms"], 2.75 / 48)
        self.assertAlmostEqual(row["rms_ms"] ** 2, (1.75**2 + 0.75**2 + 2 * 1.25**2) / (4 * 48 * 48))
        self.assertAlmostEqual(row["duration_ms"], 4 / 48)
        for y in ([1, -0.1], [0, 0], [2, np.inf]):
            with self.assertRaises(ValueError):
                r.contact(y)

    def test_counter(self):
        a1 = np.array([1, 1, 0, 2, -1])
        a2 = np.array([1, 1, 1, -1, -1])
        counts = r.pair(a1, a2)
        self.assertEqual(list(counts.values()), [2, 1, 1, 1, False])
        self.assertTrue(r.pair(a1, a1)["screen"])
