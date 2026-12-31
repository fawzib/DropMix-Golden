"""Replay the reviewed custom image locally. No board or Android connection."""
from hashlib import sha256
from pathlib import Path
import struct
import sys

from pr03_layout import resources
from pr03_match import declarations
from pr03_play import AH, AL, STACK, Y, Replay, check_pr03, instructions, require
from pr03_rebuild import FIRST, END, FUNCTIONS

ROOT = Path(__file__).resolve().parents[1]
STOCK = ROOT / "firmware/baselines/PR03/C3410_CSR_PR03_update.img"
CUSTOM = ROOT / "firmware/custom"
SYMBOLS = declarations(ROOT / "firmware/stock_c")
GET, CLEAR = SYMBOLS["get_database"], SYMBOLS["clear_counts"]
TABLE, SIZE = SYMBOLS["attribute_table"], 281

# Every stock entry stays fixed. A relocated body must fit before the next one.
BOUNDARIES = {END, *SYMBOLS.values(), *(start for start, _ in FUNCTIONS.values())}
BRANCHES = {0xE0, 0xE8, 0xEC, 0xF0, 0xF4, 0xF8, 0xFC, 0x2C}


def decode(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "Wrong image for this regression")
    words = [int(line.split()[1], 16) for line in raw.splitlines()[1:]]
    data = struct.pack(">19088H", *words)
    return data, check_pr03.stock_layout(data)


def replay_ops(source, base):
    def window(pc):
        require(FIRST <= pc < END, "Routine outside XAP application")
        limit = min(bound for bound in BOUNDARIES if bound > pc)
        return instructions(source, base, [(pc, limit)])

    ops, spans, used = {}, {}, set()
    for entry in (GET, CLEAR):
        code = window(entry)
        first = code[entry]
        start = entry
        if first[1] == 0xE0:  # Entry branch to a relocated body.
            start = first[4]
            require(start not in BOUNDARIES, "Branch targets another stock entry")
            stub = range(entry, first[0])
            require(used.isdisjoint(stub), "Overlapping entry branch")
            used.update(stub)
            ops[entry] = first
            code = window(start)

        # An early return can precede another path reached by a forward branch.
        through = start
        saw_return = False
        for pc, row in code.items():
            end, op, _, n, target, _ = row
            require(op != 0, "Routine reaches padding before returning")
            ops[pc] = row
            if op in BRANCHES:
                through = max(through, target)
            returns = op == 0x0F or (op == 0xE2 and n == 0)
            saw_return |= returns
            if pc >= through and (returns or op == 0xE0):
                require(saw_return, "Routine has no return")
                break
        else:
            raise ValueError("No complete routine before next stock entry")

        # Apply the linker's checks for local branches and balanced stack frames.
        words = struct.unpack_from(f">{end - start}H", source, (start - base) * 2)
        resources(start, words, f"routine at {start:#06x}")
        require(used.isdisjoint(range(start, end)), "Overlapping replay routines")
        used.update(range(start, end))
        spans[entry] = (start, end)
    return ops, spans


def run(path=None):
    stock, regions = decode(STOCK, check_pr03.SHA256)
    folder = path.parent if path and (path.parent / "VERSION").exists() else CUSTOM
    version = (folder / "VERSION").read_text("ascii").strip()
    checksum, name = (folder / "firmware.sha256").read_text("ascii").split()
    require(name == f"C3410_CSR_{version}_update.img", "Wrong firmware revision")
    if path is None:
        path = folder / name
    require(path.name == name, "Wrong image filename")
    image, layout = decode(path, checksum)
    require(regions == layout, "Region layout changed")
    program = regions[1]
    for part in regions:
        if part != program:
            span = slice(part.offset, part.offset + part.length)
            require(stock[span] == image[span], "Unexpected data change")
    control = stock[regions[3].offset:regions[3].offset + SIZE * 2]
    expected = control.replace(b"C3410_CSR_GTR_PR03", b"C3410_CSR_GTR_" + version.encode("ascii"))
    require(control != expected and control[60*2:65*2].endswith(b'\x26\x2a\x00\xd0\x12'),
            "Unexpected Firmware Revision record")
    source = image[program.offset:program.offset + program.length]
    sim = Replay.__new__(Replay)
    sim.ops, spans = replay_ops(source, program.start - 0x2000)
    sim.leaf_returns = {pc for pc, row in sim.ops.items() if row[1] == 0xE2 and row[3] == 0}
    getter, get_end = spans[GET]
    clear, clear_end = spans[CLEAR]
    sim.visited = set()
    m = sim.mem = [0] * 65536
    m[Y] = STACK
    m[TABLE:TABLE + SIZE] = struct.unpack(">281H", control)
    m[TABLE - 1] = m[TABLE + SIZE] = 0xBEEF
    for _ in range(2):
        sim.visited.clear()
        m[AL] = 0x500
        m[0x500] = 0
        sim.run(GET)
        require(m[AL] == TABLE and m[0x500] == SIZE and getter in sim.visited and m[Y] == STACK,
                "Incorrect registration address, length or stack")
        require(struct.pack(">281H", *m[TABLE:TABLE + SIZE]) == expected,
                "Bluetooth table changed beyond the revision")
        require(m[TABLE - 1] == m[TABLE + SIZE] == 0xBEEF, "Table overrun")

    fills = []
    def fill(pc):
        require(pc == 0x8D0D, "Unexpected ROM call")
        start, value, length = m[AL], m[AH], m[m[Y]]
        fills.append((start - 0x2000, value, length))
        m[start:start + length] = [value] * length

    sim.call = fill
    m[AL], m[0x503] = 0x500, 0x2000
    original = list(range(1, 1763))
    m[0x1FFF:0x2000 + 1761] = original
    sim.visited.clear()
    sim.run(CLEAR)
    require(clear in sim.visited, "Missed clear_counts body")
    require(fills == [(10, 0, 350), (360, 0, 350), (710, 0, 1050)], "Wrong card ranges")
    original[1:6] = [0] * 5
    original[11:-1] = [0] * 1750
    require(m[0x1FFF:0x2000 + 1761] == original and m[Y] == STACK,
            "Incorrect card, status, boundary or stack state")
    print(f"{version} passed. get_database {getter:#06x} ({get_end - getter} words), "
          f"clear_counts {clear:#06x} ({clear_end - clear} words). "
          "Two registrations, 281 words, revision only. All card ranges and guards passed.")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        sys.exit("Usage: python tools/test_dg.py [custom image]")
    run(Path(sys.argv[1]) if len(sys.argv) == 2 else None)
