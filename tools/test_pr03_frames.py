"""Stock XAP frame tests. Run only the two bounded paths on synthetic RAM."""
from hashlib import sha256
import os
from pathlib import Path
import struct
import unittest

import pr03_match as match
from pr03_play import AL, AH, STACK, Y, Replay, instructions, require
from pr03_rom_abi import direct_frame_access


class FrameCodegen(unittest.TestCase):
    def test_dead_copies_only(self):
        start = ".variant xap2+\n.small\nenter #6\n"
        indirect = "ld AL,@$XAP_UY\nld X,@$XAP_AL\nld AL,@(2,X)\nbsr use\n"
        address = "ld AL,@$XAP_UY\nld AH,@$XAP_AL\nadd AH,#3\nld AL,#4\n"
        self.assertEqual(direct_frame_access(start+indirect+address),
                         start+"ld AL,@(2,Y)\nbsr use\nld AH,@$XAP_UY\nadd AH,#3\nld AL,#4\n")
        for other in [indirect.replace("bsr use", "bsr @(0,X)"), indirect.replace("2,X", "5,X"),
                      indirect.replace("ld X", ".L1:\nld X"), address.replace("ld AL,#4", "add AL,#4"),
                      address.replace("#3", "#6"), address.replace("AH,@$XAP_AL", "X,@$XAP_AL")]:
            self.assertEqual(direct_frame_access(start+other), start+other)
        with self.assertRaises(ValueError):
            direct_frame_access(indirect)


class Frames(Replay):
    """Execute the two callers and callees. Model all other APIs explicitly.

    No hardware or ROM execution. Each stub preserves the caller's frame
    except for the return registers. The test does not assign meaning to
    bytes left there before either call.
    """
    def __init__(self, ops):
        self.ops = ops
        self.mem = [0]*65536
        self.mem[Y] = STACK
        self.visited = set()
        self.pointer = None
        self.writes = []
        self.slot = 1

    def copy_struct(self, src, dst, count):
        require(count in (5, 15), "unexpected copy")
        self.mem[dst:dst+count] = self.mem[src:src+count]

    def call(self, target):
        m = self.mem
        if target in (0x08ec, 0x10d9):
            self.run(target)
            return
        if target == 0x0949:  # find_client
            m[AL] = self.slot
            return
        if target == 0x0ea3:  # load_changed_config
            self.pointer = m[AL]
        elif target == 0x0a5b:  # acceptable_interval
            m[AL] = 1
            return
        elif target == 0xb87f:  # deterministic substitute for Random16
            m[AL] = 0x1234
            return
        elif target == 0x1140:  # write_setting(data, count, offset)
            start, size = m[AL], m[AH]
            self.writes.append((m[m[Y]], m[start:start+size]))
        else:
            require(target in (0x0b6a, 0xe03f, 0x0556, 0x3290, 0x0edf, 0x3cd3,
                               0x1137, 0xef8a, 0xef58, 0x1125), "unexpected API call")
        m[AL] = 0


@unittest.skipUnless(os.environ.get("PR03_REFERENCE"), "set PR03_REFERENCE to a verified build")
class FrameReplay(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw = Path(os.environ["PR03_REFERENCE"]).read_bytes()
        require(sha256(raw).hexdigest() == match.check_pr03.SHA256, "wrong PR03 test image")
        rows = raw.splitlines()[1:]
        start = 27 + 75
        code = [int(line.split()[1], 16) for line in rows[start:start+17589]]
        binary = struct.pack(">17589H", *code)
        require(sha256(binary).hexdigest() == match.stock.PROGRAM_HASH, "unexpected program")
        cls.ops = instructions(binary, 8, [(0x08ec, 0x0949), (0x0ace, 0x0b6a),
                                            (0x0fa4, 0x0fb6), (0x10d9, 0x111b)])

    def test_link_pointer_comes_from_entry_ram(self):
        for prior, slot in [(0x6200, 1), (0x6300, 1), (0x6400, 0)]:
            cpu = Frames(self.ops)
            cpu.slot = slot
            # Four caller words, then six words in link_connected.
            cpu.mem[STACK-4-6+2] = prior
            cpu.mem[AL], cpu.mem[AH] = 0xa82, 0x400
            cpu.run(0x0ace)
            self.assertEqual(cpu.mem[Y], STACK)
            self.assertIn(0x08ec, cpu.visited)
            self.assertEqual(cpu.pointer, prior if slot else None)

    def test_second_setting_word_precedes_return_store(self):
        for prior in (0, 0xa55a, 0xffff):
            cpu = Frames(self.ops)
            # Three caller words, then six words in init_settings.
            cpu.mem[STACK-3-6+4] = prior
            cpu.run(0x0fa4)
            self.assertEqual(cpu.mem[Y], STACK)
            self.assertIn(0x10d9, cpu.visited)
            self.assertEqual(cpu.writes, [(2, [0xabcd]), (4, [0x1234, prior])])
            self.assertEqual(cpu.mem[STACK-3-6+4], 0)


if __name__ == "__main__":
    unittest.main()
