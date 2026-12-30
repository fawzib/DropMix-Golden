"""Read-only, bounded replay of the game data path in the Settings PR03 file.

Only the verified PR03 build is supported. Hardware, timing, RF discovery,
order and the surrounding Bluetooth transport are outside this model.
All RAM values are synthetic. No target access or image output.
"""
from pathlib import Path
import struct
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "firmware/probe"))
import check_pr03

# Program word ranges for input unpacking, slot selection, accepted-record copy,
# count publication, A5, A4 and A3 formatting. No caller-supplied code.
UNPACK, SLOTS, COPY, COUNT = 0x145a, 0x15a4, 0x1711, 0x177d
PRINTS, DETAILS, SUMMARY = 0x2148, 0x22c6, 0x2501
RANGES = ((UNPACK, 0x14c2), (SLOTS, 0x1643), (COPY, 0x172f), (COUNT, 0x1784),
          (PRINTS, 0x226a), (0x2288, 0x23c9), (SUMMARY, 0x25c2), (0x25cd, 0x2631))
AH, AL, X, Y = 0xffe0, 0xffe1, 0xffe3, 0xffe4
# Synthetic allocation for request, its slots, output descriptor and stack.
REQ, BOARD, DESC, STACK = 0x400, 0x800, 0x1200, 0x1600
WORDS = 10 + 5 * 350


def require(value, message):
    if not value:
        raise ValueError(message)


def instructions(data, base, ranges=RANGES):
    """Small subset of the XAP2+ ISA used in these exact ranges."""
    decoded = {}
    for begin, end in ranges:
        require(base <= begin < end <= base+len(data)//2, "code range outside section")
        p = begin
        while p < end:
            first = p
            imm = 0
            logical = False
            while True:
                require(p < end and p-first < 3, "unexpected prefix")
                high, op = struct.unpack_from(">bB", data, (p-base)*2)
                p += 1
                if op == 9 and high == 0:
                    logical = True
                    continue
                imm = imm*256 + high
                if op or not high:
                    break
            if logical:
                require(op in (0x90, 0x91, 0x94, 0x97, 0xa4, 0xa5, 0xa7), "unexpected modifier")
                if op in (0x90,0x91,0x94,0x97):
                    op |= 0x100  # keep unsigned multiply and divide distinct
            r = (AH, AL, X, Y)[(op >> 2) & 3]
            decoded[first] = (p, op, r, imm & 0xffff, p-1+imm, high)
    return decoded


def ram_code(memory, expected):
    """Decode the linked word ranges again at their XAP RAM addresses.

    Preserve the test's limited instruction coverage. A missing prefix, gap
    or changed target must fail here, before dispatching to a cached routine.
    """
    spans = []
    for pc in sorted(expected):
        end = expected[pc][0]
        require(pc < end and (not spans or spans[-1][1] <= pc),
                "overlapping instruction ranges")
        if spans and spans[-1][1] == pc:
            spans[-1] = spans[-1][0], end
        else:
            spans.append((pc, end))
    loaded = {}
    for pc, end in spans:
        words = memory[pc+0x2000:end+0x2000]
        raw = struct.pack(f">{end-pc}H", *words)
        loaded.update(instructions(raw, pc, [(pc, end)]))
    require(loaded == expected, "loaded XAP instructions disagree with link")
    return loaded


class Replay:
    def __init__(self, apk):
        self.mem = [0]*65536

        def code(region, data):
            self.ops = instructions(data, region.start-0x2000)

        def tables(region, data):
            self.mem[0x64e5] = struct.unpack_from(">H", data, (0x64e5-region.start)*2)[0]
            for table in (0x64e6, 0x650b, 0x6510, 0x651a):
                self.mem[table:table+5] = struct.unpack_from(">5H", data, (table-region.start)*2)

        check_pr03.verify(apk, observe=code, constants=tables)
        self.mem[REQ+3] = BOARD
        self.mem[REQ+11] = DESC
        self.mem[Y] = STACK
        self.mem[BOARD-1] = self.mem[BOARD+WORDS] = 0xcafe
        self.visited = set()

    def check_unpack(self):
        """Check the peripheral byte order separately using a counting pattern.

        No real transfers or decisions about original card validity are modeled.
        The game test starts after recognition with its own synthetic records.
        """
        m = self.mem
        src, dst = m[0x64e5], 0x6cf8
        require(src == 0xe828, "unexpected peripheral buffer")
        for pattern in (bytes(range(16)), bytes(range(255, 239, -1))):
            m[src:src+8] = struct.unpack("<8H", pattern)
            m[dst-1:dst+16] = [0xcafe]*17
            m[AL], m[AH] = dst, 13
            self.run(UNPACK)
            require(m[Y] == STACK and m[dst-1:dst+16] == [0xcafe, *pattern[1:], 0xcafe],
                    "peripheral byte order or bounds")
            require(m[dst+2:dst+12] == list(pattern[3:13]), "entry slice")
        m[dst:dst+15] = [0]*15

    def run(self, pc, until=None, *, budget=None):
        m = self.mem
        relation = m[AL]
        carry_from = borrow_from = None
        # The stock reader's counted delay has eight NOPs per iteration.
        # Keep the separate, lower limit for the completion wait.
        if budget is None:
            budget = 40000 if pc == 0x1bdc else 20000
        for _ in range(budget):
            if pc == until:
                return
            self.visited.add(pc)
            pos = pc
            pc, op, r, n, target, high = self.ops[pc]
            if op == 0 and n == 0 and (pos in (0x151b,0x3c8d) or 0x1bdf <= pos <= 0x1be6):
                continue
            if op == 0x0b:
                m[Y] -= n
            elif op == 0x0f:
                m[Y] += n
                return
            elif op==0xe2 and n==0 and pos in getattr(self,"leaf_returns",()):
                return  # BRA 0,X only at a verified leaf in a local test link
            elif op==0xe3 and n==0xfffe and pos in getattr(self,"stack_returns",()):
                return  # BRA @(-2,Y) after restoring a split application frame
            elif op==9 and high==-3 and hasattr(self,"copy_struct"):
                # BC2, only for known compiler-generated structure copies.
                self.copy_struct(m[X],m[AH],m[AL])
            elif op == 9 and high == -2:
                pc += m[X]  # BRXL uses the offset in the stock switch table
            elif op == 0x9c:
                self.call(target)
                relation = m[AL]
            elif op in (0x9d, 0x9f):
                # Only a bounded target test implements indirect calls.
                addr = (n + (m[Y] if op == 0x9f else 0)) & 0xffff
                self.indirect(m[addr])
                relation = m[AL]
            elif op in (0xe0, 0xe8, 0xec, 0xf0, 0xf4, 0xf8, 0xfc, 0x2c):
                if (op == 0xe0 or op == 0xe8 and not relation & 0x8000
                        or op == 0xec and relation & 0x8000 or op == 0xf0 and relation != 0 or op == 0xf4 and relation == 0
                        or op == 0xf8 and relation >= 0 or op == 0xfc and relation < 0
                        or op == 0x2c and relation <= 0):
                    pc = target
            else:
                mode = op & 3
                addr = (n + (m[X] if mode == 2 else m[Y] if mode == 3 else 0)) & 0xffff
                val = m[addr] if mode else n
                group = op & 0xf0
                if group == 0x10:
                    m[r] = val
                elif group == 0x20 and mode:
                    # XAP GCC 4.3.4 xap.md, *movqi: both LD and ST set
                    # N/Z. A branch after saving AH tests that value, even
                    # if AL (e.g. the NFC-V mode argument) is zero.
                    relation = m[addr] = m[r]
                elif group == 0x30:
                    carry = (m[r]+val)>>16
                    carry_from = pc
                    m[r] = (m[r]+val) & 0xffff
                elif group==0x40 and r==AH and carry_from==pos:
                    m[AH] = (m[AH]+val+carry) & 0xffff
                    relation = m[AH]
                elif group == 0x50:
                    borrow = int(m[r]<val)
                    borrow_from = pc if r==AL else None
                    m[r] = (m[r]-val) & 0xffff
                elif group==0x60 and r==AH and borrow_from==pos:
                    m[AH] = (m[AH]-val-borrow) & 0xffff
                    relation = m[AH]
                elif op in (0x90,0x92,0x190,0x191):
                    # The status encoder uses a signed X-indexed multiplier.
                    # Both signs have the same low product word.
                    def signed(word):
                        return word-65536 if word & 0x8000 else word
                    product = m[AL]*val if op>=0x190 else signed(m[AL])*signed(val)
                    m[AH],m[AL] = (product>>16)&0xffff,product&0xffff
                    relation = m[AL]
                elif op in (0x194,0x197):
                    require(val and m[AH]<val, "invalid unsigned division")
                    m[AL],m[AH] = divmod(m[AH]*65536+m[AL],val)
                    relation = m[AL]
                elif group == 0x80:
                    relation = m[r]-val
                elif op in (0x99, 0x9a, 0x9b):  # TST direct, X-indexed or Y-indexed
                    relation = val
                elif op in (0xa0, 0xa1, 0xa3, 0xa4, 0xa5, 0xa7):
                    wide = m[AH]*65536 + m[AL]
                    wide = wide >> val if op in (0xa4, 0xa5, 0xa7) else wide << val
                    m[AH], m[AL] = (wide>>16)&0xffff, wide&0xffff
                    relation = m[AL]
                elif group == 0xb0:
                    m[r] |= val
                elif group == 0xc0:
                    m[r] &= val
                elif group == 0xd0:
                    m[r] ^= val
                else:
                    raise ValueError(f"unsupported game instruction at {pos:x}")
                if group in (0x10, 0x30, 0x50, 0xb0, 0xc0, 0xd0):
                    relation = m[r]
        raise ValueError("game path exceeded its execution budget")

    def indirect(self, target):
        raise ValueError("unexpected indirect call in game replay")

    def call(self, target):
        m = self.mem
        if target in (0x2288, 0x25cd):
            self.run(target)
        elif target == 0x1c8e:
            self.antenna = m[AL]
        elif target in (0x1a0a, 0x1a71, 0x1bdc, 0x28df):
            pass  # radio setup, timing and transport initialization
        elif target == 0x1643:
            # Model discovery returning an ordered list of accepted records.
            # Use the actual memory operations for copying and publishing.
            self.accept(m[AH], m[m[Y]])
        elif target == 0x8d05:
            dst, src, length = m[AL], m[AH], m[m[Y]]
            require(length == 10 and src == 0x6cfa and BOARD+10 <= dst <= BOARD+WORDS-10,
                    "unexpected accepted-record copy")
            m[dst:dst+length] = m[src:src+length]
        else:
            raise ValueError("unexpected call outside the game model")

    def accept(self, count, buffer):
        m = self.mem
        slot = self.antenna
        base = getattr(self, "scan_base", BOARD)
        require(slot in range(5) and count == base+4-slot and not m[count], "slot count")
        require(buffer == base+10+350*(4-slot), "slot stride")
        m[Y] -= 6
        m[m[Y]+3] = count
        m[0x6d0a] = m[0x6d0c] = 0
        for record in self.cards[slot]:
            require(len(record) == 10, "game entry length")
            m[0x6cfa:0x6d04] = record
            self.run(COPY, 0x172f)
        self.run(COUNT)
        require(m[count] == len(self.cards[slot]), "published count")
        require(m[AL] == (0xa006 if m[count] == 35 else 0), "slot limit result")

    def scan(self, cards, mask=31):
        require(len(cards) == 5 and all(len(v) <= 35 for v in cards), "invalid synthetic scan")
        self.cards = cards
        m = self.mem
        m[AL], m[AH] = mask, BOARD
        m[STACK] = m[STACK+1] = 0
        self.run(SLOTS)
        require(m[Y] == STACK and m[BOARD-1] == m[BOARD+WORDS] == 0xcafe, "scan bounds")

    def report(self, kind, mask=31):
        m = self.mem
        m[AL], m[REQ+1] = REQ, mask
        if kind == SUMMARY:
            self.run(kind, 0x25bf)
            require(m[0x6e1e:0x6e22] == [18, 0x81, 16, 0xa3], "summary framing")
            data = m[0x6e22:0x6e31]
        else:
            require(kind in (DETAILS, PRINTS), "report mode")
            m[DESC+4:DESC+14] = [0]*10
            self.run(kind, 0x23c7 if kind == DETAILS else 0x2268)
            require(m[m[Y]] == (0xa4 if kind == DETAILS else 0xa5), "list framing")
            data = []
            for pair in range(DESC+4, DESC+14, 2):
                ptr, length = m[pair:pair+2]
                if length:
                    base = getattr(self,"scan_base",BOARD)
                    require(base+10 <= ptr and ptr+length <= base+WORDS, "list bounds")
                    data.extend(m[ptr:ptr+length])
            require(len(data) == m[AH], "report length")
        m[Y] = STACK  # transport, scheduler and epilogue outside this replay
        return bytes(v & 255 for v in data)

    def check_storage(self, entries):
        """Exercise each slot boundary without assuming a playable stack depth."""
        sizes = (0, 1, 7, 13, 35)
        for _ in range(5):
            sizes = sizes[1:]+sizes[:1]
            stacks = []
            for slot, count in enumerate(sizes):
                # Give each entry a distinct synthetic prefix.
                start = slot*35*20
                stacks.append([bytes([slot, j])+entries[p+2:p+10]
                               for j, p in enumerate(range(start, start+count*20, 20))])
            self.scan(stacks)
            require(self.mem[BOARD:BOARD+5] == list(reversed(sizes)), "slot size")
            status = [0xa006 if n == 35 else 0 for n in reversed(sizes)]
            require(self.mem[BOARD+5:BOARD+10] == status, "slot status")
            for i, stack in enumerate(reversed(stacks)):
                base = BOARD+10+i*350
                require(bytes(self.mem[base:base+len(stack)*10]) == b"".join(stack),
                        "slot storage overlap")
            self.scan([()]*5)
            require(self.mem[BOARD:BOARD+10] == [0]*10, "stale counts or status")


class TargetDecoder(Replay):
    """Run only the adapter's functions from this build's temporary test link."""

    def __init__(self, elf, run, helpers):
        data = elf.read_bytes()
        self.mem = [0]*65536
        self.visited = set()
        functions = {}
        for line in run("nm", "-S", "--defined-only", elf.name).splitlines():
            row = line.split()
            if len(row) == 4 and row[-1] in helpers | {"payload"} and row[2] in ("t", "T"):
                functions[row[-1]] = (int(row[0], 16), int(row[1], 16))
        require(set(functions) == helpers | {"payload"}, "decoder functions missing")
        self.start = functions["board_decode_record"][0]
        self.helpers = {v[0] for v in functions.values()} - {self.start}
        ranges = [(p, p+size) for p, size in functions.values()]
        for line in run("objdump", "-h", elf.name).splitlines():
            row = line.split()
            if len(row) < 6 or row[1] not in (".text", ".rodata"):
                continue
            size, base, _, off = (int(v, 16) for v in row[2:6])
            section = data[off:off+2*size]
            if row[1] == ".text":
                self.ops = instructions(section, base, ranges)
                require(all(op[4] in self.helpers | {0x8d05} for op in self.ops.values()
                            if op[1] == 0x9c), "unexpected decoder call")
            else:
                self.mem[base:base+size] = struct.unpack(">%dH" % size, section)

    def call(self, target):
        m = self.mem
        if target in self.helpers:
            self.run(target)
            return
        dst, src, length = m[AL], m[AH], m[m[Y]]
        require(target == 0x8d05 and length == 4 and STACK-64 <= dst <= STACK-4
                and m[src:src+4] == list(b"DMXG"), "unexpected decoder import")
        m[dst:dst+4] = m[src:src+4]
        m[AL] = dst

    def decode(self, kind, data, prefix, capacity, accept=True, uid=(1,2,3,4,5,6,2,0xe0)):
        m = self.mem
        require(len(uid) == 8 and len(prefix) == 2 and len(data) <= 45, "invalid target fixture")
        field = [kind, *uid, capacity, 0, len(uid)]
        output = [0xcafe, *prefix, *([0x55]*8), 0xbabe]
        tag, src, dst = 0x500, 0x600, 0x700
        m[tag:tag+12] = field
        m[src:src+len(data)] = data
        m[dst-1:dst+11] = output
        m[Y], m[AL], m[AH] = STACK, tag, src
        m[STACK-64:STACK] = [0x5959]*64
        m[STACK:STACK+2] = [len(data), dst]
        self.run(self.start)
        require(m[Y] == STACK and m[STACK-64] == 0x5959, "decoder stack balance")
        require(m[tag:tag+12] == field and m[src:src+len(data)] == list(data), "input altered")
        require(m[dst-1:dst+2] == output[:3] and m[dst+10] == output[-1], "output bounds")
        require(m[AL] == int(accept), "unexpected decoder result")
        if not accept:
            require(m[dst-1:dst+11] == output, "refused input changed output")
            return
        return bytes(m[dst:dst+10])


def target_replay(sim, folder, stock):
    """Compare linked XAP2+ results with desktop C, then with the stock reports."""
    vectors = (folder / "vectors.bin").read_bytes()
    require(len(vectors) == 440*318, "unexpected vector length")
    output = bytearray()
    for pos in range(0, len(vectors), 318):
        row = vectors[pos:pos+318]
        for kind, data, mode, capacity in ((7, row[8:53], 0, 45), (8, row[41:53], 1, 64)):
            prefix = [0xaa, mode]
            result = sim.decode(kind, data, prefix, capacity)
            require(result == bytes(prefix)+row[:2]+bytes([6,5,4,3,2,1]), "target identity")
            output.extend(result)
            sim.decode(kind, data[:-1], prefix, capacity, False)
            sim.decode(kind, data, prefix, len(data)-1, False)
            sim.decode(kind, data[:-1]+bytes([data[-1]^1]), prefix, capacity, False)
            sim.decode(1, data, prefix, capacity, False)  # original
            sim.decode(3, data, prefix, capacity, False)  # Type 2
            sim.decode(kind, data, [256, mode], capacity, False)
            sim.decode(kind, data, prefix, capacity, False, (256,2,3,4,5,6,2,0xe0))
    require(sim.helpers <= sim.visited, "incomplete helper replay")
    require(output == (folder / "decoded.bin").read_bytes(), "target and desktop C disagree")
    print("XAP2+ adapter passed 880 records and 6160 rejection cases. All 8800 bytes matched.",
          flush=True)
    return game_replay(stock, output, folder / "game.bin")


def save_inputs(dest, vectors, records):
    """Keep only synthetic input and reference bytes for another build."""
    dest.mkdir()
    for name, source in (("vectors.bin", vectors), ("decoded.bin", records.parent / "decoded.bin"),
                         ("game.bin", records)):
        (dest / name).write_bytes(source.read_bytes())
    cycle = records.parent / "reader-cycle.bin"
    if cycle.is_file():
        (dest / cycle.name).write_bytes(cycle.read_bytes())


def game_replay(apk, decoded, expected):
    """Bridge both C decoder outputs through three PR03 reports to the app."""
    sim = Replay(apk)
    sim.check_unpack()
    entries = decoded.read_bytes() if isinstance(decoded, Path) else bytes(decoded)
    original = expected.read_bytes()
    require(len(entries) == 440*20 and len(original) == 440*782, "unexpected input length")
    result = bytearray()
    seen = set()
    for i in range(440):
        first = entries[20*i:20*i+10]
        second = entries[20*i+10:20*i+20]
        printed = first[2:4]
        require(printed not in seen and second[2:] == first[2:], "printed ID disagreement")
        seen.add(printed)
        result.extend(printed)
        # An already recognized original with independent test data. These
        # prefixes belong to the simulator and make no claim about real tags.
        other = 45134 if int.from_bytes(printed, "big") == 21211 else 21211
        identity = other.to_bytes(2, "big") + bytes([0xa9])*6
        lower = bytes([0xaa, 0]) + identity
        upper = bytes([0xaa, 1]) + identity
        for slot in range(5):
            for stack in ((first,), (lower, second), (first, upper), (lower,)):
                cards = [()]*5
                cards[slot] = stack
                sim.scan(cards)
                # A5 compacts in place. Collect the full identities first.
                summary = sim.report(SUMMARY)
                full = sim.report(DETAILS)
                ids = sim.report(PRINTS)
                require(full == b"".join(stack) and len(ids) == 2*len(stack), "native order")
                result.extend(summary + ids.ljust(4, bytes(1)) + full.ljust(20, bytes(1)))
    require(result == original, "PR03 replay differed from the independent game encoder")
    require(all(begin in sim.visited for begin, _ in RANGES), "incomplete game-path coverage")
    for slot in range(5):
        # Same print, two physical identities. Observe the original-only
        # result after removal and check that a fresh empty scan clears it.
        cards = [()]*5
        copy = bytearray(second)
        copy[-1] ^= 1
        cards[slot] = (first, bytes(copy))
        sim.scan(cards)
        summary = sim.report(SUMMARY)
        require(summary[4-slot] == 2 and not any(summary[5:]), "duplicate summary")
        require(sim.report(DETAILS) == first + copy, "identities merged")
        cards[slot] = (lower,)
        sim.scan(cards)
        require(sim.report(DETAILS) == lower, "original lost after removal")
        sim.scan([()]*5)
        require(not any(sim.report(SUMMARY)), "stale slot after removal")
    # Exercise concurrent slots. The stored slot order is opposite to the
    # antenna indices. Order within a slot is still supplied by the caller.
    stacks = [(first, upper), (), (second,), (lower,), (upper, first)]
    sim.scan(stacks)
    linear = [entry for stack in reversed(stacks) for entry in stack]
    require(sim.report(SUMMARY)[:5] == bytes(map(len, reversed(stacks))), "cross-slot count")
    require(sim.report(DETAILS) == b"".join(linear), "cross-slot identities")
    require(sim.report(PRINTS) == b"".join(v[2:4] for v in linear), "cross-slot list")
    sim.check_storage(entries)
    print("PR03 game replay passed 440 IDs x 5 slots x 4 orders, unpack, cross-slot and removal.",
          len(result), "bytes matched.", flush=True)
    return bytes(result)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit("Supply a stock APK, synthetic decoded.bin and game.bin")
    game_replay(*map(Path, sys.argv[1:]))
