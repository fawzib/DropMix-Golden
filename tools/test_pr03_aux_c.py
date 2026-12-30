"""Offline checks for auxiliary C compilation and split-word packing."""
import contextlib
from hashlib import sha256
import io
import os
from pathlib import Path
import unittest
from unittest.mock import patch

import pr03_aux_c as aux
import pr03_io_control as assembly
import pr03_match as match


class AuxiliaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = aux.SOURCE.read_text(encoding="ascii")
        cls.sections = aux.compile_aux()

    def changed(self, old, new):
        self.assertIn(old, self.source)
        return aux.Compiler(self.source.replace(old, new, 1)).compile()

    def test_independent_source(self):
        read = Path.read_text
        def only_source(path, *args, **kwargs):
            self.assertEqual(path, aux.SOURCE)
            return read(path, *args, **kwargs)
        with patch.object(Path, "read_text", only_source), \
                patch.object(Path, "read_bytes", side_effect=AssertionError):
            built = aux.compile_aux()
        self.assertEqual(match.AUX, tuple((n, len(b)) for n, b in built))
        program = b"".join(data for _, data in built)
        self.assertEqual(sha256(program).hexdigest(),
                         "653b691c2a9eeda06c038f7e0325b722a2dcfcdfb9ca85f3f3a3e9c419559a4a")
        if assembly.SOURCE.exists():
            self.assertEqual(program, assembly.rebuild_aux())

    def test_all_handlers_respond_to_changes(self):
        cases = [
            ("event_c7; /* bit 0xc7", "event_c7; /* bit 0xc5", "poll_events"),
            ("1 << 4", "1 << 5", "clear_state_bit"),
            ("0xc2 ||", "0xc1 ||", "dispatch_state"),
            ("scratch - old_low", "scratch - old_high", "adjust_pair"),
            ("& 0x0b", "& 0x0a", "save_pair"),
            ("limit[2] - ref_low", "limit[1] - ref_low", "compare_counters"),
            ("0x45)", "0x44)", "compare_samples"),
            ("value == 0xaf", "value == 0xae", "merge_flags"),
            ("bus[0x280]", "bus[0x281]", "serve_request"),
            ("0x47;", "0x48;", "inspect_request"),
        ]
        before = dict(self.sections)
        for old, new, expected in cases:
            with self.subTest(expected):
                changed = dict(self.changed(old, new))
                self.assertEqual([n for n in before if changed[n] != before[n]], [expected])

    def test_relocation(self):
        before = dict(self.sections)
        after = dict(self.changed("i < 5; i++", "i < 6; i++"))
        self.assertNotEqual(len(before["adjust_pair"]), len(after["adjust_pair"]))
        self.assertNotEqual(before["poll_events"], after["poll_events"])
        self.assertEqual(before["clear_state_bit"], after["clear_state_bit"])

    def test_reject_wrong_carry_bits(self):
        # A subtraction can consume the carry from an addition (offset).
        # The operation that produced the carry determines which bit to use.
        cases = [
            ("difference >> 15", "difference >> 8"),
            ("sum >> 8", "sum >> 15"),
            ("offset >> 8", "offset >> 15"),
            ("sum = adjusted_low + scratch", "sum = adjusted_low - scratch"),
            ("ref_low - (difference >> 15)", "ref_low - (difference >> 8)"),
            ("sum >> 8", "sum >> 7"),
        ]
        for old, new in cases:
            with self.subTest(old=old, new=new), self.assertRaisesRegex(ValueError, "carry"):
                self.changed(old, new)

    def test_reject_unavailable_carry(self):
        cases = [
            ("sum >> 8", "difference >> 8"),
            ("difference >> 15", "sum >> 15"),
            ("offset >> 8", "(offset + 1) >> 8"),
            ("difference = 0;", ""),
            ("scratch = (u8)offset;", "scratch = (u8)offset; scratch += 1;"),
            ("value - scratch - (offset", "(value + 1) - scratch - (offset"),
            ("if ((u8)(value - scratch", "if (value == 2) return; if ((u8)(value - scratch"),
        ]
        for old, new in cases:
            with self.subTest(old=old, new=new), self.assertRaisesRegex(ValueError, "carry"):
                self.changed(old, new)

    def test_reject_unsupported(self):
        for old, new in [("request = 0;", "while (1) {}"),
                         ("difference = 0;", "difference = 1;"),
                         ("difference & 0x80", "difference & 0x100"),
                         ("value >> 6", "(value + 1) >> 6"),
                         ("change[2] = value;", "change[4] = value;"),
                         ("goto capture;", "goto missing;"),
                         ("value += 2;", "value += 300;")]:
            with self.subTest(old), self.assertRaises((ValueError, OverflowError)):
                self.changed(old, new)

    @unittest.skipUnless(os.getenv("PR03_REFERENCE") and os.getenv("PR03_SDK"),
                         "requires local reference and SDK")
    def test_packed_boundaries(self):
        ref = match.Reference(Path(os.environ["PR03_REFERENCE"]).read_bytes(),
                              match.stock.data.definitions(Path(os.environ["PR03_SDK"])))
        a, b = match.compile_peripherals()
        with contextlib.redirect_stdout(io.StringIO()):
            packed = match.verify_peripherals(ref.code[:], ref, (a, b))
            self.assertEqual(packed, ref.code[8:match.stock.FIRST - 8])
            with self.assertRaisesRegex(ValueError, "function boundaries"):
                match.verify_peripherals(ref.code[:], ref, (a[:-1], b))
            # Alter only the last byte of the odd-length second function.
            name, code = a[1]
            a[1] = (name, code[:-1] + bytes([code[-1] ^ 1]))
            with self.assertRaisesRegex(ValueError, "aux.clear_state_bit differs"):
                match.verify_peripherals(ref.code[:], ref, (a, b))


if __name__ == "__main__":
    unittest.main()
