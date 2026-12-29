"""Schema and replay controls with no compiled engine or reference audio."""

import struct
import unittest

import models
import proof
from proof import signals


def fake():
    data = bytearray()
    for i, ((width, a, b, split), sizes) in enumerate(signals.schedule(1)):
        events = frames = 0
        for j, (n, pending) in enumerate(zip(sizes, (4, 12, 0, 0, 7, 5, 4, 4), strict=True)):
            if j in (6, 7):
                events = frames = 0
            events += pending
            frames += n
            mode = signals.env(a if split and j != 2 else b)
            data += signals.HEADER.pack(i, j, mode, n, pending, 0)
            data += struct.pack("<3If", 0, 1, 21, 112) * pending
            data += signals.STATE.pack(
                56, 48000 if j == 7 else 96000, width, 0, 0, 0, 0, 0, 0, 0, frames, events
            )
            data += bytes(8 * n)
    return data


class Validation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = fake()

    def test_sizes(self):
        self.assertEqual(len({signals.env(i) for i in range(16)}), 16)
        for suite, size, frames in [
            (1, 1024, 475 * 1024),
            (2, 336, 4097 * 336),
            (3, 8, 8 * 127 * 257 + 6 * sum(signals.RATES)),
        ]:
            rows = list(signals.schedule(suite))
            self.assertEqual(len({key for key, _ in rows}), size)
            self.assertEqual(sum(sum(ns) for _, ns in rows), frames)

    def test_signed_zero(self):
        changed = self.data.copy()
        index = signals.HEADER.size + 4 * 16 + signals.STATE.size
        changed[index + 3] = 128
        result = signals.compare(1, self.data, changed)
        self.assertEqual(result["first_difference"]["1/strike/fixed/output"][-2:], ["00000000", "80000000"])
        self.assertEqual(result["groups"]["1/strike/fixed"]["output"], 1)

    def test_discarded(self):
        for changed in (self.data[:-1], self.data + b"z"):
            with self.assertRaises(ValueError):
                list(signals.entries(changed, 1))

    def test_input_and_state(self):
        for index in (0, 8, signals.HEADER.size + 4, signals.HEADER.size + 4 * 16 + 4):
            changed = self.data.copy()
            changed[index] ^= 1
            with self.assertRaises(ValueError):
                signals.compare(1, self.data, changed)
        changed = self.data.copy()
        changed[signals.HEADER.size + 4 * 16 + 12] ^= 1
        self.assertEqual(signals.compare(1, self.data, changed)["groups"]["1/strike/fixed"]["state"], 1)

    def test_missing_positive(self):
        before = signals.compare(1, self.data, self.data)
        groups = {
            label: dict.fromkeys(proof.participants(suite), before) for suite, label in signals.NAMES.items()
        }
        with self.assertRaisesRegex(ValueError, "missed"):
            proof.assess(groups)

    def test_no_instrumentation(self):
        original = {
            path: models.variant.git("show", models.BASE + ":engine/" + path).decode()
            for path in (models.WIRE, models.CONTACT)
        }
        edited = {n: models.expected(n, original) for n in models.MODELS}
        self.assertEqual(edited["predict"][models.WIRE], edited["refresh"][models.WIRE])
        self.assertEqual(edited["refresh"][models.CONTACT], edited["local"][models.CONTACT])
        local = edited["local"][models.WIRE]
        self.assertNotIn("predictedNext{}", local)
        self.assertEqual(local.count("field.upper[i], predictedNext)"), 5)
        self.assertEqual(local.count("float predictedNext = 0;"), 1)


if __name__ == "__main__":
    unittest.main()
