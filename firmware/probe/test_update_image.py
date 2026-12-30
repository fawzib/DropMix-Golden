"""Verify the Android PR03 reader and chunker, plus inert length controls.

Run the ARM64 FirmwareImage methods. Supply managed strings, lists and arrays.
No device access, loader commands, modified image or exported firmware.
"""
from pathlib import Path
import sys
from struct import pack

from unicorn.arm64_const import UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0
from test_discovery import Discovery, check, load


class StockImage(Discovery):
    IMAGE, WORDS, LAST = 0x3062000, 0x3062100, 0x3062200
    READER_TYPE, READ_LINE = 0x3063000, 0x3064000

    def parse(self, app, source):
        self.u.mem_map(0x3200000, 0x1000000)
        self.heap = iter(range(0x3200000, 0x4200000, 64))
        self.put(self.IMAGE + 0x20, self.string(source))
        self.put(self.IMAGE + 0x28, self.WORDS)
        self.lists[self.WORDS] = []
        self.put(self.READER_TYPE + 0x1b0, self.READ_LINE)
        self.put(app[1][0x2c28668], 0x3080000)  # System.Convert

        def reader(obj, text, _):
            self.put(obj, self.READER_TYPE)
            self.lines = iter(self.text[text].splitlines())

        def read_line(*_):
            line = next(self.lines, None)
            return self.string(line) if line is not None else 0

        def array(_, count, unused=0):
            obj = next(self.heap)
            self.put(obj, 0x3080000)
            self.put(obj + 24, count)
            return obj

        def split(text, sep, count):
            parts = self.text[text].split(chr(self.get(sep + 32)), count - 1)
            parts = [part.strip() for part in parts if part.strip()]
            result = array(0, len(parts))
            for i, part in enumerate(parts):
                self.put(result + 32 + 8*i, self.string(part))
            return result

        def number(_, text, base):
            return int(self.text[text], base)

        self.stub.update({
            0xc45e40: lambda asset, *_: asset, 0xa98db0: reader, self.READ_LINE: read_line,
            0xa83444: lambda s, *_: self.string(self.text[s].strip()),
            0xea8ddc: lambda *_: 0, 0xef0d40: array, 0xa82adc: split,
            0xa83818: lambda s, a, _: self.string(self.text[s].strip(chr(self.get(a + 32)))),
            0xeebc44: lambda obj, *_: obj, 0x9e750c: number, 0x9e6aa8: number,
            0xe360e0: lambda obj, i, _: self.lists[obj][i],
            0xe1d2d8: lambda obj, *_: self.lists.update({obj: bytearray()}),
            0xe1e32c: lambda obj, value, _: self.lists[obj].append(value & 255),
            0xe20018: lambda obj, *_: obj,  # observe List<byte>.ToArray at entry
        })
        # ReadImageFile through the full line loop, stopping before StringReader.Dispose.
        self.u.reg_write(UC_ARM64_REG_SP, 0x3040000)
        self.u.reg_write(UC_ARM64_REG_X0, self.IMAGE)
        self.u.emu_start(0x1a57ec4, 0x1a57f48, count=5_000_000)
        check(self.u.reg_read(UC_ARM64_REG_PC) == 0x1a57f48, "reader stopped early")

    def compare(self, source, size=38176):
        lines = source.splitlines()[1:]
        words = self.lists[self.WORDS]
        check(self.run(0x1a562ec, self.IMAGE) == len(words) == len(lines) == size // 2, "word count")
        expected = bytearray()
        for i, (line, ptr) in enumerate(zip(lines, words)):
            address, value = line.split()
            check((self.get(ptr + 16) & 0xffffffff) == int(address[1:], 16), f"address at word {i}")
            expected.extend(pack("<H", int(value, 16)))
        check(self.run(0x1a56df0, self.IMAGE) == len(expected) == size, "image size")
        chunks = self.run(0x1a562c8, self.IMAGE)
        check(chunks == (size+19)//20, f"wrong chunk count {chunks} for {size} bytes")
        for i in range(chunks):
            offset = self.run(0x1a592e0, self.IMAGE, i)
            check(offset == i * 20, f"offset at chunk {i}")
            self.put(self.LAST, 2)
            obj = self.run(0x1a57cb0, self.IMAGE, i, self.LAST)
            check(self.lists[obj] == expected[offset:offset+20], f"data at chunk {i}")
            # The end flag describes a short read, even for a full last chunk.
            check(self.get(self.LAST) == (offset+20 > size), f"end marker at chunk {i}")
        if size % 20 == 0:
            self.put(self.LAST, 2)
            obj = self.run(0x1a57cb0, self.IMAGE, chunks, self.LAST)
            check(self.lists[obj] == b"" and self.get(self.LAST) == 1, "missing empty end marker")


def run(path):
    text = []
    app = load(path, stock_text=text)
    image = StockImage(app, name=None)
    image.parse(app, text[0])
    image.compare(text[0])
    print(path.name, "PR03 passed 19,088 addresses, 1,908 full chunks and one final 16-byte chunk.")
    # Data-length controls only. No firmware header, payload or descriptors.
    # Retain the earlier lengths alongside the native-transmitter build.
    for size in (48072, 48126, 48142, 48158, 48200, 48202, 48640):
        data = "// Byte count test\n" + "".join(
            f"@{offset:06X}   {offset//2:04X}\n" for offset in range(0, size, 2))
        fixture = StockImage(app, name=None)
        source = data
        if size in (48126, 48142, 48158, 48202):
            # Use the two extra SDK markers at their observed boundaries.
            # Compare against the plain sequence so a skipped word fails.
            rows = data.splitlines()
            rows.insert(4, "// Block Headers")
            rows.insert(29, "// Data Blocks")
            source = "\r\n".join(rows) + "\r\n"
        fixture.parse(app, source)
        fixture.compare(data, size)
        print(path.name, size, "inert bytes,", (size+19)//20, "data chunks. End marker length", size%20)
    print("No Bluetooth transfer or loader execution.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Supply the path of an existing original or Golden APK.")
    for path in sys.argv[1:]:
        run(Path(path))
