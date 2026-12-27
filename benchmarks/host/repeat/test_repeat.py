import io
import unittest
from unittest.mock import patch

import numpy as np

from . import cases, play, report


class Replayed(unittest.TestCase):
    def test_order_and_coverage(self):
        all_cases = list(cases.experiments())
        self.assertEqual(len(all_cases), len(set(all_cases)))
        self.assertEqual(len(all_cases), 558)
        for w in (1, 2):
            wc = [c for c in all_cases if c.width == w]
            self.assertEqual(len(wc), 279)
            self.assertEqual([c.keys[0] for c in wc if c.group == "solo"], list(cases.KEYS))
            self.assertEqual(tuple(k for c in wc if c.group == "band" for k in c.keys), cases.KEYS)
            self.assertEqual(
                [n for _, n, _ in wc[0].calls()],
                list(next(iter(cases.signals.schedule(3)))[1][:127])
                + list(cases.signals.blocks(48000, 512)) * 3,
            )
            for c in wc:
                if c.interval != 257:
                    self.assertEqual(sum(n for _, n, _ in c.calls()), c.interval * 6)
                    cmds = [cmd for _, _, cmd in c.calls() if cmd]
                    self.assertEqual(len(cmds), 12)
                    for pair in range(6):
                        self.assertEqual(cmds[pair * 2][-1], (1, c.keys[-1], cases.LEVELS[pair]))
                        self.assertEqual(cmds[pair * 2 + 1][0], (2, c.keys[0], 0))
        self.assertTrue("int wmain" in play.runner_source())

    def test_traces(self):
        sig = cases.signals
        case = cases.Case(1, "solo", (23,))
        stream = bytearray()
        events = frames = 0
        for stage, (_, n, commands) in enumerate(case.calls()):
            events += len(commands)
            frames += n
            stream.extend(sig.HEADER.pack(0, stage, sig.env(0), n, len(commands), 0))
            for e in commands:
                stream.extend(cases.ITEM.pack(0, *e))
            stream.extend(sig.STATE.pack(56, 48000, 1, 1, 0, 0, 0, 0, 0, 0, frames, events))
            stream.extend(bytes(n * 8))
        original = bytes(stream)
        with patch.object(cases, "experiments", return_value=[case]):
            self.assertEqual(len(list(cases.capture(io.BytesIO(original), {}))), 1)
            stream[sig.HEADER.size + 4] = 0
            for malformed in (original[:-1], original + b"_", bytes(stream)):
                with self.assertRaises(ValueError):
                    list(cases.capture(io.BytesIO(malformed), {}))

    def test_onset_and_equality(self):
        a = np.zeros((20, 2), dtype="<f8")
        b = a.copy()
        b[0, 0] = 1e-4
        b[11, 0] = 0.001
        b[15, 1] = 0.01
        b[19, 0] = 0.1
        info = report.segment(a, b)
        self.assertEqual(info["first_over"], [11, 15, 19, None])
        self.assertEqual(info["at"], [19, 0])
        self.assertAlmostEqual(info["db"], 10 * np.log10(2))
        b[0, 0] = np.inf
        with self.assertRaises(ValueError):
            report.segment(a, b)


if __name__ == "__main__":
    unittest.main()
