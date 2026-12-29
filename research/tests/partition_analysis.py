"""Unit tests for the C ABI partition and bit-comparison driver."""
import json
import numpy as np
import unittest

from research.experiments import partition as p


class Recorder:
    def set_parameters(self, **values):
        self.params = values

    def reset(self):
        self.position = 0
        self.events = []

    def process_into(self, out, events):
        out[:] = np.arange(self.position, self.position+len(out))[:, None]
        for e in events:
            if not (0 <= e.frame < len(out)):
                raise ValueError("out of bounds")
            self.events.append([self.position+e.frame, e.kind, e.number, e.value])
        self.position += len(out)


class PartitionTests(unittest.TestCase):
    def test_event_before_after_boundary(self):
        a = Recorder()
        job = [201, [[0, 3, 67, 127], [63, 2, 55, 0], [64, 3, 64, 100],
                     [64, 1, 62, 88], [200, 1, 71, 112]], {"3": 2}]
        x = p.render(a, job, [64, 1, 8, 7])
        self.assertEqual(a.events, job[1])
        self.assertEqual(a.params, dict(gain=1., resonance=2, room=1.))
        y = p.render(a, job, [p.MAX_FRAMES])
        self.assertEqual(p.difference(x, y)["count"], 0)
        self.assertEqual(a.events, job[1])
        for bad in ([0], [], [p.MAX_FRAMES+1]):
            with self.assertRaises(ValueError):
                p.render(a, job, bad)

    def test_signed_zeros_and_indices(self):
        x = np.zeros((32, 2), np.float32)
        y = x.copy()
        y[1, 0] = -0.
        y[9, 1] = 4
        y[31, 0] = -3
        result = p.difference(x, y)
        self.assertEqual((result["first"], result["last"], result["count"]), (1, 31, 3))
        self.assertEqual((result["peak"], result["rms"]), (4., 5/8))

    def test_frozen_matrix(self):
        data = json.loads(p.MATRIX.read_bytes())
        design = data["design"]
        keys = {f"{hz}-{width}-{label}" for hz, group in design["inputs"].items()
                for label in group for width in p.BACKENDS}
        self.assertEqual(keys, set(data["hashes"]["clock36"]))
        self.assertEqual(len(keys), 168)
        self.assertEqual(len(design["partitions"]), 6)
        for group in design["inputs"].values():
            for n, commands, opts in group.values():
                self.assertTrue(n <= p.MAX_FRAMES)
                self.assertTrue(all(0 <= r[0] < n for r in commands))


if __name__ == "__main__":
    unittest.main()
