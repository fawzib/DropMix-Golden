"""Offline tests for the PR03 source lock, variant gate and change report."""

import os
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import pr03_match as match
import pr03_pipeline as pipeline
import pr03_xuv


class LockTests(unittest.TestCase):
    def test_locked_files_and_image(self):
        lock = pipeline.read_lock()
        pipeline.verify_files(pipeline.ROOT, lock["sources"])
        pipeline.verify_files(pipeline.ROOT, lock["pipeline"])
        image = pipeline.IMAGE.read_bytes()
        self.assertEqual(pipeline.digest(image), match.check_pr03.SHA256)
        self.assertEqual(len(image), 305427)
        self.assertEqual(image.count(b"\r\n"), 19089)
        self.assertEqual(lock["stock"]["image_sha256"], match.check_pr03.SHA256)
        self.assertEqual(lock["xap_flags"], list(match.stock.XAP))

    def test_changed_lock_stops(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "build.lock.json"
            p.write_bytes(pipeline.LOCK.read_bytes() + b" ")
            p.with_suffix(".sha256").write_bytes(
                pipeline.LOCK.with_suffix(".sha256").read_bytes()
            )
            with self.assertRaisesRegex(ValueError, "build lock changed"):
                pipeline.read_lock(p)

    def test_tool_and_source_drift(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp) / "compiler"
            files = {"compiler": pipeline.digest(b"a\nb")}
            p.write_bytes(b"a\r\nb")
            pipeline.verify_files(p.parent, files)
            with self.assertRaisesRegex(ValueError, "Locked input changed"):
                pipeline.verify_files(p.parent, files, binary=True)
            p.write_bytes(b"a\nc")
            with self.assertRaisesRegex(ValueError, "Locked input changed"):
                pipeline.verify_files(p.parent, files)

    def test_only_source_overlays(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            variant = root / "variant"
            variant.mkdir()
            (variant / "extra.py").write_text("pass")
            with self.assertRaisesRegex(ValueError, "Unexpected variant file"):
                pipeline.prepare_variant(
                    variant, root / "scratch", pipeline.read_lock(), {}, root
                )

    def test_named_functions_must_match_exactly(self):
        wanted = {"xap.arm_scan"}
        pipeline.verify_intent(wanted, wanted)
        for unexpected in [None, set(), {"io.transfer"}, wanted | {"aux.adjust_pair"}]:
            with self.assertRaises(ValueError):
                pipeline.verify_intent(unexpected, wanted)
        with self.assertRaises(ValueError):
            pipeline.verify_intent(set(), set())

    def test_byte_offsets_at_odd_boundaries(self):
        a = bytes(35178)
        b = bytearray(a)
        # After the 8-word header, 2-byte length, 86-byte poll loop
        # and 13-byte clear handler. One word straddles two entries.
        boundary = 16 + 2 + 86 + 13
        b[boundary - 1 : boundary + 1] = b"xy"
        symbols = match.declarations(match.SOURCES)
        ends = match.source_map(match.SOURCES, symbols)
        plan = [
            (a, b, "entry")
            for a, b in {**ends, **dict(match.stock.FUNCTIONS.values())}.items()
        ]
        ref = SimpleNamespace(
            layout=[SimpleNamespace(start=match.PROGRAM, offset=204)],
            code=struct.unpack("<17589H", a),
        )
        changes = pipeline.code_drift(ref, struct.unpack("<17589H", b), plan, match)
        self.assertEqual(
            [entry["function"] for entry in changes],
            ["aux.clear_state_bit", "aux.dispatch_state"],
        )
        self.assertEqual(
            changes[0]["transfer_bytes"], [[204 + boundary - 1, 204 + boundary]]
        )
        self.assertEqual(
            changes[1]["transfer_bytes"], [[204 + boundary, 205 + boundary]]
        )
        b[0] = 1
        with self.assertRaisesRegex(ValueError, "outside function bodies"):
            pipeline.code_drift(ref, struct.unpack("<17589H", b), plan, match)

    def test_package_rejects_non_program_drift(self):
        raw = pipeline.IMAGE.read_bytes()
        words = [int(line.split()[1], 16) for line in raw.splitlines()[1:]]
        ref = SimpleNamespace(words=words, header=words[:27], raw=raw)
        parts = {}
        for i in range(3, 27, 4):
            off, base, length = words[i : i + 3]
            parts[base] = words[off // 2 : (off + length) // 2]
        result, report = pipeline.validate_package(raw, ref, parts, pr03_xuv)
        self.assertEqual(report["changed_transfer_bytes"], 0)
        self.assertEqual(result, raw)
        parts[match.stock.data.LOOKUP][-1] ^= 1
        with self.assertRaisesRegex(ValueError, "changed the SDK ranges"):
            pipeline.validate_package(raw, ref, parts, pr03_xuv)


@unittest.skipUnless(os.getenv("PR03_LOCKED_ROOT"), "requires private local PR03 tools")
class CompilerTests(unittest.TestCase):
    def test_complete_stock_roundtrip_through_variant_path(self):
        root = Path(os.environ["PR03_LOCKED_ROOT"])
        lock = pipeline.read_lock()
        pipeline.verify_lock(lock, root)
        opts = SimpleNamespace(
            compiler=root / "msys/work/install/gcc/bin/xap-local-xap-gcc.exe",
            binutils=root / "msys/work/install/binutils/bin",
            reference=root / "ref-abi",
        )
        ref = match.Reference(
            pipeline.IMAGE.read_bytes(), match.stock.data.definitions(opts.reference)
        )
        env = {"PATH": str(root / "msys/usr/bin") + os.pathsep + os.environ["PATH"]}
        with TemporaryDirectory() as tmp, patch.dict(os.environ, env):
            folder = Path(tmp)
            plan, linked, packed, tables = pipeline.compile_variant(
                pipeline.PROBE, folder, opts, match
            )
            actual = [*match.xap_header(opts.reference, packed[:457]), *packed]
            for pc, _, _ in plan:
                actual.extend(linked[pc][1])
            self.assertEqual(actual, ref.code)
            self.assertEqual(sum(map(len, tables.values())), 12)
            self.assertEqual(pipeline.code_drift(ref, actual, plan, match), [])


if __name__ == "__main__":
    unittest.main()
