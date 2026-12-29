"""Run with the local R46c inputs, without a timing runner."""

from dataclasses import replace
import json
import unittest

from frame import Frame, access, recognize
from listing import Ins, control, loops, objects, parse
import study


class Audit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = study.INPUT
        prior = json.loads(study.checked(d / "static.json", study.STATIC))
        old = prior["programs"]["base"]
        path, = (d / "base.dir/Release").glob("*.obj")
        obj = objects(study.checked(path, old["object"]))
        asm = study.checked(d / "base.asm", old["listing"]).decode("utf8")
        _, name, cls.code = next(row for row in parse(asm) if row[0] == "1.2.2")
        cls.obj = obj[name]
        cls.previous = old["by_path"]["1.2.2"]
        cls.edges, cls.calls = control(cls.code, *cls.obj)
        cls.frame = recognize(cls.code, cls.edges)

    def test_pinned_input_and_coverage(self):
        with self.assertRaises(ValueError):
            study.checked(study.INPUT / "static.json", "0" * 64)
        with self.assertRaises(ValueError):
            study.analyze(self.code, self.obj, self.previous | {"ins": 1})

    def test_frame_origin_and_abi_pairs(self):
        self.assertEqual(self.frame.saved_xmm, 10)
        self.assertEqual(study.analyze(self.code, self.obj, self.previous)["counts"]["save_restore"], 20)
        for i, op, args in [
            (0, "movq", "%rcx, %rax"),
            (self.frame.start - 1, "andq", "$-0x40, %rbp"),
            (self.frame.start, "movq", "%rcx, %rbp"),
            (self.frame.start, "xorl", "%ebp, %ebp"),
            (self.frame.start, "subq", "$0x8, %rsp"),
            (self.frame.end + 2, "vmovaps", "-0x20(%r11), %xmm6"),
            (-2, "popq", "%rcx"),
        ]:
            code = list(self.code)
            code[i] = replace(code[i], op=op, args=args)
            with self.assertRaises(ValueError):
                recognize(code, self.edges)

    def test_bypass(self):
        for target in (self.frame.start - 1, self.frame.end + 1):
            edges = list(self.edges)
            edges[self.frame.start] = {target}
            with self.assertRaises(ValueError):
                recognize(self.code, edges)

    def test_bounds_and_inputs(self):
        frame = Frame(256, 40, 4, 0, 1)

        def read(arg):
            return access(Ins(0, "vmovups", arg + ", %ymm2"), frame)

        self.assertEqual(read("0x40(%rbp)")["rsp_end_max"], 192)
        for arg in ("0x41(%rbp)", "0x60(%rbp)", "-0x11(%rbp)", "0x200(%rbp)", "0x150(%rsp)"):
            with self.assertRaises(ValueError):
                read(arg)
        self.assertEqual(access(Ins(0, "movq", "0x150(%rsp), %rcx"), frame)["kind"], "caller_input")
        self.assertEqual(access(Ins(0, "movq", "%rax, 0x20(%rsp)"), frame)["kind"], "outgoing")
        self.assertEqual(access(Ins(0, "vmovss", "%xmm0, (%rbp,%rax,4)"), frame)["kind"], "indexed_unknown")

    def test_backward_jump_and_multiple_entry(self):
        self.assertEqual(loops([{2}, {3}, {1}, set()])[1], {})
        self.assertEqual(loops([{1}, {2, 3}, {1}, set()])[1], {1: {1, 2}})
        with self.assertRaises(ValueError):
            loops([{1, 2}, {2}, {1}])

    def test_relocation_and_contact(self):
        raw, reloc = self.obj
        broken = dict(reloc)
        broken.pop(self.code[next(iter(self.calls))].pc + 1)
        with self.assertRaises(ValueError):
            control(self.code, raw, broken)
        code = list(self.code)
        branch = next(i for i, x in enumerate(code) if x.op.startswith("j"))
        code[branch] = replace(code[branch], args="0x0")
        with self.assertRaises(ValueError):
            control(code, raw, reloc)
        first = next(iter(self.calls))
        code = list(self.code)
        code[first - 2] = replace(code[first - 2], args="0x40(%rbp), %rcx")
        with self.assertRaises(ValueError):
            study.analyze(code, self.obj, self.previous)

    def test_same_loop_same_width_only(self):
        def pairs(read_arg, region):
            rows = [Ins(1, "vmovss", "%xmm3, (%rbp,%r14,4)"),
                    Ins(2, "vmovups", "%ymm3, 0x40(%rbp)"),
                    Ins(3, "vmovups", read_arg)]
            refs = {i: access(x, self.frame) for i, x in enumerate(rows)}
            return study.annotate(refs, {0: {0, 1, 2}, 1: region}, {}, set(), [])["inner_paired"]
        self.assertEqual(pairs("0x40(%rbp), %ymm1", {1, 2}), 2)
        self.assertEqual(pairs("0x40(%rbp), %xmm1", {1, 2}), 0)
        self.assertEqual(pairs("0x60(%rbp), %ymm1", {1, 2}), 0)
        self.assertEqual(pairs("0x40(%rbp), %ymm1", {1}), 0)

    def test_four_objects(self):
        result = study.measure()
        self.assertEqual(result["R46c"], "hold")
        for name, expected in zip(study.NAMES, [(143, 126, 29), (56, 40, 0), (185, 166, 67), (60, 40, 0)]):
            program = result["programs"][name]
            self.assertEqual(len(program["paths"]), 18)
            u = program["uniform"]
            self.assertEqual((u["vector_rbp"], u["loop"], u["inner"]), expected)
            self.assertEqual((u["loop_contact"], u["indexed_unknown"], u["save_restore"]), (28, 12, 80))
            for row in program["paths"].values():
                c = row["counts"]
                self.assertEqual(c["vector_rbp"], c["loop"] + c["acyclic"] + c["indexed_unknown"])
                self.assertEqual(c["fixed"], c["loop_read"] + c["loop_write"] + c["acyclic"])
                self.assertLessEqual(c["inner_paired_no_lea_base"], c["inner_paired"])
                self.assertLessEqual(c["inner_paired"], c["inner_ymm"])


if __name__ == "__main__":
    Audit.setUpClass()
    tests = unittest.defaultTestLoader.getTestCaseNames(Audit)
    for name in tests:
        getattr(Audit(name), name)()
    print(len(tests), "tests passed")
