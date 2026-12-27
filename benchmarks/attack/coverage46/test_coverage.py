import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import study


class Coverage(unittest.TestCase):
    paths = ("1.2.2", "2.2.0")

    def series(self, k):
        for n, count in enumerate([88 * 64, 88 * 64, 119 * 88 * 64, 119 * 88 * 64]):
            a = count // 2 + k
            yield [n, 1, 2, 2, a, 2 * a, a, 2 * a]
            b = count - a
            yield [n, 2, 2, 0, b, 2 * b, 0, 0]

    def test_strict(self):
        for change, expected in [(-1, False), (0, False), (1, True)]:
            data = study.visits(self.series(change), self.paths)
            self.assertEqual(len(data), 4)
            self.assertTrue(all(r["majority"] == expected for r in data.values()))

    def test_invalid(self):
        data = list(self.series(0))
        for panel in (data[1:], data + [data[0]], data[:-1], [[0, 2, 2, 2, 1, 2, 1, 2]], [data[0][:-1] + [-1]]):
            with self.assertRaises(ValueError):
                study.visits(panel, self.paths)
        for row in ([0, 1, 2, 2, 1, 2, 0, 1], [0, 1, 2, 2, 3, 4, 2, 4]):
            with self.assertRaises(ValueError):
                study.visits([row], self.paths)

    def test_gate(self):
        flags = [0xFED8320B, 0xF1BF97A9, 0xE7]
        self.assertTrue(study.with_cpu(flags))
        for i, positions in enumerate(((12, 27, 28), (5, 16, 17, 28, 30, 31), (1, 2, 5, 6, 7))):
            for b in positions:
                test = list(flags)
                test[i] &= ~(1 << b)
                self.assertFalse(study.with_cpu(test))
        gate = study.prep.gate()
        self.assertIn("_xgetbv", gate)
        self.assertNotIn("printf", gate)
        for state in (False, True):
            host = study.prep.host(state)
            self.assertLess(host.index("if (!canCompare()"), host.index("std::make_unique<piano::Piano>"))
            self.assertEqual("coverage46::begin" in host, state)

    def test_materialization(self):
        for rev in study.prep.PARENTS.values():
            code = study.prep.variant.git("show", rev + ":" + study.prep.GIT_SOURCE).decode()
            self.assertEqual(study.prep.strings(code).count("coverage46::sample"), 1)
            cm = study.prep.variant.git("show", rev + ":engine/CMakeLists.txt").decode()
            generated = study.prep.cmake(cm)
            self.assertEqual(generated.count("/arch:AVX512 /vlen=256"), 1)
            self.assertIn("atelier_passive46 PRIVATE /arch:AVX2", generated)
        self.assertEqual(len(list(study.schedule())), 10)


if __name__ == "__main__":
    unittest.main()
