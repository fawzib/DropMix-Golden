"""Regression checks for the A05 ROM return calling convention."""
import unittest

from pr03_rom_abi import lower


PREFIX = "\t.variant xap2+\n\t.small\n"


def function(name, body):
    return (f"\t.type\t{name}, @function\n{name}:\n{body}"
            f"\t.size\t{name}, .-{name}\n")


class RomReturns(unittest.TestCase):
    def test_unrelated_code(self):
        source = PREFIX + function("plain", "\tenter\t#0x1\n\tbsr\tother\n\tleave\t#1\n")
        self.assertEqual(lower(source), source)

    def test_frames_and_distinct_paths(self):
        head = "\tenter\t#0x000f\n\tld\tAL,#7\n\tbne\t.L4\n"
        tail = "\tleave\t#0x000f\n"
        source = head + "\tbsr\trom_return_50_reject\n.L4:\n\tbsr\trom_return_50_complete\n" + tail
        result = head + "\tleave\t#0x0041\n.L4:\n\tleave\t#0x0041\n" + tail
        leaf = "\tbra\trom_return_19\n.L5:\n\tbra\t0,X\n"
        leaf_result = "\tleave\t#0x0013\n.L5:\n\tbra\t0,X\n"
        before = PREFIX + function("window", source) + function("leaf", leaf)
        after = PREFIX + function("window", result) + function("leaf", leaf_result)
        self.assertEqual(lower(before), after)
        self.assertEqual(lower(before.replace("\n", "\r\n")), after.replace("\n", "\r\n"))

    def test_tail_call(self):
        head = "\tenter\t#0x0003\n\tld\tAL,#12\n.L7:\n"
        tail = "\tld\tX,@(0x0002,Y)\n\tadd\tY,#0x0003\n\tbra\trom_return_7\n"
        keep = ".L8:\n\tleave\t#0x0003\n"
        before = PREFIX + function("callback", head + tail + keep)
        after = PREFIX + function("callback", head + "\tleave\t#0x000a\n" + keep)
        self.assertEqual(lower(before), after)
        for pattern, change in [("0x0002,Y", "0x0001,Y"), ("Y,#0x0003", "Y,#0x0004"),
                                ("\tadd\tY", ".L9:\n\tadd\tY")]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                lower(before.replace(pattern, change))

    def test_reject_unsupported_input(self):
        call = "\tbsr\trom_return_2\n"
        prologue = "\tenter\t#1\n"
        normal = function("hook", prologue + call)
        for source in [
            PREFIX + call,
            normal,
            PREFIX + function("no_link", call),
            PREFIX + normal.replace("bsr", "bra"),
            PREFIX + normal.replace("bsr", "ld AL,#"),
            PREFIX + normal.replace("enter", "enterl"),
            PREFIX + normal.replace("enter", "enter #1\n\tenter"),
            PREFIX + normal.replace("rom_return_2", "rom_return_0"),
            PREFIX + normal.replace("rom_return_2", "rom_return_32767"),
            PREFIX + normal.replace("rom_return_2", "rom_return_2+1"),
            PREFIX + normal.replace(".size", ".type"),
        ]:
            with self.subTest(source=source), self.assertRaises(ValueError):
                lower(source)


if __name__ == "__main__":
    unittest.main()
