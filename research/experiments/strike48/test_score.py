import random
import unittest

from . import listen, score


class Grouping(unittest.TestCase):
    def panel(self):
        panels = listen.order([f"M_S{i % 2}_M{30 + i // 2}" for i in range(24)], random.Random(83))
        return {
            code: {
                "valid": True,
                "controls": {"screen": [6, 6], "control": [2, 2]},
                "observations": [
                    {
                        "id": k,
                        "key": c,
                        "answer": "A",
                        "kind": "primary",
                        "window": w,
                        "session": code,
                        "correct": c == "A",
                        "confidence": 1,
                    }
                    for k, w, c in rows
                ],
            }
            for code, rows in panels.items()
        }

    def test_position_bias(self):
        z = score.aggregate(self.panel())
        self.assertEqual(
            z["all"], {"correct": 24, "trials": 48, "recordings": 24, "A_chosen": 48, "A_real": 24}
        )
        self.assertEqual(z["transition_counts"], [0, 12, 12, 0])
        self.assertEqual(z["bound"]["midi_clusters"], 12)
        self.assertEqual(z["bound"]["cluster_percentile_95"], [0.5, 0.5])

    def test_invalid_session(self):
        panel = self.panel()
        panel["j17"]["valid"] = False
        result = score.aggregate(panel)
        self.assertEqual(result["all"]["trials"], 36)
        self.assertEqual(sum(result["transition_counts"]), 12)

    def test_duplicate(self):
        panel = self.panel()
        records = panel["j17"]["observations"]
        records[1] = records[0]
        with self.assertRaises(ValueError):
            score.aggregate(panel)
