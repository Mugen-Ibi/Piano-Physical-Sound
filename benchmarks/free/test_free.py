"""Small controls. Never run an oscillator or start the exclusive measurement here."""

import copy
import struct
import unittest

import measure
import plan
import report


def valid_blob():
    data = bytearray(struct.pack("<9I", 0x38334C52, 8, 32, 64, 1, 100, 96000, 1, 10000000))
    for k in plan.KEYS:
        data.extend(struct.pack("<I", 200))
        for contact in (1, 1, 0, 0, 0, 1):
            data.extend(struct.pack("<20I", k, 1, 5, contact, 100, *([0] * 15)))
        data.extend(struct.pack("<QQ", 5, 6) * (64 * 6))
    data.extend(struct.pack("<QQ", 1, 2) * 512)
    return data


def synthetic(jobs):
    marks, capture = {}, []
    profile, timings, empty = measure.internal(valid_blob(), "avx2")
    for job in jobs:
        _, width, rate, keys, _ = job
        meta = {}
        if rate:
            c = plan.case(rate, keys)
            ticks = [(2, 10)] * c.blocks
            ticks[0] = (100000, 50)
            mark = {"hz": 10000000, "width": width, "msvc": 1, "input": "A", "output": "B"}
            meta = {
                "hz": mark["hz"],
                "ready": [0] * 4,
                "done": [1] * 4,
                "before": [0] * 4,
                "init_ticks": 50,
                "loop_ticks": 200000,
                "cpu100": 100000,
                "construction": [1, 2, 3],
            }
        else:
            mark = profile | {"width": width}
            ticks = timings
        marks[measure.label(job)] = mark
        capture.append((tuple(job), mark, meta, ticks, empty))
    return marks, capture


class Cost(unittest.TestCase):
    def test_reversal(self):
        jobs = plan.schedule()
        for pivot in range(84, 672, 168):
            self.assertEqual(
                [x[1:] for x in jobs[pivot - 84 : pivot]], [x[1:] for x in jobs[pivot : pivot + 84][::-1]]
            )

    def test_windows(self):
        for hz in (48000, 96000):
            c = plan.case(hz, 88)
            self.assertEqual(c.frames, hz * 512 // 1000)
            records = plan.events(c)
            self.assertEqual(len(records), 8 * 88 + 6)
            self.assertEqual(len({r[2] for r in records if r[1] == 1}), 88)
            names = [plan.window(c, i) for i in range(c.blocks)]
            self.assertEqual(
                [names.count(w) for w in report.WINDOWS[1:]],
                [1, 3, c.blocks // 2 - 4, c.blocks // 4, c.blocks // 4],
            )
            for pos, op, _, _ in records:
                if op != 2:
                    self.assertEqual((names[pos // 64] == "release"), op == 0)

    def test_complete(self):
        blob = valid_blob()
        self.assertEqual(len(blob), measure.SIZES[0])
        for broken, target in ((blob + b"0", "avx2"), (blob[:-1], "avx2"), (blob, "sse2")):
            with self.assertRaises(ValueError):
                measure.internal(broken, target)

    def test_paired(self):
        order = [True, False] * 4
        data = report.contrast([20] * 8, [25, 10] * 4, order)
        self.assertEqual((data["ab_pct"], data["ba_pct"], data["median_pct"]), (25, -50, -12.5))
        with self.assertRaises(ValueError):
            report.contrast([20] * 8, [25] * 8, [True] * 8)

    def test_end_to_end(self):
        jobs = plan.schedule()
        marks, capture = synthetic(jobs)
        measure.check_marks(marks)
        damaged = copy.deepcopy(marks)
        damaged["sse2-48000-8-V1"]["output"] = "X"
        with self.assertRaises(ValueError):
            measure.check_marks(damaged)
        out = report.analyze({"jobs": jobs, "system": {}, "provenance": {}, "started": ""}, {}, marks, capture)
        self.assertEqual((out["executions"], out["misses"]), (672, 576))
        self.assertEqual(out["events_and_render_calls"], 331776)
        self.assertEqual(out["paired"]["avx2/96000/88/free"]["V3-D3"]["cycles"]["equal"], 8)
        self.assertEqual(out["paired"]["sse2/0/0/64/retrigger"]["V1-L1"]["us"]["median_pct"], 0)


if __name__ == "__main__":
    unittest.main()
