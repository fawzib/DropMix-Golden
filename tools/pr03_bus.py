"""Offline check of PR03 register framing, selector order and completion.

Run only the selected application routines. Model each boundary with private
test RAM. Never start a radio, drive a pin or emit firmware.
"""
from pathlib import Path
import struct
import sys

from pr03_play import AL, AH, Y, STACK, Replay, instructions, require, check_pr03

REG_WRITE, REG_READ, SELECT = 0x1bee, 0x1c03, 0x1c8e
PACK, UNPACK, REQUEST, FINISH = 0x1532, 0x14c2, 0x13f2, 0x1518
INIT, CONFIGURE = 0x19f2, 0x1a9d
BUS = ((INIT, 0x1b40), (REQUEST, 0x145a), (UNPACK, 0x1584), (REG_WRITE, 0x1c21), (SELECT, 0x1cb4))
PIN_SET, START = 0xf5ac, 0x3c86
VALUE = 0x480


class ReaderIO:
    """Bounded subset of the auxiliary controller for one register transfer.

    Only initialization and the ordinary two-octet handler are reachable.
    The external signals belong to the simulator, not a live board.
    """

    def __init__(self, program, response):
        self.code = program
        self.pc = 0
        self.a = self.c = 0
        self.data = bytearray(256)
        self.response = response
        self.sent = []
        self.pulses = []
        self.calls = []
        self.run(0x4c)
        require(program[self.pc:self.pc+2] == b"\x80\xfe" and self.data[0xa8] == 0x81,
                "I/O loop or interrupt mask changed")

    def fetch(self):
        require(0 <= self.pc < 0xda, "outside register handler")
        x = self.code[self.pc]
        self.pc += 1
        return x

    def branch(self, take):
        offset = self.fetch()
        if take:
            self.pc += (offset ^ 128)-128

    def set_bit(self, bit, value):
        require(bit in (0x85, 0x87, 0x88, 0x89, 0xa0, 0xa3), "unexpected I/O")
        r, mask = bit & 0xf8, 1 << (bit & 7)
        old = self.data[r]
        self.data[r] = (old & ~mask) | (mask if value else 0)
        if bit == 0x85 and value and not old & mask:
            require(self.data[0xa0] & 9 == 1, "reader selection")
            self.sent.append((self.data[0x80] >> 7) & 1)

    def run(self, until):
        m = self.data
        for _ in range(2048):
            if self.pc == until:
                return
            op = self.fetch()
            reg = op & 7
            if op == 0:
                continue
            if op == 0x02 or op == 0x12:
                dest = 256*self.fetch()+self.fetch()
                if op == 0x12:
                    require(dest == 0x83 and not self.calls, "non-register operation")
                    self.calls.append(self.pc)
                self.pc = dest
            elif op == 0x22:
                self.pc = self.calls.pop()
            elif op == 0x32:
                require(until == -1 and not self.calls, "unexpected interrupt return")
                return
            elif op == 0x75:
                address, value = self.fetch(), self.fetch()
                m[address] = value
                if address == 0x9e:
                    self.pulses.append(value)
            elif op == 0x74:
                self.a = self.fetch()
            elif op == 0x24:
                total = self.a+self.fetch()
                self.a, self.c = total & 255, total >> 8
            elif op in (0xb4,0xb5):
                value = self.fetch()
                if op == 0xb5:
                    value = m[value]
                self.c = int(self.a < value)
                self.branch(self.a != value)
            elif op == 0x80 or op == 0x60:
                self.branch(op == 0x80 or self.a == 0)
            elif op in (0xc2,0xd2,0x92):
                self.set_bit(self.fetch(), self.c if op == 0x92 else int(op == 0xd2))
            elif op == 0xa2:
                require(self.fetch() == 0x90 and 1 <= len(self.sent) <= 16, "input sample")
                self.c = (self.response >> (16-len(self.sent))) & 1
            elif op == 0x33:
                self.a, self.c = (self.a*2+self.c)&255, self.a >> 7
            elif 0x78 <= op <= 0x7f:
                m[reg] = self.fetch()
            elif 0x08 <= op <= 0x0f:
                m[reg] = (m[reg]+1)&255
            elif 0xd8 <= op <= 0xdf:
                m[reg] = (m[reg]-1)&255
                self.branch(m[reg] != 0)
            elif 0xf8 <= op <= 0xff:
                m[reg] = self.a
            elif 0xe8 <= op <= 0xef:
                self.a = m[reg]
            elif op == 0xe5:
                self.a = m[self.fetch()]
            elif op == 0xe4:
                self.a = 0
            elif op in (0xe6,0xe7):
                self.a = m[m[op&1]]
            elif op == 0xf6:
                m[m[0]] = self.a
            else:
                raise ValueError(f"unknown peripheral opcode {op:x}")
        raise ValueError("peripheral replay budget exhausted")

    def start(self, packed):
        self.data[0x40] = 2
        self.data[0x68:0x6a] = packed.to_bytes(2, "little")
        self.pc = 3
        self.run(0x7f)
        require(self.data[0x46:0x48] == bytes([1,0]) and self.pulses == [1,0],
                "missing completion")
        require(len(self.sent) == 16 and self.data[0xa0] & 9 == 9 and not self.data[0x80] & 32,
                "SPI length or release")
        actual = sum(bit << (15-i) for i,bit in enumerate(self.sent))
        require(actual == int.from_bytes(packed.to_bytes(2, "little"),"big"), "serial order")
        return int.from_bytes(self.data[0x50:0x52], "little")

    def acknowledge(self, word):
        self.data[0x46:0x48] = word.to_bytes(2, "little")
        self.run(-1)


class PeripheralReplay(Replay):
    def __init__(self, apk):
        self.mem = [0]*65536
        self.visited = set()
        self.mem[Y] = STACK

        def code(region, data):
            base = region.start-0x2000
            self.ops = instructions(data, base, BUS)
            # The startup call passes the embedded program's length word.
            start = instructions(data, base, ((0x13e2, 0x13e6),))
            require(start[0x13e2][1:4] == (0x14, AL, 0x1d9)
                    and start[0x13e4][4] == 0x3c95, "unexpected auxiliary program reference")
            pos = (0x1d9-base)*2
            size = struct.unpack_from(">H", data, pos)[0]
            require(size == 534, "unexpected peripheral program size")
            self.aux = struct.pack("<267H", *struct.unpack_from(">267H", data, pos+2))

        def tables(region, data):
            self.tx, self.rx = struct.unpack_from(">2H", data, (0x64e4-region.start)*2)
            self.mem[0x64e4:0x64e6] = [self.tx, self.rx]

        def reader(words):
            self.done = words[0]
            self.pins = words[1:]
            self.mem[0x6f7c:0x6f82] = words

        check_pr03.verify(apk, observe=code, constants=tables, reader=reader)
        require((self.tx, self.rx, self.done) == (0xe834, 0xe828, 0xe823), "unexpected buffer map")
        require(self.pins == tuple(range(21,26)), "selector table changed")
        self.pin_calls = []
        self.packed = []
        self.initializing = False
        self.registers = {}
        self.events = []

    def call(self, target):
        m = self.mem
        if self.initializing and target in (0x1ba2, 0x1bdc):
            return  # native reset pins and delays
        if self.initializing and target in (0x1a5b, CONFIGURE, 0x1a48, 0x1a36, 0x1a71,
                                            0x1a8c, REG_WRITE, REG_READ):
            self.run(target)
            if target in (REG_WRITE, REG_READ):
                self.io.acknowledge(m[self.done])
            return
        if target in (0x3c33, 0x3c2f):
            return  # peripheral controls outside the model
        if target in (REQUEST, 0x143b, 0x1507, FINISH, PACK, UNPACK):
            self.run(target)
        elif target == PIN_SET:
            self.pin_calls.append((m[AL],m[AH]))
        elif target == START:
            require(m[0xe820] == 2 and m[self.tx+11] == 0, "unexpected register transaction")
            require(m[0x6e12] == 1 and m[self.done] == 0, "missing ownership")
            self.packed.append(m[self.tx])
            if self.initializing:
                addr, value = m[self.tx] & 255, m[self.tx] >> 8
                reg = addr >> 1
                if addr & 1:
                    require(value == 255, "unexpected read filler")
                    self.response = self.registers.get(reg, 0)
                else:
                    self.events.append((reg, value))
                    self.registers[reg] = value
                    self.response = 0
            if self.complete:
                self.io = ReaderIO(self.aux, 0x5a00 | self.response)
                m[self.rx] = self.io.start(m[self.tx])
                m[self.done] = self.io.data[0x46]
        else:
            raise ValueError("unexpected call in peripheral replay")

    def startup(self, version):
        """Observe initialization in isolated RAM, without configuring a reader."""
        self.initializing = self.complete = True
        self.registers = {0x7f: version}
        self.events.clear()
        self.run(INIT)
        self.initializing = False
        require(self.mem[Y] == STACK, "startup stack balance")
        if version != 0x18:
            require(self.mem[AL] != 0 and not self.events, "unexpected version accepted")
            return
        require(self.mem[AL] == 0 and CONFIGURE in self.visited, "startup failed")
        # Observe only selectors on the FIFO immediately before LoadProtocol.
        loads = [n for n, event in enumerate(self.events) if event == (0, 13)]
        require(len(loads) == 1 and loads[0] >= 2, "protocol selection count")
        end = loads[0]
        require(self.events[end-2:end] == [(5, 7), (5, 7)], "unexpected protocol pair")

    def select(self, slot):
        self.pin_calls.clear()
        self.mem[AL] = slot
        self.run(SELECT)
        expected = [(pin,0) for pin in self.pins]
        if slot < len(self.pins):
            expected.append((self.pins[slot],1))
        require(self.pin_calls == expected and self.mem[Y] == STACK, "selector order")

    def transfer(self, reg, write, value, complete=True, busy=False):
        m = self.mem
        self.packed.clear()
        self.complete = complete
        self.response = value if not write else 0xff
        m[0x6e12] = int(busy)
        m[AL],m[AH] = reg,VALUE
        m[VALUE-1:VALUE+2] = [0xaaaa, value if write else 0x1357, 0xbbbb]
        self.run(REG_WRITE if write else REG_READ)
        require(m[Y] == STACK and m[VALUE-1] == 0xaaaa and m[VALUE+1] == 0xbbbb, "buffer bounds")
        if busy:
            require(not self.packed and not m[AL] and m[0x6e12] == 1, "busy transaction")
            require(m[VALUE] == (value if write else 0x1357), "busy output")
            return
        expected = reg*2 + (0 if write else 1) + ((value if write else 255) << 8)
        require(self.packed == [expected], "packed register differs")
        require(m[AL] == 1 and m[VALUE] == value, "register result")
        require(not m[0x6e12] and not m[self.done], "incomplete transfer")
        self.io.acknowledge(m[self.done])
        return expected


def replay_cycle(replay, cycle):
    """Replay the bus calls for one synthetic write, disconnect and rediscovery.

    Each PR03 call uses the simulated completion boundary. Reconstruct the
    simulated sticker separately, without asking the C writer for its result.
    """
    require(0 < cycle.stat().st_size <= 65536 and cycle.stat().st_size % 2 == 0,
            "unexpected reader cycle size")
    memory = bytearray(52)
    memory[:7] = bytes([0xe1, 0x40, 31, 1, 3, 0, 0xfe])
    selector = 7
    windows, frames, updates = [], [], []
    tx, rx = bytearray(), bytearray()
    pending = None
    uid = bytes([1,2,3,4,5,6,2,0xe0])
    snapshot, baseline = [], []
    expected = [*range(0x28,0x3a), 0x48, *range(0x4a,0x60)]
    trace = cycle.read_bytes()
    last_window = None
    for index,(addr, value) in enumerate(struct.iter_unpack("BB",trace)):
        reg, read = divmod(addr, 2)
        replay.transfer(reg, not read, value)
        if read:
            if reg == 5:
                require(pending is not None, "unstaged FIFO read")
                rx.append(value)
            if selector == 7 and reg >= 0x28:
                snapshot.append((reg,value))
                if len(windows)==16 and snapshot==baseline:
                    # End of the verification readback. Preserve the subsequent
                    # discovery transfers for the selected-antenna test.
                    last_window = trace[2*(index+1):]
            continue
        if reg == 5:
            require(pending is None, "overlapping frame")
            tx.append(value)
        elif reg == 0 and value == 13:
            require(pending is None and tx == bytes([7-selector]*2), "unbalanced protocol change")
            if selector == 7:
                if not baseline:
                    require([a for a,b in snapshot] == expected, "incomplete native snapshot")
                    baseline = snapshot.copy()
                else:
                    require(snapshot == baseline*2, "readback or new native snapshot changed")
            else:
                require(frames, "empty reader window")
                windows.append(frames)
                frames = []
                snapshot.clear()
            selector = tx[0]
            tx.clear()
        elif reg == 0 and value == 7:
            require(selector == 0 and pending is None and len(tx) >= 3, "unexpected frame start")
            pending = bytes(tx)
            tx.clear()
        elif reg == 0 and value == 0:
            require(pending is not None and rx and not rx[0], "incomplete frame")
            op = pending[1]
            frames.append(op)
            if op == 1:
                require(pending == bytes([0x26,1,0]) and rx == bytes([0,49])+uid, "inventory changed")
            else:
                require(pending[2:10] == uid, "non-synthetic identity")
                if op == 0x2b:
                    require(pending==bytes([0x22,0x2b])+uid and rx==bytes([0,15])+uid+bytes([49,0,63,3,1]),
                            "unexpected system information")
                elif op in (0x20,0x21):
                    block = pending[10]
                    start = 4*block
                    if op == 0x21:
                        require(1 <= block <= 12 and len(pending) == 15 and len(rx) == 1,
                                "invalid write")
                        updates.append(block)
                        memory[start:start+4] = pending[11:]
                    else:
                        require(block <= 12 and len(rx) == 6 and rx[2:] == memory[start:start+4],
                                "unexpected tag readback")
                else:
                    raise ValueError("unexpected tag operation")
            pending = None
            rx.clear()
        else:
            require((reg,value) in ((2,0x94),(6,0x5f),(6,16)), "unexpected register write")
    require(not pending and not tx and not rx and selector == 7 and not frames,
            "unfinished reader cycle")
    require(snapshot == baseline, "missing final native readback")
    require(last_window, "missing final window")
    require(updates == [*range(1,13),1] and memory[5] == 45, "unexpected write order")
    # A fresh inventory and system reply precede each snapshot and
    # every addressed write, including those in a snapshot window.
    read = [1,0x2b]+[0x20]*13
    write = [1,0x2b,0x21]
    expected_windows = [read,read,read+write,read+write]+[write]*10+[read+write,read,read+[1]]
    require(windows==expected_windows, "unexpected live target checks, write order or rediscovery")
    print("PR03 reader cycle replayed", len(trace)//2, "register operations in", len(windows),
          "windows with", sum(map(len,windows)), "frames and", len(updates), "simulated writes.")
    return last_window,bytes(memory),dict(baseline)


def check_peripheral(apk, pairs=None, cycle=None):
    replay = PeripheralReplay(apk)
    replay.startup(0x1a)
    replay.startup(0x18)
    print("PR03 simulated startup selected 07/07 on version 18h and declined 1Ah.")
    for slot in range(6):
        replay.select(slot)
    for writing in (False,True):
        replay.transfer(5,writing,0x3c,busy=True)
        for reg in range(0x40):
            for value in (0,1,0x55,0x80,0xff):
                replay.transfer(reg,writing,value)
    require(all(pc in replay.visited for pc in (PACK,UNPACK,REQUEST,FINISH)), "peripheral coverage")
    if pairs is not None:
        trace = pairs.read_bytes()
        require(len(trace) == 65536 and set(trace) == {0, 1}, "unexpected register trace")
        require(trace[0x0b00:0x0c00].count(1) == 256 and trace[0x0a00:0x0b00].count(1) == 256,
                "missing FIFO data values")
        for entry, present in enumerate(trace):
            if present:
                addr, value = divmod(entry, 256)
                replay.transfer(addr >> 1, not (addr & 1), value)
        print("Matched", sum(trace), "distinct controller pairs through both PR03 processors.")
    if cycle is not None:
        replay_cycle(replay, cycle)
    try:
        replay.transfer(5,False,0,complete=False)
    except ValueError as exc:
        require(str(exc) == "game path exceeded its execution budget", "unexpected failure")
        require(0x151b in replay.visited,
                "wait loop not reached")
        require(len(replay.packed) == 1 and replay.mem[VALUE] == 0x1357, "no completion")
    else:
        raise ValueError("missing completion returned unexpectedly")
    print("PR03 reader replay passed 640 register cases, busy and six selector inputs.")
    print("With no simulated completion the stock wait reached the replay limit.")


if __name__ == "__main__":
    if len(sys.argv) not in (2,3,4):
        sys.exit("Supply the stock APK for a read-only peripheral replay")
    check_peripheral(*map(Path, sys.argv[1:]))
