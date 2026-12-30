"""Offline PR03 regression tests. All edits are to temporary copies."""
import contextlib
import io
import os
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import pr03_match as match

ENV = ("PR03_CC", "PR03_BINS", "PR03_SDK", "PR03_REFERENCE")


class SourceTests(unittest.TestCase):
    def test_wrong_image(self):
        with self.assertRaisesRegex(ValueError, "wrong PR03 reference"):
            match.Reference(b"untrusted", {})

    def test_replaced_assembly(self):
        with self.assertRaisesRegex(ValueError, "wrong PR03 assembly baseline"):
            match.listing("modified")

    def test_unique_entries(self):
        symbols = match.declarations(match.SOURCES)
        locations = [symbols[name] for f in match.SOURCES.glob("*.c")
                     for name in match.FUNCTION.findall(f.read_text(encoding="ascii"))]
        self.assertEqual(len(locations), len(set(locations)))
        self.assertTrue(set(locations).isdisjoint(a for a, _ in match.stock.FUNCTIONS.values()))

    def test_changed_file_cannot_be_saved(self):
        with TemporaryDirectory() as tmp:
            output = Path(tmp)/"output.img"
            with self.assertRaisesRegex(ValueError, "not factory"):
                match.save_verified(output, b"changed")
            self.assertFalse(output.exists())

    def test_missing_function(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)/"stock_c"
            shutil.copytree(match.SOURCES, folder)
            symbols = match.declarations(folder)
            self.assertEqual(len(match.source_map(folder, symbols)), 336)
            (folder/"reader.c").write_text("")
            with self.assertRaisesRegex(ValueError, "boundary|boundaries"):
                match.source_map(folder, symbols)

    def test_bad_header(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"bus.h"
            p.write_text(match.WAIT_CYCLE + "\n")
            match.declarations(p.parent)
            p.write_text(match.WAIT_CYCLE.replace("nop", "nop nop"))
            with self.assertRaisesRegex(ValueError, "inline assembly"):
                match.declarations(p.parent)
            p.write_text("word state; /* 9000 */\nword state; /* 9001 */\n")
            with self.assertRaisesRegex(ValueError, "duplicate declaration"):
                match.declarations(p.parent)

    @unittest.skipUnless(match.stock.SOURCE.exists(), "requires local PR03 mnemonic listing")
    def test_no_silent_fallback(self):
        _, _, end = match.listing(match.stock.SOURCE.read_text(encoding="ascii"))
        symbols = match.declarations(match.SOURCES)
        targets = {symbols[n]: n for f in match.SOURCES.glob("*.c")
                   for n in match.FUNCTION.findall(f.read_text(encoding="ascii"))}
        self.assertEqual(match.source_map(match.SOURCES, symbols), end)
        match.coverage(targets, end)
        targets.pop(symbols["arm_scan"])
        with self.assertRaisesRegex(ValueError, "lost C coverage"):
            match.coverage(targets, end)


@unittest.skipUnless(all(os.environ.get(k) for k in ENV), "requires the local PR03 build paths")
class CompilerTests(unittest.TestCase):
    def setUp(self):
        cc, bins, sdk, img = (Path(os.environ[k]).resolve(strict=True) for k in ENV)
        self.options = SimpleNamespace(compiler=cc, binutils=bins, reference=sdk, image=img,
                                       diagnose=False, show=[])
        self.report = io.StringIO()

    def check(self, file=None, changes=()):
        with TemporaryDirectory() as tmp, contextlib.redirect_stdout(self.report):
            folder = Path(tmp)/"stock_c"
            shutil.copytree(match.SOURCES, folder)
            if file:
                p = folder/file
                source = p.read_text(encoding="ascii")
                for before, after in changes:
                    self.assertIn(before, source)
                    source = source.replace(before, after, 1)
                p.write_text(source, encoding="ascii")
            return match.run_check(self.options, folder)

    def test_every_replacement_and_final_link(self):
        import pr03_io_control
        with TemporaryDirectory() as tmp:
            self.options.output = Path(tmp)/"rebuilt.img"
            with patch.object(match.stock, "from_source", side_effect=AssertionError("old build")), \
                    patch.object(match, "listing", side_effect=AssertionError("listing input")), \
                    patch.object(pr03_io_control, "assemble", side_effect=AssertionError("8051 listing")):
                self.assertTrue(self.check())
            raw = self.options.output.read_bytes()
            self.assertEqual(raw, self.options.image.read_bytes())
            with self.assertRaises(FileExistsError):
                match.save_verified(self.options.output, raw)
            self.assertEqual(self.options.output.read_bytes(), raw)
        output = self.report.getvalue()
        n = sum(len(match.FUNCTION.findall(f.read_text(encoding="ascii")))
                for f in match.SOURCES.glob("*.c"))
        self.assertEqual(output.count("PASS "), n + len(match.stock.FUNCTIONS))
        self.assertEqual(output.count("PASS "), 355)
        self.assertEqual(output.count("PASS-8051 "), 16)
        self.assertIn("16856/16856 XAP words", output)
        self.assertIn("12 compiler-generated switch tables matched", output)
        self.assertIn("Six XUV regions identical", output)
        self.assertIn("Every step and the final link matched", output)


    @unittest.skipUnless(os.getenv("PR03_FACTORY_PROFILE"), "needs Windows protected factory profile")
    def test_profile_does_not_read_image(self):
        self.options.profile = Path(os.environ["PR03_FACTORY_PROFILE"])
        self.options.image = None
        read = Path.open

        def inputs_only(path, *args, **kwargs):
            if path.suffix.lower() in (".img", ".apk", ".zip", ".asm") or path == match.stock.SOURCE:
                raise AssertionError("unwanted input")
            return read(path, *args, **kwargs)

        with patch.object(Path, "open", inputs_only):
            self.assertTrue(self.check())
        self.assertIn("No firmware image used as input", self.report.getvalue())
        self.assertEqual(self.report.getvalue().count("PASS "), 355)
        self.assertEqual(self.report.getvalue().count("PASS-8051 "), 16)

    def test_changed_code_without_image(self):
        self.options.profile = Path("unavailable")
        self.options.image = None
        with self.assertRaisesRegex(ValueError, "xap.arm_scan differs from stock"):
            self.check("reader.c", [("schedule_with_timer(500, 1", "schedule_with_timer(501, 1")])

    @unittest.skipUnless(os.name == "nt", "Windows profile")
    def test_invalid_profile_has_no_fallback(self):
        with TemporaryDirectory() as tmp:
            self.options.profile = Path(tmp)/"invalid.dpapi"
            self.options.profile.write_bytes(b"invalid private resource")
            self.options.output = Path(tmp)/"invalid.img"
            with self.assertRaisesRegex(ValueError, "profile unavailable"):
                self.check()
            self.assertFalse(self.options.output.exists())

    def test_changed_timer(self):
        with self.assertRaisesRegex(ValueError, "arm_scan differs at firmware byte"):
            self.check("reader.c", [("schedule_with_timer(500, 1", "schedule_with_timer(501, 1")])

    def test_swapped_switch_targets(self):
        self.options.diagnose = True
        with self.assertRaisesRegex(ValueError, "changed switch targets .*game_read"):
            self.check("game.c", [("case 0x25:", "case PLACEHOLDER:"),
                                  ("case 0x28:", "case 0x25:"),
                                  ("case PLACEHOLDER:", "case 0x28:")])

    def test_changed_noncode(self):
        ref = match.Reference(self.options.image.read_bytes(),
                              match.stock.data.definitions(self.options.reference))
        ref.verify(ref.code, "control")
        ref.sections[match.stock.data.CONSTANTS][0] ^= 1
        with self.assertRaisesRegex(ValueError, "data differs at firmware byte"):
            ref.verify(ref.code, "data")


if __name__ == "__main__":
    unittest.main()
