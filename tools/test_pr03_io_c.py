"""Stock I/O compiler regression checks. No device or image output."""
from hashlib import sha256
import os
from pathlib import Path
import struct
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pr03_io_c as io
import pr03_io_control as assembly
from pr03_bus import ReaderIO


# Independent boundaries in the factory program, including both vectors.
EXPECTED = [
    ("reset_vector", 3), ("external_interrupt", 2), ("initialize", 73),
    ("handle_request", 53), ("transfer", 87), ("special", 316),
]


class IoTests(unittest.TestCase):
    def changed(self, old, new, file="io.c"):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            for name in ("io.h", "io.c"):
                source = (io.SOURCE / name).read_text(encoding="ascii")
                if name == file:
                    self.assertIn(old, source)
                    source = source.replace(old, new, 1)
                (folder / name).write_text(source, encoding="ascii")
            return dict(io.compile_io(folder))

    def test_independent_inputs(self):
        reads = []
        read = Path.read_text

        def checked(path, *args, **kwargs):
            self.assertIn(path, [io.SOURCE/"io.c", io.SOURCE/"io.h"])
            reads.append(path.name)
            return read(path, *args, **kwargs)

        with patch.object(Path, "read_text", checked), \
                patch.object(Path, "read_bytes", side_effect=AssertionError("binary input")), \
                patch.object(assembly, "assemble", side_effect=AssertionError("assembly input")):
            entries = io.compile_io()
        self.assertCountEqual(reads, ["io.h", "io.c"])
        self.assertEqual([(name, len(code)) for name, code in entries], EXPECTED)
        program = b"".join(code for _, code in entries)
        self.assertEqual(sha256(program).hexdigest(),
                         "47eec587ce670275b96327cb5e0dfd8e9069497e079e0991cd6b8b465be26a0a")
        if assembly.SOURCE.exists():
            self.assertEqual(program, assembly.rebuild_io())

    def test_register_transfer(self):
        program = b"".join(code for _, code in io.compile_io())
        for octet in range(256):
            port = ReaderIO(program, 0x5a00 | octet)
            self.assertEqual(port.start((octet << 8) | 0x55), (octet << 8) | 0x5a)
            port.acknowledge(0)

    def test_source_changes(self):
        original = dict(io.compile_io())
        for file, old, new, affected in [
            ("io.c", "port1 = 0xff", "port1 = 0xfe", {"initialize"}),
            ("io.h", "SPECIAL = 0xaa", "SPECIAL = 0xab", {"handle_request"}),
            ("io.c", "++rx;", "++tx;", {"transfer"}),
            ("io.h", "DELAY = 72", "DELAY = 70", {"transfer"}),
            ("io.c", "*rx << 6", "*rx << 5", {"special"}),
            ("io.c", "read_fifo(1)", "read_fifo(2)", {"special"}),
            ("io.h", "bit 0x85", "bit 0x86", {"initialize", "transfer"}),
        ]:
            with self.subTest(expression=old):
                changed = self.changed(old, new, file)
                self.assertEqual({k for k in original if changed[k] != original[k]}, affected)

    def test_relocation(self):
        before = dict(io.compile_io())
        after = self.changed("wait_cycles(4)", "wait_cycles(5)")
        self.assertEqual(len(after["transfer"]), len(before["transfer"])+1)
        # A longer clock loop moves the target of the interrupt's special call.
        self.assertNotEqual(after["handle_request"], before["handle_request"])
        self.assertEqual(after["special"], before["special"])
        self.assertEqual(after["initialize"], before["initialize"])

    def test_reject_unsupported_source(self):
        for old, new in [
            ("read_fifo(1)", "read_fifo(3)"),
            ("++rx;", "asm(\"nop\");"),
            ("++rx;", "unknown();"),
            ("port1 = 0xff", "port1 = 256"),
            ("wait_cycles(4)", "wait_cycles(200)"),
            ("reset_vector(void)", "duplicate(void)"),
            ("++rx;", "++rx; @"),
        ]:
            with self.subTest(expression=new), self.assertRaises(ValueError):
                self.changed(old, new)

    @unittest.skipUnless(os.getenv("PR03_REFERENCE"), "set PR03_REFERENCE to the verified stock image")
    def test_whole_file_per_entry(self):
        from pr03_play import check_pr03

        entries = io.compile_io()
        raw = Path(os.environ["PR03_REFERENCE"]).read_bytes()
        self.assertEqual(sha256(raw).hexdigest(), check_pr03.SHA256)
        words = [int(line.split()[1], 16) for line in raw.splitlines()[1:]]
        self.assertEqual(len(words), 19088)
        payload = bytearray(struct.pack("<19088H", *words))
        region = next(i for i in range(3, 27, 4) if words[i+1] == 0x2008)
        start = words[region] + 2*(assembly.IO_HEADER - 8)
        self.assertEqual(struct.unpack_from("<H", payload, start)[0], 534)
        pos = start+2
        for name, code in entries:
            self.assertEqual(payload[pos:pos+len(code)], code, name)
            payload[pos:pos+len(code)] = code
            pos += len(code)
            text = "// Control Header\r\n" + "".join(
                f"@{2*i:06X}   {w:04X}\r\n"
                for i, w in enumerate(struct.unpack("<19088H", payload)))
            self.assertEqual(sha256(text.encode("ascii")).digest(), sha256(raw).digest(), name)
            self.assertEqual(text.encode("ascii"), raw, name)
        self.assertEqual(pos, start+2+534)


if __name__ == "__main__":
    unittest.main()
