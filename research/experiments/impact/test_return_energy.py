import unittest

import numpy as np

from .return_energy import DT, effective_mass, statistics, transitions


def sequence():
    # Four blows, each shown for three frames. The final one has no replacement.
    data = np.zeros((4, 3, 10), dtype=np.float32)
    for i, (speed, coef, force) in enumerate(((1, 1, [2, 2, 2]), (1, 3, [5]), (2, -1, [0, 0, 0]), (1, 1, [0]))):
        data[i, 0, 0] = DT * coef * speed
        x = np.float32(0.001)
        v = np.float32(speed)
        for frame, f in enumerate(force):
            row = data[i, frame]
            row[3], row[7], row[8], row[9] = DT, f, x, v
            v -= DT * row[7] / effective_mass(53)
            x += DT * v
    return data


class TestReset(unittest.TestCase):
    def test_locations(self):
        raw = transitions(sequence(), 53)
        self.assertEqual(raw["calls"].tolist(), [3, 1, 3])
        self.assertEqual(raw["last_positive"].tolist(), [2, 0, -1])
        self.assertEqual(raw["new_first_force"].tolist(), [5, 0, 0])
        self.assertEqual(raw["loaded"].tolist(), [True, False, False])
        np.testing.assert_allclose(raw["new_point_speed"], [-2, 4, 0], atol=1e-6)
        result = statistics(raw)
        self.assertEqual(result["cross"], [[2, 0], [0, 1]])
        self.assertEqual(result["leaving"], 1)
        self.assertLess(result["max_abs_error"]["residual_J"], 1e-8)
        self.assertEqual(result["negative_reset"], 1)

    def test_bad_prefix(self):
        x = sequence()
        x[0, 1, 3] = 0
        with self.assertRaisesRegex(ValueError, "prefix"):
            transitions(x, 53)

    def test_velocity_and_position(self):
        for i in (8, 9):
            x = sequence()
            x[0, 1, i] += 0.01
            with self.assertRaisesRegex(ValueError, "recurrence"):
                transitions(x, 53)

    def test_mass(self):
        self.assertAlmostEqual(float(effective_mass(21)), 0.012, 8)
        self.assertAlmostEqual(float(effective_mass(108)), 0.0037 * 0.4, 8)


if __name__ == "__main__":
    unittest.main()
