"""Replay the reviewed DG01 image locally. No board or Android connection."""
from hashlib import sha256
from pathlib import Path
import struct
import sys

from pr03_play import AH, AL, STACK, Y, Replay, check_pr03, instructions, require

ROOT = Path(__file__).resolve().parents[1]
STOCK = ROOT / "firmware/baselines/PR03/C3410_CSR_PR03_update.img"
DG01 = "419b387083ad15617368c2b9b1f3c8408b3fd9416af73d8cbb78b7567f897c06"
GET, BODY, CLEAR = 0x056D, 0x1D0F, 0x1CD5
TABLE, SIZE = 0x6E63, 281


def decode(path, expected):
    raw = path.read_bytes()
    require(sha256(raw).hexdigest() == expected, "Wrong image for this regression")
    words = [int(line.split()[1], 16) for line in raw.splitlines()[1:]]
    data = struct.pack(">19088H", *words)
    return data, check_pr03.stock_layout(data)


def run(path):
    stock, regions = decode(STOCK, check_pr03.SHA256)
    image, layout = decode(path, DG01)
    require(regions == layout, "Region layout changed")
    program = regions[1]
    for part in regions:
        if part != program:
            span = slice(part.offset, part.offset + part.length)
            require(stock[span] == image[span], "Unexpected data change")
    control = stock[regions[3].offset:regions[3].offset + SIZE * 2]
    expected = control.replace(b"C3410_CSR_GTR_PR03", b"C3410_CSR_GTR_DG01")
    require(control != expected and control[60*2:65*2].endswith(b'\x26\x2a\x00\xd0\x12'),
            "Unexpected Firmware Revision record")
    source = image[program.offset:program.offset + program.length]
    sim = Replay.__new__(Replay)
    sim.ops = instructions(source, 8, [(GET, GET + 2), (CLEAR, BODY), (BODY, BODY + 17)])
    sim.visited = set()
    m = sim.mem = [0] * 65536
    m[Y] = STACK
    m[TABLE:TABLE + SIZE] = struct.unpack(">281H", control)
    m[TABLE - 1] = m[TABLE + SIZE] = 0xBEEF
    for _ in range(2):
        m[AL] = 0x500
        m[0x500] = 0
        sim.run(GET)
        require(m[AL] == TABLE and m[0x500] == SIZE and BODY in sim.visited and m[Y] == STACK,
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
    sim.run(CLEAR)
    require(fills == [(10, 0, 350), (360, 0, 350), (710, 0, 1050)], "Wrong card ranges")
    original[1:6] = [0] * 5
    original[11:-1] = [0] * 1750
    require(m[0x1FFF:0x2000 + 1761] == original and m[Y] == STACK,
            "Incorrect card, status, boundary or stack state")
    print("DG01 passed. Two registrations, 281 words, revision only. All card ranges and guards passed.")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Pass the path of the local DG01 experimental image.")
    run(Path(sys.argv[1]))
