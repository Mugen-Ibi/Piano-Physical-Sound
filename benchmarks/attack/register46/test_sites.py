import unittest

import static_sites as s
import study


class Sites(unittest.TestCase):
    def test_release_commands(self):
        base = "/O2 /arch:AVX2 /fp:precise"
        newer = "/O2 /arch:AVX512 /vlen=256 /fp:precise"
        study.verify_flags(["^STRINGS.CPP", base], False)
        study.verify_flags(["^STRINGS.CPP", newer], True)
        for cmd in (
            base,
            newer.replace("/vlen=256", ""),
            newer + " /vlen=512",
            newer.replace("/fp:precise", "/fp:fast"),
            newer.replace("/O2", "/Od"),
        ):
            with self.assertRaises(ValueError):
                study.verify_flags([cmd], True)
        with self.assertRaises(ValueError):
            study.verify_flags([newer, newer], True)

    def test_spill_proxy(self):
        result = s.counts(
            [
                ("leaq", "0x20(%rsp),%rcx"),
                ("vmovaps", "%ymm16,0x80(%rsp)"),
                ("vmovsd", "0x10(%rbp),%xmm15"),
                ("vmulps", "%ymm3,%ymm4,%ymm31"),
                ("vfnmadd231ps", "0x10(%rax),%zmm1,%zmm17"),
                ("callq", "0"),
            ]
        )
        self.assertEqual(
            result,
            {
                "ins": 6,
                "calls": 1,
                "stack": 1,
                "vector_stack": 1,
                "vector_rbp": 1,
                "high": 3,
                "zmm": 1,
                "ymm": 2,
                "fused": 1,
            },
        )

    def test_no_false_positive_on_related_instructions(self):
        got = s.counts(
            [("vmulps", "%ymm15,%ymm13,%ymm12"), ("vmovaps", "(%rax),%ymm4"), ("movq", "-0x44(%rsp),%r14")]
        )
        self.assertEqual((got["high"], got["stack"], got["vector_stack"]), (0, 1, 0))

    def test_guard(self):
        def trial(n, hi, wide=0):
            row = {"high": hi, "vector_stack": n, "zmm": wide, "fused": 0}
            return {"all": row, "uniform": row, "by_path": dict.fromkeys(s.UNIFORM, row)}

        ref = trial(3, 0)
        self.assertFalse(s.judge(ref, trial(3, 1))["register_hypothesis"])
        self.assertFalse(s.judge(ref, trial(2, 0))["register_hypothesis"])
        self.assertTrue(s.judge(ref, trial(2, 1))["register_hypothesis"])
        self.assertTrue(s.judge(ref, trial(2, 1, 1))["hold_width_or_fusion"])
        with self.assertRaises(ValueError):
            s.judge(trial(2, 1), ref)


if __name__ == "__main__":
    unittest.main()
