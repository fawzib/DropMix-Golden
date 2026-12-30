"""Count only the Android data requests for inert lengths. No hardware.

Use the unmodified Settings control through its simulated configuration step.
Supply counting words instead of any firmware for the isolated data phase.
No image construction, export, Java calls, Bluetooth transport or loader.
"""
from pathlib import Path
from struct import pack
import sys
from zipfile import ZipFile

from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_X0
from test_update_transfer import Transfer, TRANSFER_REFS, METADATA, check, setup


class SizeControl(Transfer):
    empty = False

    def ack(self, field, value, expected):
        if field == self.field and value == b'\2':
            # At this point the stock merge has already been verified.
            # Provide a synthetic managed list before the first data request.
            words = []
            for offset in range(0, self.length, 2):
                obj = next(self.heap)
                self.put(obj + 16, ((offset // 2) << 32) | offset)
                words.append(obj)
            self.lists[self.WORDS] = words
            self.counter = b''.join(pack('<H', i) for i in range(self.length // 2))
            check(self.snapshot() == self.counter and
                  self.run(0x1a56df0, self.IMAGE) == self.length and
                  self.run(0x1a562c8, self.IMAGE) == (self.length + 19)//20, 'wrong length control')
        super().ack(field, value, expected)

    def hook(self, u, pc, size, data):
        if pc == self.WRITE and u.reg_read(UC_ARM64_REG_X0+5) == 0:
            # Stop at the empty request. Do not acknowledge it or let
            # the ordinary PR03 test accept an empty data operation.
            reg = lambda i: u.reg_read(UC_ARM64_REG_X0+i)
            check(self.word(24) == 14 and self.word(0x40)*20 == self.length and
                  not self.empty and not self.io and not self.finished and
                  reg(1) == self.PEER and self.text[reg(2)] == self.loader and
                  self.text[reg(3)] == self.data and self.get(reg(4)+24) == 0 and
                  reg(6) == 1 and self.bindings[reg(7)][1] == 0x207aa3c,
                  'unexpected empty operation')
            self.empty = True
            u.reg_write(UC_ARM64_REG_X0, 0)
            u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))
            return
        super().hook(u, pc, size, data)

    def test_size(self, length):
        self.length = length
        self.send_config()
        for offset in range(0, length, 20):
            check(self.word(24) == 14 and self.word(0x40) == offset//20 and not self.finished
                  and not self.empty, 'unexpected data phase')
            self.ack(self.data, self.counter[offset:offset+20], 0x207aa3c)
        if length % 20:
            check(not self.empty and self.word(24) == 15 and self.io[:2] == (self.field, b'\4')
                  and self.finished == [(15, self.io)], 'missing final control request')
        else:
            check(self.empty and not self.finished and not self.io and self.word(24) == 14,
                  'expected a zero-byte request before final control')
        print(length, 'inert bytes,', self.word(0x40), 'completions,',
              'empty request outstanding' if self.empty else 'final control requested')


def run(path):
    source = []
    app, _, _ = setup(path, SizeControl, TRANSFER_REFS, stock_text=source)
    with ZipFile(path) as apk:
        meta = apk.read(METADATA)
    print(path.name, 'simulated Android data boundary')
    # Include the native-transmitter build and both lead-word boundaries.
    for size in (48072, 48126, 48140, 48142, 48158, 48200, 48202, 48640):
        d = SizeControl(app)
        d.prepare(app)
        d.transitions = True
        d.service(d.loader)
        d.fields = d.expected()
        d.image(app, source[0], meta)
        d.complete()
        d.test_size(size)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit('Supply a local original or Golden APK.')
    for path in sys.argv[1:]:
        run(Path(path))
