import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import images


def example():
    buf = bytearray(520)
    buf[:2] = b"MZ"
    struct.pack_into("<I", buf, 60, 80)
    buf[80:84] = b"PE\0\0"
    struct.pack_into("<HHIIIHH", buf, 84, 0x8664, 1, 19, 0, 0, 240, 0)
    struct.pack_into("<H", buf, 104, 0x20B)
    struct.pack_into("<Q", buf, 128, 0x140000000)
    struct.pack_into("<8s4I", buf, 344, b".text", 5, 4096, 8, 512)
    struct.pack_into("<I", buf, 380, 0x60000020)
    buf[512:] = b"abcdepad"
    return buf


class Linked(unittest.TestCase):
    def test_section(self):
        info, raw = images.pe(example())
        self.assertEqual(info["base"], 0x140000000)
        self.assertEqual(raw[".text"], b"abcde")
        self.assertEqual(info["sections"][".text"]["rva"], 4096)
        with self.assertRaises(ValueError):
            images.pe(example()[:-4])

    def test_different(self):
        d = images.diff(b"abc", b"abd0")
        self.assertEqual((d["first"], d["different"], d["last"]), ([2, 3], 2, 3))
        self.assertTrue(images.diff(b"", b"")["same"])

    def test_symbol(self):
        self.assertEqual(images.identify("??$render@$00$0A@$0A@@Key@more"), "1.0.0")
        self.assertEqual(images.identify("??$render@$02$01$01@Key@more"), "3.2.2")
        with self.assertRaises(ValueError):
            images.identify("other")

    def test_locate(self):
        data = b"xxAB1234CDyy"
        self.assertEqual(images.layout.locate(data, b"AB0000CD", [2]), 2)
        with self.assertRaises(ValueError):
            images.layout.locate(data * 2, b"AB0000CD", [2])


if __name__ == "__main__":
    unittest.main()
