"""Exercise the generated A10h harness and the matched statistics without timing."""

import io
import json
import unittest

import numpy as np
import prelude
import prelude_report as report


class TestPrelude(unittest.TestCase):
    def test_exact_native_inputs(self):
        import itertools
        import math

        # Extract only schedule definitions. The frozen FFI fixture is not
        # imported here and cannot load a library or change working directory.
        driver = prelude.driver().decode()
        compile(driver, "a10.py", "exec")
        body = driver[driver.index("ORDERS=") : driver.index("def encode(")]
        scope = {"itertools": itertools, "math": math}
        exec(body, scope)  # noqa: S102 - hash-checked local schedule fixture, no CLI or file inputs
        groups = json.loads(json.dumps(scope["checked"]()))
        prelude.inputs(groups)
        counts = [
            np.bincount([e[0] // g["n"] for e in g["ev"]], minlength=g["calls"])
            for g in groups
            if g["case"] == "entry"
        ]
        self.assertEqual(len(counts), 16)
        for cells in counts:
            self.assertEqual(np.where(cells)[0].tolist(), [128])
        groups[0]["warm"] -= 1
        with self.assertRaises(ValueError):
            prelude.inputs(groups)

    def test_strict_deadline_and_quantile(self):
        inputs = np.array([[[t, t * 5, 0] for t in (2, 3, 4, 5, 6)]] * 4)
        spec = {"hz": 100, "n": 1}
        normal = report.summarize(inputs, spec, 500)
        self.assertEqual(normal["pooled"]["misses"], 4)
        self.assertEqual(normal["rounds"]["misses"], [1] * 4)
        self.assertEqual(normal["pooled"]["cycles"], [20, 20, 30, 30, 30, 30])
        faster = report.summarize(inputs * 2, spec, 500)
        match = report.compare(normal, faster)
        self.assertEqual(match["misses"], [4, 16])
        self.assertEqual(match["cycles"]["paired"], [100] * 6)
        self.assertEqual(match["increased"], 4)
        self.assertTrue(all(match["flags"].values()))

    def test_no_cross_round_wave_or_event_drift(self):
        g = {"id": "x", "calls": 2, "n": 64, "ev": [[0, 1, 60, 80]]}
        logs = [
            {"id": "x", "v": prelude.VERSIONS[j], "rep": r, "sha": "f" * 64, "times": [[3, 9, 1], [3, 9, 0]]}
            for r, order in enumerate(prelude.ORDERS)
            for j in order
        ]

        def decode():
            raw = io.StringIO("".join(json.dumps(v) + "\n" for v in logs))
            return report.decode(raw, g, 0, 4)

        self.assertEqual(decode()[0]["base"].shape, (4, 2, 3))
        logs[-1]["times"][1][2] = 1
        with self.assertRaises(ValueError):
            decode()
        logs[-1]["times"][1][2] = 0
        logs[-1]["sha"] = "0" * 64
        with self.assertRaises(ValueError):
            decode()


if __name__ == "__main__":
    unittest.main()
