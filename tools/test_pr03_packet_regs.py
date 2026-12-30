"""Tests for opt-in XAP2+ packet scratch-register allocation."""
import re
import unittest
from pr03_packet_regs import allocate

PRE = """    .variant xap2+
    .small
    .section .text.example,"ax",@progbits
    .type example, @function
example:
    enter #0x001c
"""
BODY = """    ld X,@(0x0019,Y)
    add X,#0x0001
    st X,@(0x0012,Y)
    ld X,@(0x0019,Y)
    ld AH,@(0x0001,X)
"""


def decode(assembly):
    code = []
    for line in assembly.splitlines()[len(PRE.splitlines()):]:
        op, reg, constant, base = re.fullmatch(
            r"\s*(ld|st|add) (X|AH),(?:@\(|#)(0x[0-9a-f]+)(?:,(X|Y)\))?", line
        ).groups()
        code.append((op, reg, int(constant, 0), base))
    return code


def execute(code, pointer, addend):
    # Compare flag inputs instead of guessing how a specific chip encodes
    # S or C. The same ADD operands imply the same C and S under any such
    # definition. LD/ST set N and Z according to the moved word (xap.md).
    reg = {"Y": 0x4000, "AL": 5, "X": 9, "AH": 0xaffe}
    mem = {(pointer + addend) & 0xffff: (pointer * 31) & 0xffff,
           reg["Y"] + 25: pointer}
    trace = []
    flags_cs = None
    for op, name, value, base in code:
        address = None
        if op == "add":
            flags_cs = (reg[name], value)
            reg[name] = (reg[name] + value) & 0xffff
        else:
            address = (reg[base] + value) & 0xffff
            if op == "ld":
                reg[name] = mem[address]
            elif op == "st":
                mem[address] = reg[name]
        moved = reg[name]
        trace.append((op, address, moved, flags_cs, moved >= 0x8000, moved == 0))
    return reg, mem, trace


class AllocationTests(unittest.TestCase):
    def test_all_address_values_in_ordinary_memory(self):
        # Abstract 16-bit data memory including stack aliases and wraparound.
        # Excludes memory-mapped registers by the pass's contract.
        for addend, count in [(1, 65536), (2, 65536), (127, 65536)]:
            source = PRE + BODY.replace("0x0001", f"0x{addend:04x}")
            allocated = allocate(source, ordinary_objects=True)
            self.assertEqual(allocated, source.replace(" X,", " AH,", 3))
            self.assertEqual(allocate(allocated, ordinary_objects=True), allocated)
            original, revised = decode(source), decode(allocated)
            for pointer in range(count):
                self.assertEqual(execute(original, pointer, addend),
                                 execute(revised, pointer, addend))

    def test_target_and_opt_in(self):
        with self.assertRaises(ValueError):
            allocate(PRE + BODY)
        for directive in (".small", ".variant xap2+"):
            with self.assertRaises(ValueError):
                allocate(PRE.replace(directive, "") + BODY, ordinary_objects=True)

    def test_other_instruction_sequences_remain_unchanged(self):
        for old, new in (
            ("0x001c", "0x001a"),  # Source aliases saved return PC.
            ("enter", "leave"),
            ("0x0012", "0x0019"),
            ("0x0012", "0x001c"),
            ("0x0012", "0x001b"),
            ("0x0019", "0x0017"),  # Only first load changed.
            ("0x0001", "0x0002"),
            ("ld AH", "ld AL"),
            ("ld AH", "next:\n    ld AH"),
            ("ld AH", "bcc .L6\n    ld AH"),
            ("add X", "addc X"),
            ("add X", "add AL"),
            ("st X", "st AH"),
            ("0x0012,Y", "0x0012,X"),
            ("0x0001,X", "0x0001,Y"),
            ("0x0001,X", "symbol,X"),
            ("add X", ".section .text\n    add X"),
            ("    ld X", "    .type another, @function\n    ld X"),
            ("    ld X", "    .size example, .-example\n    ld X"),
        ):
            with self.subTest(old=old, new=new):
                source = (PRE + BODY).replace(old, new, 1)
                self.assertEqual(allocate(source, ordinary_objects=True), source)
        for step in ("0x0000", "0x0080", "-1"):
            source = PRE + BODY.replace("0x0001", step)
            self.assertEqual(allocate(source, ordinary_objects=True), source)


if __name__ == "__main__":
    unittest.main()
