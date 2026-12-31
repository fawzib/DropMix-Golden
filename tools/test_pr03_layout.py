"""PR03 bounded link tests. All candidate sources and ELF files are temporary."""

import contextlib
import io
import os
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

import pr03_layout as layout
import pr03_match as match
import pr03_pipeline as pipeline
from pr03_play import AH, AL, STACK, Replay, Y


class RevisionTests(unittest.TestCase):
    def test_only_two_digit_dg(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "VERSION"
            for value in ("DG1", "DG000", "dg01", "DG0X", "PR03", "DG01\nDG02"):
                path.write_text(value)
                with self.assertRaises(ValueError):
                    layout.revision(path.parent)

    def test_revision_change_keeps_one_image(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "custom"
            folder.mkdir()
            for version in ("DG01", "DG02"):
                (folder / "VERSION").write_text(version + "\n")
                image = root / version / f"C3410_CSR_{version}_update.img"
                image.parent.mkdir()
                image.write_bytes(version.encode())
                checksum = pipeline.digest(image.read_bytes())
                with contextlib.redirect_stdout(io.StringIO()):
                    layout.publish(folder, version, image, checksum)
                self.assertEqual(list(folder.glob("*.img")), [folder / image.name])
                self.assertEqual((folder / "firmware.sha256").read_text(), f"{checksum}  {image.name}\n")
            with self.assertRaisesRegex(ValueError, "VERSION changed"):
                layout.publish(folder, "DG01", image, checksum)


class PlacementTests(unittest.TestCase):
    def test_exact_fit_and_fragmentation(self):
        plan = [(10, 18, "a"), (18, 25, "b")]
        sizes = {"a": 5, "b": 4, "custom_x": 3, "custom_y": 3}
        self.assertEqual(
            layout.allocate(plan, sizes, {"custom_y", "custom_x"}, set()),
            [(10, 15, "a"), (15, 18, "custom_x"), (18, 22, "b"), (22, 25, "custom_y")],
        )
        with self.assertRaisesRegex(ValueError, "4 contiguous words"):
            layout.allocate(plan, sizes | {"custom_x": 4}, {"custom_x"}, set())

    def test_split_edges_and_operands(self):
        # A conditional jump crosses the split. The call targets a second
        # helper. A new unconditional branch replaces the fall-through.
        original = {500: ("custom_a", [0x10B, 0x2E8, 0x89C, 0x10F]),
                    510: ("custom_b", [0x314, 0xE2])}
        parts = {"custom_a": [(20, 23, "custom_a", 2, True),
                              (30, 32, "part_1_custom_a", 2, False)],
                 "custom_b": [(40, 42, "custom_b", 2, False)]}
        linked = {20: ("custom_a", [0x10B, 0xAE8, 0x8E0]),
                  30: ("part_1_custom_a", [0xA9C, 0x10F]),
                  40: ("custom_b", [0x314, 0xE2])}
        checked = layout.check_fragments(original, linked, parts)
        self.assertEqual(checked["custom_a"], (1, {40}, [[20, 23], [30, 32]]))
        for pc, index in ((20, 1), (20, 2), (30, 0), (30, 1), (40, 0)):
            key, words = linked[pc]
            bad = words.copy()
            bad[index] ^= 0x100
            with self.assertRaises(ValueError):
                layout.check_fragments(original, linked | {pc: (key, bad)}, parts)

    def test_no_space_for_entry(self):
        with self.assertRaisesRegex(ValueError, "no room"):
            layout.allocate([(0, 1, "a")], {"a": 2}, set(), {"a"})

    def test_invalid_branch_or_end(self):
        pc = layout.FIRST
        with self.assertRaisesRegex(ValueError, "Wrong entry"):
            layout.audit(
                [(pc, pc + 4, "a")],
                {pc: ("entry_a", [0xE0]), pc + 2: ("a", [0xE2])},
                {"a"},
                set(),
                [],
                {},
            )
        with self.assertRaisesRegex(ValueError, "overflow"):
            layout.audit([], {layout.END: ("a", [0xE2])}, set(), set(), [], {})

    def test_no_indirect_calls_or_stack_expansion(self):
        for words in ([0x9F, 0xE2], [0x030B, 0x040F], [0x030B, 0x010B, 0x030F], [0x1C, 0xE2]):
            with self.assertRaises(ValueError):
                layout.resources(100, words, "custom_x")

    def test_dg_command_helpers_share_the_original_frame_budget(self):
        caller = dict(name="incoming", entry=1, body=1, calls=[2], frame=1, stock_frame=2)
        helper = dict(name="custom_parse", entry=None, body=2, calls=[], frame=1)
        paths = layout.check_helper_paths([caller, helper], {}, [])
        self.assertEqual(paths, [dict(path=["incoming", "custom_parse"], words=2, limit=2)])
        for change, reason in ((dict(frame=2), "Stack frame grew"), (dict(calls=[2]), "Recursive"),
                               (dict(calls=[1]), "New call path")):
            with self.assertRaisesRegex(ValueError, reason):
                layout.check_helper_paths([caller, helper | change], {}, [])
        with self.assertRaisesRegex(ValueError, "Stack frame grew"):
            layout.check_helper_paths([caller | dict(name="other"), helper], {}, [])
        with self.assertRaisesRegex(ValueError, "Unreachable"):
            layout.check_helper_paths([helper], {}, [])

    def test_review_covers_sources_placement_and_tools(self):
        report = dict.fromkeys(
            ["build_lock_sha256", "driver", "source_changes", "layout", "program_sha256"], "old"
        )
        for field in report:
            self.assertNotEqual(layout.review_id(report), layout.review_id(report | {field: "new"}))


def example(folder, shorten=True):
    """Make room by combining adjacent fills. Grow a caller and add a leaf."""
    reader = folder / "reader.c"
    code = reader.read_text()
    if shorten:
        a = code.index("{", code.index("void clear_counts("))
        b = code.index("}", a)
        code = (
            code[:a]
            + """{
    rom_memset((word *)reader->cards, 0, 5);
    rom_memset((word *)reader->cards + 10, 0, 1750);
"""
            + code[b:]
        )
    proto = "word custom_period(word value);\n"
    reader.write_text(
        code.replace('#include "board.h"\n', '#include "board.h"\n' + proto).replace(
            "schedule_with_timer(500, 1, 0);", "schedule_with_timer(custom_period(500), 1, 0);"
        )
    )
    extra = folder / "opt_extra.c"
    extra.write_text(
        extra.read_text()
        + "\n"
        + proto
        + "word custom_period(word value)\n{\n    return value + 1;\n}\n"
    )


@unittest.skipUnless(os.getenv("PR03_LOCKED_ROOT"), "requires PR03 toolchain")
class LinkTests(unittest.TestCase):
    def setUp(self):
        tools = Path(os.environ["PR03_LOCKED_ROOT"])
        self.opts = SimpleNamespace(
            compiler=tools / "msys/work/install/gcc/bin/xap-local-xap-gcc.exe",
            binutils=tools / "msys/work/install/binutils/bin",
            reference=tools / "ref-abi",
        )
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.out = self.root / "objects"
        self.out.mkdir()
        self.folder = shutil.copytree(match.SOURCES, self.root / "stock_c")
        shutil.copytree(pipeline.PROBE / "stock_8051", self.root / "stock_8051")
        shutil.copyfile(pipeline.PROBE / "pr03_control.c", self.root / "pr03_control.c")
        self.report = {}

    def link(self):
        with contextlib.redirect_stdout(io.StringIO()):
            return pipeline.compile_variant(
                self.root, self.out, self.opts, layout.Layout(self.report, self.opts.reference)
            )

    def test_identity(self):
        plan, linked, _, _ = self.link()
        ref = match.Reference(
            pipeline.IMAGE.read_bytes(), match.stock.data.definitions(self.opts.reference)
        )
        self.assertEqual(len(plan), 355)
        self.assertEqual(self.report["layout"]["padding_words"], 0)
        for pc, end, name in plan:
            self.assertEqual(linked[pc], (name, ref.code[pc - 8 : end - 8]))

    def test_growth_and_execution(self):
        example(self.folder)
        plan, linked, _, tables = self.link()
        self.assertEqual(sum(map(len, tables.values())), 12)
        info = self.report["layout"]
        self.assertEqual((info["used_words"], info["padding_words"]), (16804, 52))
        changes = {row["name"]: row for row in info["changes"]}
        caller, helper = changes["arm_scan"], changes["custom_period"]
        self.assertEqual((caller["stock_words"], caller["words"], helper["words"]), (22, 26, 2))
        self.assertNotEqual(caller["entry"], caller["body"])
        self.assertEqual(helper["frame"], 0)
        ref = match.Reference(
            pipeline.IMAGE.read_bytes(), match.stock.data.definitions(self.opts.reference)
        )
        program = ref.code.copy()
        for pc, end, _ in plan:
            program[pc - 8 : end - 8] = linked[pc][1]
        drift = pipeline.code_drift(ref, program, plan, match)
        self.assertEqual(
            {e["function"]: e["bytes_changed"] for e in drift},
            {"xap.clear_counts": 128, "xap.arm_scan": 35},
        )
        sim = Replay.__new__(Replay)
        sim.ops = {}
        for pc, (_, words) in linked.items():
            if pc in (caller["entry"], changes["clear_counts"]["entry"]):
                sim.ops.update(layout.decode(pc, words))
        sim.leaf_returns = {pc for pc, row in sim.ops.items() if row[1] == 0xE2}
        calls = []
        schedule = match.declarations(match.SOURCES)["schedule_with_timer"]

        def call(pc):
            if pc == helper["body"]:
                sim.run(pc)
            else:
                self.assertEqual(pc, schedule)
                calls.append((sim.mem[AL], sim.mem[AH]))

        sim.call = call
        for timer, expected in [(0, [(500, 0), (501, 1)]), (1, [(501, 1)])]:
            calls.clear()
            sim.visited = set()
            sim.mem = [0] * 65536
            sim.mem[Y], sim.mem[AL], sim.mem[0x50A] = STACK, 0x500, timer
            sim.run(caller["entry"])
            self.assertEqual(calls, expected)
            self.assertEqual(sim.mem[Y], STACK)
            self.assertTrue({caller["body"], helper["body"]} <= sim.visited)

        # The shortened routine must still skip the status words and both guard words.
        def fill(pc):
            self.assertEqual(pc, 0x8D0D)
            start, value, size = sim.mem[AL], sim.mem[AH], sim.mem[sim.mem[Y]]
            sim.mem[start : start + size] = [value] * size

        sim.call = fill
        sim.mem[AL], sim.mem[0x503] = 0x500, 0x1000
        sim.mem[0xFFF : 0x1000 + 1761] = [77] * 1762
        sim.run(changes["clear_counts"]["entry"])
        self.assertEqual(
            sim.mem[0xFFF : 0x1000 + 1761], [77] + [0] * 5 + [77] * 5 + [0] * 1750 + [77]
        )
        self.assertEqual(sim.mem[Y], STACK)

    def test_no_global_ram(self):
        with (self.folder / "reader.c").open("a") as f:
            f.write("\nvolatile word custom_buffer[10];\n")
        with self.assertRaisesRegex(ValueError, r"unexpected linked section.*\.bss"):
            self.link()

    def test_no_spare_storage(self):
        example(self.folder, shorten=False)
        with self.assertRaisesRegex(ValueError, "contiguous words"):
            self.link()

    def test_no_new_helper_stack(self):
        example(self.folder)
        src = self.folder / "opt_extra.c"
        src.write_text(
            src.read_text().replace(
                "return value + 1;", "volatile word tmp[5]; tmp[0] = value; return tmp[0] + 1;"
            )
        )
        with self.assertRaisesRegex(ValueError, "Stack frame grew"):
            self.link()
