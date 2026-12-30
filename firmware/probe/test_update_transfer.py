"""Exercise the stock Android PR03 transfer on simulated Android and loader callbacks.

The CLI uses only verified PR03 from an existing APK. The offline XAP test can
also supply its checked SDK records in memory. Operations stop at managed
calls. No device I/O, loader execution or exported image.
"""
from hashlib import sha256
from pathlib import Path
from struct import pack, unpack_from
import sys
from zipfile import ZipFile

from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_X0
from test_preflight import METADATA
from test_update_reconnect import Reconnect, REFS, check, setup
from test_update_image import StockImage


TRANSFER_REFS = REFS + (
    0x2c10e58, 0x2c0eb18, 0x2bce760, 0x2bac9a0, 0x2be8238, 0x2ba0c08,
    0x2ba04d0, 0x2bfa080, 0x2beb4c8, 0x2c093b0, 0x2ba2288, 0x2bbaab8,
    0x2c22060, 0x2bf6620, 0x2bc2fb8, 0x2c242c8, 0x2c296a0, 0x2bfd980, 0x2c2e588,
)
# Configuration store locations in the verified PR03 file, in words relative
# to its configuration section. Use packaged defaults as the simulated peer.
CONFIG = ((1, 1, 3), (2, 4, 1), (17, 30, 8), (18, 38, 8))
START = 0x36


class Transfer(Reconnect, StockImage):
    REGISTERED = set(range(1, 17))
    AWAKE_END = 0x1a796e4
    WRITE = 0x1c9b2e8

    def prepare(self, app):
        super().prepare(app)
        self.io = None
        self.finished = []
        self.put(app[1][0x2c07410], 0x3081000)
        self.put(0x30810a0, 0x3081200)
        self.put(0x3081200, self.IMAGE)
        self.data = app[3][app[1][0x2bc5208]]
        self.config = app[3][app[1][0x2bed820]]
        check((self.data, self.config) == tuple(
            '0000'+field+self.loader[8:] for field in ('1014','1017')), 'unexpected data fields')
        # Managed constructors, preferred connection priority and enumerator disposal.
        for fun in (0x8b5568, 0x2064908, 0x2073d90, 0x205a548, 0x2068058, 0x207ae48,
                    0x205bad4, 0x16f0400, 0xaae85c):
            self.stub[fun] = lambda *_: 0
        self.stub.update({
            0xbb21a8: self.bind,
            0xe35408: self.enumerate_config,
            0xaae874: self.move_next,
            0xaae940: lambda *_: self.current,
            0x11a3414: lambda *_: 0,
            0x11a2800: lambda *_: self.finished.append((self.word(24), self.io)),
        })

    def enumerate_config(self, seq, *_):
        self.items = iter(self.lists[seq])

    def move_next(self, *_):
        self.current = next(self.items, 0)
        return bool(self.current)

    def array(self, data, width=1):
        # The stock parser supplies 64-byte heap slots. Reserve contiguous
        # space for real arrays, including the 32-byte IL2CPP array header.
        obj = next(self.heap)
        for _ in range((31 + len(data)) // 64):
            next(self.heap)
        self.put(obj, 0x3080000)
        self.put(obj+24, len(data)//width)
        self.u.mem_write(obj+32, bytes(data))
        return obj

    def image(self, app, source, meta, *, linked_words=None):
        self.parse(app, source)
        # RuntimeHelpers.InitializeArray in the verified FirmwareImage class.
        # Field reference 110 resolves to field 21600, a 256-element ushort array.
        check(unpack_from('<II', meta, 11099012 + 110*8) == (23703, 5) and
              unpack_from('<I', meta, 8916804+48)[0] + 5 == 21600, 'static field changed')
        def initialize(_, array, field):
            check(self.get(array+24) == 256, 'unexpected static array')
            self.u.mem_write(array+32, meta[6694536+82284:6694536+82284+512])
        self.stub[0x8d5a64] = initialize
        self.stub[0xef0d40] = lambda _, n, unused: self.array(bytes(2*n), 2)
        self.run(0x1a57018)
        self.stub[0xef0d40] = lambda _, n, unused: self.array(bytes(n))
        self.stub[0xe20018] = lambda seq, *_: self.array(self.lists[seq])
        if linked_words is None:
            self.original = b''.join(pack('<H', int(line.split()[1], 16)) for line in source.splitlines()[1:])
            check(len(self.original) == 38176, 'stock length')
        else:
            # The XAP test independently checked these words against all
            # six linked sections. Android still parses the SDK text itself.
            self.original = pack(f'<{len(linked_words)}H', *linked_words)
            # A same-size reconstructed control must exactly match stock, in
            # Android transfer byte order. Keep larger experiments separate.
            control = (len(self.original) == 38176 and sha256(self.original).hexdigest() ==
                       '710eed051e7cef219bea16a089b33a377326d6018e57ba8a7a84c2b9ba0cdb45')
            check((control or 38176 < len(self.original) <= 48640) and len(self.original) % 20 and
                  self.run(0x1a56df0, self.IMAGE) == len(self.original), 'linked length')
            check(all(self.get(p+16) & 0xffffffff == 2*i
                      for i, p in enumerate(self.lists[self.WORDS])), 'linked record offset')
        check(self.snapshot() == self.original, 'parser changed the application')

    def snapshot(self):
        return b''.join(self.u.mem_read(p+20, 2) for p in self.lists[self.WORDS])

    def hook(self, u, pc, size, data):
        if getattr(self, 'transitions', False):
            def reg(index):
                return u.reg_read(UC_ARM64_REG_X0+index)
            if pc == self.SWITCH and 12 <= reg(1) <= 15:
                check(reg(0)==self.UPDATER and (self.requests[-1],reg(1)) in
                      ((10,12),(12,13),(13,14),(14,15)), 'unexpected transfer transition')
                self.requests.append(reg(1))
                return
            # Let the app run both registered handlers and its own image
            # delegates. Only the managed Invoke dispatch is supplied here.
            if pc == 0xbb21b8 or (pc == self.ACTION and self.requests[-1] in (12,13,14,15)):
                owner, action = self.bindings[reg(0)]
                if pc == self.ACTION:
                    check(owner == self.UPDATER and reg(0) in self.pairs[self.states[self.requests[-1]]],
                          'unexpected transfer handler')
                else:
                    check(action in (0x1a5e0a0, 0x1a618f8), 'unexpected image delegate')
                u.reg_write(UC_ARM64_REG_X0, owner)
                u.reg_write(UC_ARM64_REG_PC, action)
                return
            if pc == self.WRITE or (pc == self.READ and self.word(24)==12):
                check(not self.io and reg(1) == self.PEER, 'transfer peer')
                service, field = self.text[reg(2)], self.text[reg(3)]
                if self.word(24) == 7:
                    check((service, field) == self.application, 'wrong application service')
                else:
                    check(service == self.loader and field in self.fields, 'undiscovered loader field')
                if pc == self.WRITE:
                    check(reg(6)==1 and reg(5)==self.get(reg(4)+24) and 0<reg(5)<=20, 'write length')
                    value = bytes(u.mem_read(reg(4)+32,reg(5)))
                    self.io = (field, value, self.bindings[reg(7)])
                else:
                    self.io = (field, None, self.bindings[reg(4)])
                u.reg_write(UC_ARM64_REG_X0, 0)
                u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))
                return
        super().hook(u,pc,size,data)

    peer = None

    def read_check(self,ota,state,target,expected,entry,value):
        if self.peer is not None:
            value=self.peer.read_setting(target.value)
        return super().read_check(ota,state,target,expected,entry,value)

    def observed_close(self):
        if self.peer is not None:
            self.peer.finish_setting()
            self.peer=None
        super().observed_close()

    def selection_callback(self):
        # Preflight reached the application selector. Run the helper with
        # the exact argument registers observed at that boundary.
        expected = super().selection_callback()
        args = [self.u.reg_read(UC_ARM64_REG_X0+i) for i in range(5)]
        self.application = (self.text[args[1]].lower(), self.text[args[2]].lower())
        self.run(0x1a7702c, *args)
        check(self.io == (self.application[1], b'\0', expected), 'unexpected selection')
        if self.peer is not None:
            self.peer.select_setting(self.io[1])
        self.io = None
        return expected

    def ack(self, field, value, expected):
        check(self.io and self.io[:2]==(field, value), 'unexpected write')
        owner, callback = self.io[2]
        check(callback==expected, 'unexpected completion')
        self.io = None
        self.run(callback,owner,self.PEER)

    def supply(self, data):
        check(self.io and self.io[:2]==(self.data,None), 'missing config read')
        wrapper, callback = self.io[2]
        self.io = None
        array = self.array(data)
        self.run(callback, wrapper, self.PEER, array, stop=0x1fdc778)
        owner, reply = self.bindings[self.u.reg_read(UC_ARM64_REG_X0)]
        check((owner,reply)==(self.UPDATER,0x1a7f160) and self.u.reg_read(UC_ARM64_REG_X0+1)==array,
              'unexpected config reply')
        self.run(reply, owner, array)

    def send_config(self):
        self.decision(1)
        for number, offset, words in CONFIG:
            self.ack(self.config, bytes([number]), 0x20624dc)
            self.now += 0.375
            self.tick()
            pos = START + 2*offset
            self.supply(self.original[pos:pos+2*words])
        # The next Update runs MergeCSKeys plus both native image delegates.
        self.run(0x1a79d20, self.UPDATER, limit=50000)
        check(self.word(24)==13 and self.get(self.IMAGE+48)&1, 'merge missing')
        check(self.snapshot() == self.original, 'packaged configuration did not round-trip')
        self.ack(self.field, b'\2',0x2068e24)

    def transfer(self, outcome):
        self.send_config()
        check(self.word(24) == 14 and self.word(0x40) == 0, 'expected data phase')
        count = (len(self.original)+19)//20
        check(self.run(0x1a562c8, self.IMAGE) == count, 'unexpected Android packet count')
        received = bytearray()
        for index in range(count):
            offset = 20*index
            chunk = self.original[offset:offset+20]
            check(self.io and self.io[:2] == (self.data, chunk) and self.word(0x40) == index
                  and not self.finished, f'wrong data, progress or display at chunk {index}')
            if index == 0 and outcome == 'silent':
                self.now += 2
                self.tick()
                check(self.requests[-1] == 14 and not self.finished, 'premature timeout')
                self.now += 0.125
                self.tick()
                check(self.requests[-1] == 16 and not self.finished and not self.word(0x40),
                      'missing first completion did not fail')
                return
            if (index == count-1 and outcome == 'lost') or (index == count//2 and outcome == 'interrupted'):
                self.dispatch(3)
                check(self.requests[-1] == 16 and not self.finished and not self.get(self.UPDATER+72)
                      and self.word(0x40) == index, 'disconnect during transfer did not stop at this chunk')
                return
            # Reassemble the managed adapter's requests, not the source slices.
            received.extend(self.io[1])
            self.ack(self.data, chunk, 0x207aa3c)

        check(received == self.original and self.word(0x40) == count and self.word(24) == 15,
              'incomplete application or missing terminal state')
        check(self.io and self.io[:2] == (self.field, b'\4') and self.finished == [(15, self.io)],
              'DisplayFinished did not coincide with an outstanding final control write')
        if outcome == 'no-final':
            closes = []
            self.stub[self.DISCONNECT] = lambda _, peer, cb: closes.append((peer, self.bindings[cb]))
            self.now += 5
            self.tick()
            check(not closes, 'early disconnect request')
            self.now += 0.125
            self.tick()
            check(closes == [(self.PEER, (0, 0x1a7ebd8))] and self.requests[-1] == 15
                  and self.finished == [(15, self.io)], 'unexpected missing-final handling')
        else:
            check(outcome == 'normal', 'unknown test')
            self.ack(self.field, b'\4', 0x1a7c2f8)
            check(self.io is None and self.requests[-1] == 15, 'extra operation after final control')
        return bytes(received)

    def repeat_after_no_final(self):
        # Simulate the loader coming back after the finished display. Drop
        # only the abandoned request and display history in the mock adapter.
        # Keep the same managed objects, image, offsets and callbacks.
        self.observed_close()
        check(self.ready() == (0, 0) and self.word(24) == 15 and
              self.io and self.finished == [(15, self.io)], 'unexpected disconnect')
        self.io = None
        self.finished.clear()
        check(self.offer('Dropmix OTA'), 'returning loader ignored')
        self.dispatch(0)
        check(self.word(24) == 1 and self.ready() == (0, 0), 'loader state not cleared')
        self.service(self.loader)
        check(self.expected() == self.fields and len(self.fields) == 6, 'stale loader list')
        for field in reversed(self.fields):
            self.characteristic(self.loader, field)
        self.tick()
        check(self.requests[-2:] == [1, 10] and self.reads == [0.0, self.now] and
              self.word(0x40) == 1909 and self.ready() == (0, 1), 'missing second status read')
        # State 14 must reset progress to zero and send every byte again.
        self.transfer('normal')
        check(self.requests == [1, 10, 12, 13, 14, 15]*2 and
              self.steps == [('priority', self.PEER, 1), 'display', ('priority', self.PEER, 0)]*2
              and not hasattr(self, 'application'), 'unexpected second transfer')

    def rediscover(self, profile):
        # A separate simulated advertisement represents a returning stock
        # application. Neither the display nor this event proves installation.
        self.observed_close()
        check(self.ready() == (0, 0) and self.requests[-1] == 15, 'stale loader service')
        check(self.offer('DropMix'), 'game advertisement ignored')
        self.dispatch(0)
        check(self.word(24) == 1 and self.ready() == (0, 0), 'stale game state')
        for service in profile:
            self.service(service.uuid)
            for field in service.fields:
                self.characteristic(service.uuid, field.uuid)
        check(self.ready() == (1, 0) and not self.lists[self.GAME_LIST], 'missing stock profile')


def replay_application(path, *, sdk_text=None, linked_words=None, peer=None):
    """Exercise one in-memory test direction. The APK on disk never changes.

    A connected stock game is the starting profile for an experimental link.
    A fresh connection with the extension starts the stock restoration test.
    Discovery, the working loader, its configuration and all replies are fixtures.
    """
    stock = []
    app, profile, connection = setup(path, Transfer, TRANSFER_REFS, stock_text=stock)
    restoring = linked_words is None
    check(restoring == (sdk_text is None), 'incomplete linked input')
    check(restoring or peer is None, 'linked peer is only for returning to PR03')
    d = connection(restoring if peer is None else peer.extended)
    d.peer = peer
    with ZipFile(path) as apk:
        d.image(app, stock[0] if restoring else sdk_text, apk.read(METADATA),
                linked_words=linked_words)
    d.begin(profile[-1])
    check(d.peer is None, 'no confirmed handoff before loader discovery')
    d.reopened()
    d.complete()
    received = d.transfer('normal')
    if restoring or len(received) == 38176:
        d.rediscover(profile)
    print('Simulated Settings', 'restore' if restoring else 'linked application',
          len(received), 'bytes,', d.word(0x40), 'data completions.', flush=True)
    return received


def run(path):
    source = []
    app, profile, connection = setup(path, Transfer, TRANSFER_REFS, stock_text=source)
    with ZipFile(path) as apk:
        meta = apk.read(METADATA)
    for mode, outcome in (('stock', 'normal'), ('extended', 'normal'), ('idle', 'no-final'),
                          ('extended', 'silent'), ('extended', 'lost'),
                          ('extended', 'interrupted'), ('idle', 'normal')):
        if mode == 'idle':
            # A fresh app instance after interruption, with only an advertised
            # loader. This supplies the advertisement, never a game service,
            # a previous image offset or an application selection.
            d = Transfer(app, name="Dropmix OTA")
            d.prepare(app)
            d.transitions = True
            d.service(d.loader)
            d.fields = d.expected()
        else:
            d = connection(mode == 'extended')
        d.image(app, source[0], meta)
        if mode != 'idle':
            d.begin(profile[-1])
            d.reopened()
        d.complete()
        if mode == 'idle':
            check(d.requests == [1, 10] and len(d.lists[d.GAME_LIST]) == 7 and
                  d.ready() == (0, 1) and d.steps == [('priority', d.PEER, 1), 'display']
                  and not hasattr(d, 'application'),
                  'fresh loader access required game startup or Settings')
        d.transfer(outcome)
        if mode == 'idle':
            check(d.requests == [1, 10, 12, 13, 14, 15] and not hasattr(d, 'application') and
                  len(d.lists[d.GAME_LIST]) == 7, 'unexpected game dependency during recovery')
        if outcome == 'no-final':
            d.repeat_after_no_final()
            print(path.name, 'returning loader repeated all data from offset zero.')
        if outcome in ('normal', 'no-final'):
            d.rediscover(profile)
        print(path.name, mode, outcome, 'passed. Data completions:', d.word(0x40))
    print('Android calls only. Synthetic radio replies and service discovery. No installation.')


if __name__ == '__main__':
    if len(sys.argv) < 2:
        sys.exit('Supply the path of an existing original or Golden APK.')
    for path in sys.argv[1:]:
        run(Path(path))
