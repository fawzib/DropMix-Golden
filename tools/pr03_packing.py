"""Offline storage and in-place decode experiment for Golden's own .text.

No PR03 instructions enter the encoder. No persistent output, boot records,
firmware package, device access or transfer. Run via xap_objects.py.
"""
from functools import lru_cache
from heapq import heapify, heappop, heappush
from math import lgamma
import shutil
import struct

from check_firmware import ROOT, XAP
from pr03_antenna import BUFFER
from pr03_play import AH, AL, STACK, WORDS, Y, Replay, instructions, ram_code, require

# Only after startup clears this scratch range and before native init uses it.
CLEAR, WORK_END = 0x658c, 0x6e63
WORK = BUFFER+10  # Data only. Leave the slot counts and result codes alone.
META, STATE = 130, 1664


def contexts(stream, keys, target, prior):
    """Merge similar conditional bit histograms to fit the counter budget."""
    @lru_cache(None)
    def cost(zero, one):
        # Integrated log loss under a symmetric beta prior.
        return (lgamma(zero+one+2*prior)-lgamma(2*prior)
                -lgamma(zero+prior)-lgamma(one+prior)+2*lgamma(prior))

    def loss(hist):
        return sum(cost(z, o) for z, o in hist.values())

    def merge(a, b):
        result = a.copy()
        for node, (z, o) in b.items():
            x, y = result.get(node, (0, 0))
            result[node] = (x+z, y+o)
        return result

    histograms = {}
    for key, value in zip(keys, stream):
        counts = histograms.setdefault(key, {})
        node = 1
        for shift in range(7, -1, -1):
            bit = (value >> shift) & 1
            counts.setdefault(node, [0, 0])[bit] += 1
            node = node*2+bit
    groups = {k: (h, loss(h), [k]) for k, h in histograms.items()}

    def score(i, j):
        h, a, _ = groups[i]
        g, b, _ = groups[j]
        return loss(merge(h, g))-a-b, i, j

    # New numbers for merged groups keep stale heap entries unambiguous.
    candidates = [score(i, j) for i in groups for j in groups if i>j]
    heapify(candidates)
    serial = 256
    while len(groups)>target:
        _, i, j = heappop(candidates)
        if i not in groups or j not in groups:
            continue
        a, _, left = groups.pop(i)
        b, _, right = groups.pop(j)
        merged = merge(a, b)
        groups[serial] = merged, loss(merged), left+right
        for other in groups:
            if other != serial:
                heappush(candidates, score(serial, other))
        serial += 1
    result = [0]*256
    for group, (_, _, members) in enumerate(groups.values()):
        for member in members:
            result[member] = group
    return result


def encode(code):
    """Binary range coding with an exact 15-bit initial interval."""
    require(code and len(code)%2==0, "need whole XAP words")
    ops, args = code[1::2], code[::2]
    op_class = contexts(ops, b"\0"+ops[:-1], 7, 0.25)
    arg_class = contexts(args, ops, 4, 1.0)
    table = bytes((high<<4) | (low+7) for high, low in zip(op_class, arg_class))
    counts = [[0, 0] for _ in range(STATE)]
    span, bits, low = 32768, 15, 0
    prev = a = b = ahead = 0
    for index, (op, operand) in enumerate(zip(ops, args)):
        for value, context in ((op, op_class[prev]), (operand, 7+arg_class[op])):
            node = 1
            for shift in range(7, -1, -1):
                base = context if node<128 else 10+int(context>=7)
                hist = counts[base*128+node]
                z, o = hist
                cut = 1+(span-2)*(2*z+1)//(2*(z+o+1))
                bit = (value >> shift) & 1
                if bit:
                    low += cut
                    span -= cut
                else:
                    span = cut
                hist[bit] += 1
                if hist[bit]==128:
                    hist[0] //= 2
                    hist[1] //= 2
                node = node*2+bit
                while span<32768:
                    span *= 2
                    low <<= 1
                    bits += 1
        prev = op
        a = (a+(operand<<8)+op) & 0xffff
        b = (b+a) & 0xffff
        ahead = max(ahead, index+1-(bits+15)//16)
    size = (bits+15)//16
    require(ahead+size<=len(ops), "in-place decode would destroy unread input")
    raw = (low << (size*16-bits)).to_bytes(size*2, "big")
    return (a, b, *struct.unpack("<128H", table)), struct.unpack(f">{size}H", raw)


class Counter:
    def __init__(self):
        self.steps = 0

    def add(self, pc):
        self.steps += 1


class Decoder(Replay):
    """Only the leaf compiled in this run. Isolated controls never run its output."""
    def __init__(self, data, address):
        self.text = struct.unpack(f">{len(data)//2}H", data)
        self.address = address
        self.start = address-0x2000
        self.ops = instructions(data, self.start, [(self.start, self.start+len(self.text))])
        require(not any(ins[1] in (0x9c, 0x9d, 0x9f) for ins in self.ops.values()),
                "unexpected decoder dependency")

    def decode(self, first, n, meta, packed, valid, declared=None):
        require(len(meta)==META and WORK+STATE<=WORK_END<=first and
                0<len(packed)<=n and first+n<self.address-META, "invalid decode regions")
        self.mem = m = [0x5aa5]*65536
        stop = first+n
        m[WORK:WORK+STATE] = [0]*STATE
        m[self.address-META:self.address] = meta
        m[stop-len(packed):stop] = packed
        m[self.address:self.address+len(self.text)] = self.text
        m[AL], m[AH], m[Y] = first, n, STACK
        m[STACK:STACK+3] = [len(packed) if declared is None else declared, self.address-META, WORK]
        before = m.copy()
        self.visited = Counter()
        self.run(self.start, budget=30000+2500*n)
        require(m[Y]==STACK and m[AL]==int(valid), "decoder result or stack mismatch")
        # The stack frame and compiler scratch registers are volatile.
        for start, end in ((0, STACK-32), (STACK, WORK), (WORK+STATE, first),
                           (stop, AH), (0xffe5, 0xfff8), (0xfffc, 65536)):
            require(m[start:end]==before[start:end], "decoder clobbered adjacent memory")
        return m[first:stop], self.visited.steps


def build(out, cc, invoke, binary, run, address, space):
    """A separate temporary link. Charge the entire loaded routine."""
    shutil.copyfile(ROOT/"firmware/golden_unpack.c", out/"unpack.c")
    # Only the startup decoder uses this pair. A05 GCC emits 227 words
    # after relaxation, freeing twelve unused words in the shared allocation.
    invoke(cc, *XAP, "-fno-regmove", "-fno-tree-loop-optimize",
           "-nostdinc", "-Itest", "-c", "unpack.c", "-o", "unpack.o")
    address += META
    space -= META
    script = """OUTPUT_ARCH("xap2+")
$CODE$ = 0x80000000;
PROVIDE($XAP_AH = 0xFFE0);
PROVIDE($XAP_AL = 0xFFE1);
PROVIDE($XAP_UXL = 0xFFE3);
PROVIDE($XAP_UY = 0xFFE4);
SECTIONS {
 .text %s : AT(ADDR(.text) + $CODE$) { *(.text) *(.text.*) }
}
"""
    (out/"unpack.ld").write_text(script % hex(address-0x2000), encoding="ascii")
    result = invoke(binary("ld"), "-T", "unpack.ld", "unpack.o", "-o", "unpack.elf")
    require(not result.stderr and not run("nm", "-u", "unpack.elf").strip(),
            "unexpected decoder linker result")
    lines = run("objdump", "-h", "unpack.elf").splitlines()
    sections = [line.split() for i, line in enumerate(lines)
                if line.split() and line.split()[0].isdigit() and "ALLOC" in lines[i+1]]
    require(len(sections)==1 and sections[0][1]==".text", "extra decoder section")
    n, start, _, offset = (int(col, 16) for col in sections[0][2:6])
    require(0<n<=space and start+0x2000==address, "decoder exceeds temporary RAM")
    data = (out/"unpack.elf").read_bytes()[offset:offset+2*n]
    require(len(data)==2*n, "truncated decoder")
    return Decoder(data, address)

def test_streams(decoder, first):
    """Exercise bounds and malformed input on the same compiled routine."""
    trials = 0
    for raw in (bytes(256), b"\x51\xda"*160, bytes(range(16))*40, bytes(range(256))*4):
        n = len(raw)//2
        meta, packed = encode(raw)
        decoded, _ = decoder.decode(first, n, meta, packed, True)
        require(struct.pack(f">{n}H", *decoded)==raw, "synthetic decode mismatch")
        for size in (0, n+1):
            decoder.decode(first, n, meta, packed, False, size)
        for data in (packed[:-1], packed+(0,), (packed[0]^0x4000, *packed[1:]),
                     (*packed[:-1], packed[-1]^1)):
            decoder.decode(first, n, meta, data, False)
        decoder.decode(first, n, (meta[0]^1, *meta[1:]), packed, False)
        decoder.decode(first, n, (*meta[:2], *([0xffff]*128)), packed, False)
        trials += 9
    print(trials, "target decoder controls passed with memory guards.")


OMITTED = {"golden_pr03_reset", "golden_csr_recovery_boot", "board_observe"}


def link_type5(script, profile):
    """Bind registers 28h..39h in the already budgeted 18 XAP words."""
    require(len(profile)==18 and all(type(v) is int and 0<=v<=255 for v in profile),
            "expected 18 antenna register octets")
    # Reject incompatible framing before linking. These checks mirror
    # bind_radio and the frame driver, not physical antenna qualification.
    require(profile[0]==0x8f and not any(profile[1:4]) and profile[16]&0x7f in (0x10,0x11,0x12) and
            profile[4]&0x7f==0x7b and profile[5]==0x7b and profile[6]&15==8 and
            profile[11]&0xcf==0x0f and profile[13]&0xcf==2,
            "incompatible Type 5 drive, receiver or frame settings")
    reserved="golden_pr03_type5 = . ; . = . + 18;"
    require(script.count(reserved)==1,"missing or duplicate antenna reservation")
    # BYTE emits the high half on this word-addressed target. SHORT puts
    # an octet in the low half exactly as an XAP compiler initializer does.
    return script.replace(reserved,"golden_pr03_type5 = . ; "+
                          " ".join(f"SHORT({v});" for v in profile))


def controller(out, cc, invoke, binary, run, roots, layout, *, survey=False):
    """Link the variant with a single, resident startup decision."""
    from pr03_start import BSS_WORDS, storage_report
    options = [*XAP, "-nostdinc", "-Itest", "-DGOLDEN_MAPPED_ONLY=1", "-DGOLDEN_RESIDENT=1"]
    boot, writer = "csr_boot.o", "csr_writer.o"
    # These four objects are smaller without tree DCE on this XAP compiler.
    compact = [*options, "-fno-tree-dce"] if survey else options
    if survey:
        # The inventory permission callback is a different BoardIO field.
        # Compile the complete application binding with one header layout.
        options.append("-DGOLDEN_SURVEY=1")
        compact.append("-DGOLDEN_SURVEY=1")
        boot, writer = "survey_boot.o", "survey_writer.o"
        invoke(cc, *options, "-c", "firmware/csr_boot.c", "-o", boot)
        # On A05 both writer objects are smaller with tree PRE disabled.
        invoke(cc, *compact, "-fno-tree-pre", "-fno-cse-follow-jumps",
               "-c", "firmware/csr_writer.c", "-o", writer)
        invoke(cc, *compact, "-fno-tree-pre", "-fno-ipa-pure-const",
               "-c", "firmware/golden.c", "-o", "survey_golden.o")
        invoke(cc, *options, "-DGOLDEN_PR03_DIRECT=1", "-c", "firmware/slrc610.c", "-o", "survey.o")
    # Use the smaller A05 startup object so the uncompressed PIO handler
    # has room outside both the decoder and the expanded program.
    invoke(cc, *compact, *(["-fno-cse-follow-jumps", "-fno-regmove"] if survey else []),
           f"-DGOLDEN_PR03_STATE_WORDS={BSS_WORDS}", "-c", "firmware/pr03_start.c",
           "-o", "packed_start.o")
    # Keep the original controller objects for the uncompressed control.
    # The packed clock and pre-session port check are resident-only.
    invoke(cc, *options,
           "-c", "firmware/csr_runtime.c", "-o", "packed_runtime.o")
    # Measured on the A05 survey link. Keep the ordinary link unchanged.
    invoke(cc, *compact, *(["-fno-tree-loop-optimize", "-fno-tree-reassoc",
                            "-fno-optimize-sibling-calls"] if survey else []),
           "-c", "firmware/board.c", "-o", "packed_board.o")
    invoke(binary("ld"), "-r", "-T", "arch.ld", "-o", "packed_modules.o",
           "survey_golden.o" if survey else "golden.o", "packed_board.o",
           boot, writer, "packed_runtime.o", "inventory.o")
    invoke(binary("ld"), "-r", "-T", "arch.ld", "-o", "packed_hooks.o",
           "packed_start.o", "survey.o" if survey else "direct.o")
    # The one-word application port state replaces the obsolete recovery
    # flag in the controller allocation. Neither is used by the resident code.
    script = (out/"quiet.ld").read_text(encoding="ascii")
    if survey:
        # Offline survey only. Use the published example with PR03 drive.
        # There is no C3410 calibration or physical write grant in this link.
        from pr03_radio import SURVEY_PROFILE
        script = link_type5(script, SURVEY_PROFILE)

    (out/"packed.ld").write_text(script.replace("*(.bss) *(.bss.*)",
        "*(.bss) KEEP(*(.bss.port_state)) *(.bss.*)"), encoding="ascii")
    # This build publishes the actual PR03 five-slot buffer instead of
    # retaining the portable board_observe entry for a separate scanner.
    required = (set(roots)-OMITTED) | {"board_pr03_observe", "board_pr03_scan_start"}
    elf = out/"packed.elf"
    result = invoke(binary("ld"), "-L.", "-T", "packed.ld", "--just-symbols=rom_img.elf",
                    "--gc-sections", *("-u"+key for key in sorted(required)), "packed_hooks.o",
                    "packed_modules.o", "-lgatt_lib_ram", "libgcc.a", "-o", elf.name)
    require(not result.stderr, "unexpected packed controller link warning")
    names = run("nm", elf.name)
    import re
    symbols = {k:int(a,16) for a,k in re.findall(r"^([0-9a-f]+) \w (\w+)$", names, re.M)}
    require(required<=symbols.keys() and not OMITTED.intersection(symbols)
            and not any(name.startswith("slrc610_") for name in symbols)
            and set(re.findall(r"^\s+U (\S+)$", names, re.M))=={"persistent_mem","ptest_slut"},
            "unexpected controller roots or imports")
    total, limit = storage_report(layout, elf, run, symbols)
    return elf, symbols, total, limit


def check_clock(elf, run, symbols):
    """Only TimeGet48 is supplied. Execute all three XAP divisions."""
    from pr03_update import LinkedCode

    class Clock(LinkedCode):
        def call(self, target):
            m = self.mem
            require(target==symbols["TimeGet48"] and not self.read and
                    m[Y]<=m[AL]<STACK and not m[m[AL]], "unexpected clock read")
            self.read = True
            m[m[AL]], low = divmod(self.us, 1<<32)
            m[AH], m[AL] = divmod(low, 65536)

    clock = Clock(elf, run, {"golden_csr_now"}, set())
    require(sum(i[1]==0x197 for i in clock.ops.values())==3, "missing XAP clock division")
    # Remainders after the upper word repeat every thousand. Check both
    # sides of every 32-bit millisecond rollover within the 48-bit range.
    ticks = {0, 1, 999, 1000, 1001, 65535, 65536, (1<<48)-1}
    for high in range(1000):
        ticks.update(((high<<32)+low for low in (0, 1, 65535, 65536, 0x80000000, 0xffffffff)))
    for n in range(1, 66):
        ticks.update(n*1000*(1<<32)+d for d in (-1, 0, 1, 999, 1000))
    for us in sorted(ticks):
        m = clock.mem
        m[Y] = STACK
        m[STACK-8:STACK+1] = [0xa55a]*9
        clock.us, clock.read = us, False
        clock.run(symbols["golden_csr_now"])
        require(clock.read and m[Y]==STACK and m[STACK-8]==m[STACK]==0xa55a and
                (m[AH]<<16 | m[AL])==((us//1000)&0xffffffff), f"bad XAP time at {us}")
    print(len(ticks), "XAP clock inputs matched, including all 65 millisecond counter rollovers.")


def resident(out, cc, invoke, binary, run, symbols, decoder, n, size):
    from pr03_button import ALTERNATE, BUTTON_GET, INIT, RESET, SYSTEM
    from pr03_start import FIRST, BSS_WORDS, NATIVE
    from pr03_update import LinkedCode, PROCESS
    shutil.copyfile(ROOT/"firmware/golden_rescue.c", out/"rescue.c")
    # PRE helps the main controller. Keep the resident build separately optimized.
    invoke(cc, *XAP, "-fno-tree-pre", "-fno-optimize-sibling-calls", "-nostdinc", "-Itest",
           f"-DGOLDEN_TEXT_WORDS={n}", f"-DGOLDEN_PACKED_WORDS={size}",
           f"-DGOLDEN_STATE_WORDS={BSS_WORDS}", "-c", "rescue.c", "-o", "rescue.o")
    # Reserve the controller end canary and one upper guard. The normal
    # callback template can be discarded after the first successful copy.
    address = symbols["guard_end"]+1
    active = 0x8eff-len(ROUTES)
    fallback = active-len(ROUTES)
    normal = symbols["golden_pr03_bss"]+BSS_WORDS-len(ROUTES)
    require(len(ROUTES)==16 and decoder.address+len(decoder.text)<=normal,
            "insufficient space for the normal callback table")
    defs = dict(memcpy=0x8d05, memset=0x8d0d, pr03_reset=RESET, pr03_init=INIT, pr03_event=PROCESS,
                pr03_early_press=ALTERNATE, pr03_pressed=BUTTON_GET,
                pr03_system=SYSTEM, pr03_event_pending=0x6d93,
                golden_unpack=decoder.start, golden_text=FIRST, golden_state=symbols["golden_pr03_bss"],
                golden_counters=WORK, golden_services=symbols["golden_pr03_services"],
                pr03_power_lights=NATIVE["power_lights"], pr03_power_reader=NATIVE["power_reader"])
    defs.update({"golden_pr03_"+key:symbols["golden_pr03_"+key] for key in ROUTES})
    script = (out/"unpack.ld").read_text(encoding="ascii").split("SECTIONS")[0]
    script += """SECTIONS {
 .text %s : AT(ADDR(.text) + $CODE$) { *(.text) *(.text.*) }
 .normal %s : { *(.rodata.golden_normal) }
 .quiet %s : { *(.rodata.golden_quiet) }
 .active %s : { *(.data.golden_active) }
}
""" % (hex(address-0x2000), hex(normal), hex(fallback), hex(active))
    script += "".join(f"{name} = {value:#x};\n" for name, value in defs.items())
    (out/"rescue.ld").write_text(script, encoding="ascii")
    result = invoke(binary("ld"), "-T", "rescue.ld", "rescue.o", "-o", "rescue.elf")
    require(not result.stderr and not run("nm", "-u", "rescue.elf").strip(),
            "unexpected selector linker result")
    elf = out/"rescue.elf"
    names = {"golden_reset", "golden_enter", "golden_system", "golden_event", "golden_table", "ready", "quiet_table",
             "skip", "reader_off", "lights_off"}
    gate = LinkedCode(elf, run, names, set())
    lines = run("objdump", "-h", elf.name).splitlines()
    sections = {}
    raw = elf.read_bytes()
    for i, line in enumerate(lines):
        row = line.split()
        if not row or not row[0].isdigit() or "ALLOC" not in lines[i+1]:
            continue
        require("LOAD" in lines[i+1] and row[1] not in sections, "unexpected unloaded section")
        length, start, _, offset = (int(col, 16) for col in row[2:6])
        sections[row[1]] = start, struct.unpack_from(f">{length}H", raw, offset)
    require(set(sections)=={".text", ".normal", ".quiet", ".active"}, "unexpected resident sections")
    start, gate.text = sections[".text"]
    gate.normal, gate.template = sections[".normal"]
    gate.active, gate.default = sections[".active"]
    gate.fallback, gate.quiet = sections[".quiet"]
    require(start+0x2000==address and address+len(gate.text)<=fallback,
            f"{len(gate.text)}-word selector exceeds {fallback-address} available words")
    require((gate.normal,gate.active,gate.fallback)==(normal,active,fallback) and
            list(gate.quiet)==routes(symbols,gate,True) and
            list(gate.template)==routes(symbols,gate,False) and
            list(gate.default)==[0,*routes(symbols,gate,True)[1:]],
            "compiled callback table does not match controller ABI")
    return gate


ROUTES = ("init", "event", "database", "bus_init", "reader_init", "status_init",
          "outputs_init", "button_init", "status_mode", "idle_lights", "status_send",
          "dispatch", "game_edge", "game_press", "power_reader", "power_lights")


def routes(symbols, gate, quiet):
    """Independent expected values for both compiler-generated tables."""
    from pr03_button import INIT
    from pr03_update import PROCESS
    if not quiet:
        return [symbols["golden_pr03_"+name] for name in ROUTES]
    ready = gate.symbol["ready"]
    targets = dict(init=INIT, event=PROCESS, database=gate.symbol["quiet_table"],
                   bus_init=ready, reader_init=ready, status_init=ready,
                   power_reader=gate.symbol["reader_off"],
                   power_lights=gate.symbol["lights_off"])
    return [targets.get(name, gate.symbol["skip"]) for name in ROUTES]


def linked_app(stock, elf, run, symbols, gate):
    from pr03_button import INIT as NATIVE_INIT, SYSTEM
    from pr03_start import BODIES, LightRoute, RadioPath, ScanModel, Combined
    from pr03_update import PROCESS

    class ResidentApp(LightRoute, RadioPath, ScanModel, Combined):
        bodies = BODIES-OMITTED | {"golden_pr03_owns","golden_pr03_exclusive",
                                  "golden_pr03_release","golden_pr03_contended",
                                  "board_pr03_observe","board_pr03_scan_start","board_read_report",
                                  "scan_expired"}
        if "golden_pr03_approve_v" in symbols:
            bodies = bodies-{"read_many","mapped_eligible","golden_read_ndef","golden_read_compact"} | {
                "listen_v","valid_inventory","fill_body","golden_pr03_approve_v"}
        vector_sites = {key:gate.active+i for i,key in enumerate(ROUTES) if i>=3}
        system_callback = gate.symbol["golden_system"]
        entries_fixed = dict(system=system_callback, reset=gate.symbol["golden_reset"], init=gate.symbol["golden_enter"],
                             event=gate.symbol["golden_event"], database=gate.symbol["golden_table"])
        destinations = frozenset(gate.default[1:]) | frozenset(gate.template) | {NATIVE_INIT}

        def call(self, target):
            if target==SYSTEM:
                self.run(target)
            elif target==0x8d05 and self.mem[AL]==gate.active:
                # Before AppInit the retained reset may restore only the
                # complete quiet table. Normal selection is checked separately.
                m=self.mem
                require(m[AH]==gate.fallback and m[m[Y]]==len(ROUTES),
                        "unexpected reset table copy")
                m[gate.active:gate.active+len(ROUTES)]=m[gate.fallback:gate.active]
            else:
                super().call(target)

        def callback(self, name):
            if name in self.entries_fixed:
                return self.entries_fixed[name]
            return super().callback(name)

        def indirect(self, target):
            if target in self.destinations:
                if target in (NATIVE_INIT, symbols["golden_pr03_init"]) and hasattr(self,"first"):
                    observe = self.first
                    del self.first
                    observe(target)
                self.run(target)
            else:
                super().indirect(target)

    app = ResidentApp(stock, elf, run, symbols)
    app.setup_lamps(stock)
    require(not app.entries and PROCESS==gate.default[1] and not app.ops.keys() & gate.ops.keys(),
            "already registered or overlapping resident program")
    app.leaf_returns.update(pc for pc,ins in gate.ops.items() if ins[1]==0xe2 and ins[3]==0)
    return app


def load_resident(app, layout, gate, decoder, meta, packed, n, out, run, stock):
    """Place all seven components in one contiguous RAM load before startup."""
    from pr03_start import FIRST
    m = app.mem
    end = FIRST+n
    require(layout[3].end==FIRST and decoder.address==app.bss+len(meta) and
            gate.normal+len(ROUTES)==app.services and gate.fallback+len(ROUTES)==gate.active,
            "unexpected application section boundary")
    # Include the small gaps between linked components, even though the
    # decoder never uses them. Do not charge the uninitialized output area.
    sections = (
        (end-len(packed), packed),
        (end+1, m[end+1:app.bss]),
        (app.bss, (*meta,*decoder.text)),
        (gate.normal, gate.template),
        (app.services, m[app.services:app.limit]),
        (app.limit+1, gate.text),
        (gate.fallback, (*gate.quiet,*gate.default)),
    )
    first = end-len(packed)
    stop = gate.active+len(gate.default)
    # Android only marks a short data packet as final. If the six-range
    # estimate is an exact multiple of 20, include one unused word just
    # before the stream. The decoder overwrites it with expanded code.
    # Keep the stream, entry points and upper guard at their linked addresses.
    stock_bytes = layout[-1].offset+layout[-1].length
    lead = int((stock_bytes+2*(stop-first+1))%20==0)
    first -= lead
    require(FIRST<first<end<stop==0x8eff and
            all(part.end<=first or part.start>=stop for part in layout),
            "resident range overlaps PR03 or the upper guard")
    block = []
    for start, words in sections:
        gap = start-(first+len(block))
        require(words and gap>=0 and start+len(words)<=stop,
                "resident component overlap or overflow")
        block.extend([0]*gap)
        block.extend(words)
    padding = len(block)-sum(len(words) for _,words in sections)
    require(len(block)==stop-first and block[app.limit-first]==0 and
            padding==lead+2+gate.fallback-app.limit-1-len(gate.text) and
            block[:lead]==[0]*lead and block[lead:lead+len(packed)]==list(packed),
            "unexpected padding or missing guard")
    block[app.limit-first] = 0xbeef
    # The A05 linker leaves one word between the program and .rodata.
    # Count it explicitly, so the two ranges can share a RAM copy and the
    # total number of destinations stays at six. No load records are built.
    store, program, constants, data, radio, lookup = layout
    require(program.end+1==constants.start and constants.end==CLEAR and
            data.start==WORK_END and not m[program.end], "unexpected PR03 padding")
    ranges = sorted(((store.start,store.end), (program.start,constants.end),
                     (data.start,data.end), (first,stop),
                     (radio.start,radio.end), (lookup.start,lookup.end)))
    require(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])) and
            sum(b-a for a,b in ranges)==sum(r.length//2 for r in layout)+len(block)+1,
            "incorrect six-range footprint")
    # Convert both links with XAP objcopy. Load the resulting pairs of
    # XUV files, including the three unchanged SDK ranges. No loader is run.
    from pr03_xuv import build_inputs
    native = [*struct.unpack(f">{program.length//2}H",app.program),0,*app.constants]
    initial = [*m[data.start:0x6f7c],*app.native_tail]
    require(native==m[program.start:CLEAR] and initial==m[WORK_END:FIRST],
            "joining load ranges changed native application memory")
    loaded = build_inputs(out,run,stock,layout,native,initial,first,block)
    require(sorted((start,start+len(words)) for start,words in loaded.items())==ranges,
            "XUV destinations changed")
    m[WORK_END:stop] = [0x5555]*(stop-WORK_END)
    for start, end in ranges:
        m[start:end] = [0x5555]*(end-start)
    for start, words in loaded.items():
        m[start:start+len(words)] = words
    base = FIRST-0x2000
    code = {pc:app.ops.pop(pc) for pc in tuple(app.ops) if base<=pc<base+n}
    require(code and max(app.ops)<base, "unexpected executable outside the native program")
    app.ops.update(gate.ops)
    app.ops = ram_code(m,app.ops)
    app.register()
    app.check_bounds()
    app.check_tables()
    print("Single RAM load",hex(first),"to",hex(stop),"exclusive,",len(block),
          "words including",padding,"padding and guard words.")
    return code, len(block), padding


def check_loaded_words(app, gate):
    """Reject a stale dispatch map and edits just inside the stock boundaries."""
    from copy import copy
    from pr03_start import SITES
    test = copy(app)
    m = test.mem = app.mem.copy()
    for pc in (0x56d,0x177b,0x583,SITES["status_send"][0],
               gate.symbol["golden_reset"],app.symbol["golden_pr03_init"]):
        address = 0x2000+app.ops[pc][0]-1
        m[address] ^= 0x100
        try:
            ram_code(m,{pc:app.ops[pc]})
        except ValueError:
            m[address] ^= 0x100
        else:
            raise ValueError("accepted stale callback after a RAM change")
    for address in (0x2008,0x64bc,0x64be,0x658b,0x6f7c,0x6fd1):
        m[address] ^= 1
        try:
            test.check_bounds()
        except ValueError:
            m[address] ^= 1
        else:
            raise ValueError("undetected change at a native boundary")
    test.check_bounds()
    print("Six instruction changes and six PR03 boundary changes detected.")


def linked_updater(stock, source, gate, *, base=None):
    from pr03_start import SITES
    from pr03_selection import Choices
    from pr03_update import PROCESS

    class ResidentUpdate(base or Choices):
        require_live_link = True

        def indirect(self, target):
            require(target in (PROCESS, gate.symbol["lights_off"], gate.symbol["reader_off"]),
                    "unexpected recovery update destination")
            self.routed.append(target)
            self.run(target)

    updater = ResidentUpdate(stock)
    updater.ops.update(gate.ops)
    updater.process = source.process
    for name in ("power_reader", "power_lights"):
        pc, = SITES[name]
        require(updater.ops[pc][1]==0x9c and source.ops[pc][1]==0x9d,
                "missing resident update power call")
        updater.ops[pc] = source.ops[pc]
    updater.ops = ram_code(source.mem,updater.ops)
    return updater


def system_event(app, code, *, down=False, quiet=False, cause=0x8000):
    """Inject a queued A05 input, without asserting that a real edge is pending."""
    from pr03_button import SYSTEM
    from pr03_update import EVENT
    m=app.mem
    previous=m[EVENT:EVENT+4]
    m[EVENT:EVENT+4]=[0,0 if down else 0x8000,0,cause]
    peripheral=m[0xe820:0xe840]
    # PR03 acknowledges all system events before filtering for PIO.
    # The busy bit and response registers are separate from this word.
    m[0x6d93]=1
    before=m[CLEAR:app.limit+1]
    before[0x6d93-CLEAR]=0
    m[AL],m[AH]=code,0xe820 if code==3 else EVENT
    saved=app.visited
    app.visited=set()
    app.down=down
    app.run(app.entries[0xe78f])
    visited=app.visited
    app.visited=saved
    saved.update(visited)
    require(m[Y]==STACK and not m[0x6d93] and m[0xe820:0xe840]==peripheral and
            app.system_callback in visited and
            (SYSTEM in visited)==(code!=2 or not quiet),"incorrect system event delivery")
    if quiet or code!=2:
        require(m[CLEAR:app.limit+1]==before and 0x6e2 not in visited and 0x2631 not in visited,
                "quiet input reached PR03 game state")
    m[EVENT:EVENT+4]=previous


def check_system_inputs(stock,app):
    """Compare the registered callback in normal play and while writing."""
    from copy import deepcopy
    from pr03_start import Shutdown
    trial=Shutdown(stock,app)
    trial.start(ram=app.mem.copy())
    trial.command([1,1,0,0,0,1,0,22,2])
    require(trial.actions==[("exclusive",1),"schedule"],"writer not active")
    for writer,diagnostic in ((False,False),(True,False),(False,True)):
        control=deepcopy(app)
        if writer:
            control.mem=trial.mem.copy()
        m=control.mem
        if diagnostic:
            # Isolate the handler with the two flags left by a failed
            # diagnostic before board initialization. No runtime fault.
            m[app.symbol["initialized"]]=0
            m[app.symbol["reader_fault"]]=1
        # Stop at the real enqueue, with button notifications disabled.
        m[0x6e42]=0
        require(m[0x6de0]==4 and not m[0x6e4a],"wrong initial button state")
        control.ops.update(instructions(control.raw,control.base,[(0x2631,0x2663)]))
        old_call=control.call
        def enqueue(target):
            if target in (0x2631,0x2649):
                control.run(target)
            else:
                old_call(target)
        control.call=enqueue
        for code in (0,1,3):
            system_event(control,code)
        for i,down in enumerate((False,True,False),1):
            system_event(control,2,down=down)
            require(m[0x6e4a]==control.native_edges==(0 if writer or diagnostic else i),
                    "writer queued a game event or normal play lost input")
        control.check_bounds()
    print("Registered system handler passed play, writer, startup fault, wake, battery and controller events.")


def exercise_rescue(app, gate, reason, updater, low=False):
    from copy import deepcopy
    from pr03_start import BSS_WORDS, CONTEXT, HCI
    from pr03_update import COMPLETE, PROCESS
    app.expected_registration = (281, app.services)
    require(not app.transfers and not app.status_calls and not app.status_sent and
            app.edges==([0] if low else []) and not app.errors,
            "unexpected peripheral use or button mask in resident startup")
    if low:
        require(app.registration is None and 0x61c in app.visited and
                app.sleep==[0,1] and app.auxiliary==[0x2a69,0x2a6f], "lost power refusal")
        return
    # AppInit can also be requested by the stack without a power
    # callback. Test a second call via the selected destination after
    # the decoder and working memory are gone. No new loader is modeled.
    again = deepcopy(app)
    again.down = False
    again.registration = None
    again.visited.clear()
    require(not any(again.mem[again.bss:again.bss+BSS_WORDS]), "expected cleared decoder")
    again.mem[AL] = reason
    again.run(again.entries[0xe78c])
    require(again.mem[Y]==STACK and again.registration==(281, again.services)
            and not again.edges and not again.errors and not again.status_calls
            and not again.status_sent and not again.transfers and not again.auxiliary and
            not again.seen and gate.symbol["golden_enter"] in again.visited,
            "second init left the quiet route")
    again.check_bounds()
    again.check_tables()

    # A queued release can arrive either before or after the link.
    for code in (0,1,2,3):
        system_event(app,code,quiet=True)
    app.advertise()
    system_event(app,2,quiet=True)
    app.open_att()
    system_event(app,2,quiet=True)
    app.open_link()
    app.pair()
    m = app.mem
    m[AL] = m[0x6e03]
    require(app.link_timers.pop(m[AL])==(0xb90, 5000000), "missing initial idle timer")
    app.run(0xb90)
    for command in (0xa1, 0xa3):
        app.request(command, 4)
        app.expire()
        require(not m[CONTEXT+10] and not app.timer, "quiet scan rearmed")
    require(not app.transfers and not app.status_calls and not app.status_sent and
            not app.auxiliary and not app.scanned and not app.errors and not app.packed and
            not app.reports and not app.seen, "quiet connection started peripheral")
    app.check_bounds()
    app.check_tables()
    for loss in (None, 0x13, 0x08):
        link = deepcopy(app)
        if loss is not None:
            link.deliver(COMPLETE, 0, HCI, loss, 0, 0, 0)
            require(link.mem[0x6de0]==2 and len(link.ble)==len(app.ble)+2 and
                    not link.reset_requests and not link.mem[0x6cc1], "quiet reconnect failed")
            link.open_att()
            link.open_link()
            link.pair()
        require(not link.transfers and not link.status_sent and not link.status_calls and
                not link.auxiliary and not link.errors and
                link.mem[gate.active:gate.active+len(ROUTES)]==routes(app.symbol, gate, True),
                "quiet reconnect touched hardware or switched routes")
        for down in (False,True,False):
            system_event(link,2,down=down,quiet=True)
        link.check_tables()
        link.check_bounds()
        # Both stock decision branches, always with the actual connected
        # state. Only the SDK's storage helpers supply return values.
        for busy in (False, True):
            for variant in (0, 1):
                for case in ("locate", "format", "current", "format again", "already selected",
                             "commit", None, "retry"):
                    ram = link.mem.copy()
                    ram[0x6e12] = int(busy)
                    updater.routed = []
                    retry = case=="retry"
                    updater.trial(variant, busy, "commit" if retry else case, ram=ram, retry=retry)
                    read_failed = case in ("locate", "format", "current")
                    expected = [PROCESS]*(1 if read_failed else 3+int(retry))
                    if case is None or retry:
                        expected += [gate.symbol["reader_off"], gate.symbol["lights_off"]]
                    require(updater.routed==expected and updater.process in updater.visited and
                            ram[0x6e12]==int(busy) and
                            ram[gate.active:gate.active+len(ROUTES)]==routes(app.symbol,gate,True),
                            "update bypassed resident callbacks or changed the active table")
                    updater.cases[case] += 1


def check_packing(out, cc, invoke, binary, run, stock, roots, layout, fixtures=None, *, survey=False):
    from copy import deepcopy
    from pr03_button import ALTERNATE, BUTTON_GET, RESET
    from pr03_start import FIRST, BSS_WORDS, NATIVE
    from pr03_antenna import PIO_GET
    require(CLEAR<BUFFER<WORK and WORK+STATE<=BUFFER+WORDS<=NATIVE["update_pending"]<WORK_END,
            "counter storage must fit inside the five slot bodies")
    elf,symbols,total,limit = controller(out, cc, invoke, binary, run, roots, layout, survey=survey)
    check_clock(elf, run, symbols)
    row = next(line.split() for line in run("objdump", "-h", elf.name).splitlines()
               if line.split()[1:2]==[".text"])
    n, start, _, offset = (int(field, 16) for field in row[2:6])
    code = elf.read_bytes()[offset:offset+2*n]
    expected = list(struct.unpack(f">{n}H", code))
    meta, packed = encode(code)
    decoder = build(out, cc, invoke, binary, run, symbols["golden_pr03_bss"], BSS_WORDS)
    gate = resident(out, cc, invoke, binary, run, symbols, decoder, n, len(packed))
    source = linked_app(stock, elf, run, symbols, gate)
    require(start+0x2000==FIRST and source.mem[FIRST:FIRST+n]==expected,
            "wrong controller text")
    print("Settings program:", source.changed_words, "changed words within",
          source.bound_words, "reserved binding words. All other program words preserved.")
    print("Compiled registration and three tables checked.",
          gate.fallback-source.limit-1-len(gate.text), "spare high words.")
    added = len(packed)+META+len(decoder.text)+len(gate.text)+3*len(ROUTES)
    controller_ops, loaded, padding = load_resident(source, layout, gate, decoder, meta, packed, n, out, run, stock)
    # The original six-record overhead is already in the stock byte count.
    modeled = layout[-1].offset+layout[-1].length+2*(loaded+1)
    require(modeled==total-2*n+2*(added+padding+1), "load disagrees with storage model")
    print("Golden program", n, "words compressed to", len(packed), "words.",
          META, "metadata,", len(decoder.text), "decoder,", len(gate.text), "resident,", 3*len(ROUTES), "route words.")
    print("Scratch within five empty slot bodies:", STATE, "words, leaving",
          BUFFER+WORDS-WORK-STATE, "unused slot words. No updater or timer overlap.")
    print("Six-range storage model including one padding word:", modeled, "bytes.",
          limit-modeled, "bytes before board integration and loader costs.")
    # Repeat this check on the SDK output once its real size is known.
    require(modeled%20, "model still needs an empty final Android write")
    print("Estimated Android end-marker bytes:", modeled%20, "(short packet)")
    test_streams(decoder, FIRST)
    from collections import Counter as CaseCounts
    updater = linked_updater(stock, source, gate)
    updater.cases = CaseCounts()
    interrupted_starts = []

    def choose(reason, first, current, mode, interrupted=None, low=False, partial=None, writer=False):
        app = deepcopy(source)
        m = app.mem
        retained = mode=="retained"
        if interrupted is not None:
            # Supply a fresh CPU. Exercise the native startup clear with
            # the outstanding transfer and either fresh or retained routes.
            m[CLEAR:WORK_END] = interrupted.mem[CLEAR:WORK_END]
            m[0xe820:0xe840] = interrupted.mem[0xe820:0xe840]
            m[0xf67f] = interrupted.mem[0xf67f]
            require(m[NATIVE["busy"]]==1 and m[app.done] in ((0,1) if writer else (0,)),
                    "expected outstanding transfer")
            app.entries.clear()
            app.clears.clear()
            app.register()
            require(not m[NATIVE["busy"]] and app.clears==[(CLEAR, WORK_END-CLEAR)],
                    "restart did not clear native state")
        if retained:
            # The fresh CPU sees the previous high memory, including normal
            # callbacks and consumed scratch. No new controller or decoder.
            m[FIRST:0x8eff] = interrupted.mem[FIRST:0x8eff]
            require(m[gate.active:0x8eff]==list(gate.template) and
                    m[gate.fallback:gate.active]==list(gate.quiet), "missing previous routes")
            if partial is not None:
                # Reproduce a stopped copy at every whole-word boundary.
                # Only a subsequent power callback is tested. No events
                # are delivered while destinations disagree.
                old, new, count = partial
                m[gate.active:0x8eff] = new[:count]+old[count:]
        if mode=="held" or retained:
            # Deliberately destroy controller, normal template and decoder.
            limit = app.bss if writer and retained else app.bss+BSS_WORDS
            m[FIRST:limit] = [0xffff]*(limit-FIRST)
        if mode=="bad-class":
            m[app.bss+2:app.bss+META] = [0xffff]*128
        if mode=="bad-sum":
            m[app.bss] ^= 1
        if mode!="valid":
            app.mapped.clear()
            app.stall = app.status_stall = 1
        if low:
            app.power_sample = 0x329
        app.down = first
        require(app.entries[0xe789]==gate.symbol["golden_reset"] and app.entries[0xe78c]==gate.symbol["golden_enter"]
                and app.entries[0x94ba]==app.process, "incorrect restart registrations")
        app.run(app.entries[0xe789])
        require(RESET in app.visited and m[gate.fallback:gate.active]==list(gate.quiet),
                "bad resident reset")
        require(app.button_reads==[first] and m[ALTERNATE]==(2 if retained else int(first)) and
                m[0x6d91]==BUFFER and not any(m[WORK:WORK+STATE]), "dirty counter RAM")
        require(m[gate.active:0x8eff]==list(gate.quiet if retained else gate.default),
                "reset returned with stale event handlers")
        # EXTERNAL events are simulated at the boundary only. The test
        # cannot establish atomicity during a real copy or reset.
        system_event(app,2,quiet=True,cause=0x8001)
        system_event(app,3,quiet=True)
        native = m[CLEAR:WORK_END]
        app.down = current
        old_call = app.call
        steps = []

        def call(target):
            if target==decoder.start:
                require(mode not in ("held","retained") and not steps, "decoder entered on held startup")
                sp = m[Y]
                require((m[AL], m[AH])==(FIRST, n) and
                        m[sp:sp+3]==[len(packed), app.bss, WORK], "wrong unpack arguments")
                decoder.mem = m
                decoder.ops = ram_code(m,decoder.ops)
                decoder.visited = Counter()
                decoder.run(decoder.start, budget=30000+2500*n)
                steps.append(decoder.visited.steps)
                require(m[Y]==sp and m[AL]==int(mode=="valid"), "decoder result mismatch")
                if m[AL]:
                    require(m[FIRST:FIRST+n]==expected, "decoded program differs from compiler output")
                    app.ops.update(ram_code(m,controller_ops))
            elif target==0x8d05:
                dst, src, count = m[AL], m[AH], m[m[Y]]
                require(mode=="valid" and steps and (dst, src, count)==
                        (gate.active, gate.normal, len(ROUTES)), "unauthorized route change")
                m[dst:dst+count] = m[src:src+count]
            elif target==0x8d0d:
                address, count = m[AL], m[m[Y]]
                require(not m[AH] and (address, count) in ((WORK, STATE), (app.bss, BSS_WORDS)),
                        "unexpected scratch clear")
                m[address:address+count] = [0]*count
            else:
                require(target in (BUTTON_GET, PIO_GET), "unexpected call from selector")
                old_call(target)

        def before_init(target):
            del app.call
            table = routes(symbols, gate, mode!="valid")
            require(m[gate.active:gate.active+len(ROUTES)]==table and target==table[0]
                    and len(steps)==int(mode not in ("held","retained"))
                    and app.button_reads==([first, current] if first and not retained else [first]),
                    "incorrect selector result")
            if mode!="valid":
                native[ALTERNATE-CLEAR] = 0
            require(m[CLEAR:WORK_END]==native and not any(m[app.bss:app.bss+BSS_WORDS]) and
                    m[gate.fallback:gate.active]==list(gate.quiet) and
                    m[app.limit+1:app.limit+1+len(gate.text)]==list(gate.text),
                    "selector damaged application state")
            if mode=="valid":
                print("Decoded",len(controller_ops),"controller instructions from RAM after",
                      steps[0], "simulated decoder instructions.")
                # Both stress runs start at the very same indirect call.
                from pr03_reboot import stall
                for channel in ("reader", "status"):
                    old = deepcopy(app)
                    stall(old, channel, 1, lambda: old.run(target))
                    interrupted_starts.append(old)

        app.call = call
        app.first = before_init
        m[AL] = reason
        app.run(app.entries[0xe78c])
        require(not hasattr(app,"first") and gate.symbol["golden_enter"] in app.visited and
                app.button_reads==([first,current] if first and not retained else [first]), "unexpected resampling")
        app.check_bounds()
        app.check_tables()
        return app

    for reason in (0, 1, 2, 3, 4, 0xffff):
        for first in (False, True):
            for current in (False, True):
                if first and current and reason in (0, 1, 4):
                    exercise_rescue(choose(reason, first, current, "held"), gate, reason, updater)
                else:
                    # A short decoder refusal proves the non-gesture entered
                    # the normal path without decoding the full input 21 times.
                    choose(reason, first, current, "bad-class")
    exercise_rescue(choose(0, True, True, "held", low=True), gate, 0, updater, low=True)
    print("24 selector combinations verified. Three held starts skipped missing controller and decoder.")
    exercise_rescue(choose(0, False, False, "bad-class"), gate, 0, updater)
    exercise_rescue(choose(0, False, False, "bad-sum"), gate, 0, updater)
    require(sum(updater.cases.values())==480, "incomplete quiet selection coverage")
    print("Two decoder refusals, five repeat initializations and 480 updater cases passed.")
    normal = choose(0, False, False, "valid")
    check_loaded_words(normal,gate)
    from pr03_reboot import window
    require(len(interrupted_starts)==2, "missing normal stall controls")
    quiet_reader = None
    for interrupted in interrupted_starts:
        held = choose(4, True, True, "held", interrupted)
        exercise_rescue(held, gate, 4, updater)
        require(window(held)==window(interrupted), "restart changed the stalled peripheral")
        if interrupted is interrupted_starts[0]:
            # The first stalled initialization is the reader. Retain the
            # actual paired, held-button recovery session for Settings.
            quiet_reader = held
        for pressed in (False, True):
            previous = choose(4, pressed, pressed, "retained", interrupted)
            exercise_rescue(previous, gate, 4, updater)
            require(window(previous)==window(interrupted) and
                    previous.mem[previous.bss:previous.bss+BSS_WORDS]==[0]*BSS_WORDS,
                    "retained reset touched stalled peripheral or left dirty timers")
    # The quiet initializer is stored before the first normal table
    # change. A power restart must also handle the reverse transition.
    for old, new in ((gate.quiet,gate.template), (gate.template,gate.quiet)):
        for count in range(len(ROUTES)+1):
            test = choose(4, False, False, "retained", interrupted_starts[0],
                          partial=(old,new,count))
            require(test.registration==(281,test.services) and
                    not test.transfers and not test.status_calls and not test.status_sent and
                    not test.edges and not test.errors and window(test)==window(interrupted_starts[0]),
                    "mixed callback table did not restart quietly")
    print("34 whole-word table transition cases reached quiet registration after a supplied restart.")
    require(len(updater.cases)==8 and set(updater.cases.values())=={132},
            "incomplete selection or retry coverage")
    print("Fresh and retained warm re-entry after reader and light stalls passed 576 additional cases.")
    print("1056 selection cases across 33 connections. 132 successful same-link retries.")
    require(normal.registration==(316, normal.services) and normal.transfers==30 and
            normal.status_sent==3 and not normal.errors, "failed normal startup after decode")
    normal.check_bounds()
    normal.check_tables()
    print("Normal simulated startup after unpack registered 316 words. No loader or flash.")
    require(modeled<=limit, "packed estimate exceeds the optimistic storage limit")
    if survey:
        from pr03_survey import check_survey
        cuts = check_survey(stock,normal,gate,quiet_reader)
        require(len(cuts)==78 and sum(bool(overwrite) for overwrite,_ in cuts)==30,
                "incomplete NFC-V survey interruption coverage")
    else:
        # The packed writer runs after the normal controller has consumed
        # its decoder. Supply a new CPU at each checkpoint. In the retained
        # branch start with the actual writer state and the previous routes.
        from pr03_interrupt import packed_checkpoints
        from pr03_radio import bind_radio
        from pr03_writer import INVENTORY
        writing = deepcopy(normal)
        writing.expected_registration = (316,writing.services)
        writing.mem[writing.platform+2] = INVENTORY
        bind_radio(writing)
        writing.advertise()
        writing.open_att()
        writing.open_link()
        writing.pair()
        require(writing.live_owner(),"missing writer connection")
        cuts = packed_checkpoints(stock,writing)
    updater.cases.clear()
    for (overwrite,label),old in cuts.items():
        name = ("overwrite " if overwrite else "blank ")+label
        require(old.mem[symbols["port_state"]]==1 and old.mem[symbols["writer"]] and
                old.mem[symbols["in_tick"]], "missing live reservation at "+name)
        for mode in ("held", "retained"):
            held = mode=="held"
            test = choose(4, held, held, mode, old, writer=True)
            require(not any(test.mem[test.bss:test.bss+BSS_WORDS]) and
                    test.registration==(281,test.services) and window(test)==window(old),
                    "writer state survived recovery at "+name)
            exercise_rescue(test,gate,4,updater)
            require(window(test)==window(old) and not test.mem[symbols["timer"]] and
                    not test.mem[symbols["port_state"]] and not test.mem[symbols["writer"]],
                    "writer resumed after recovery at "+name)
    # Each point gets two restarts, three connections and four link variants
    # per selection outcome. The eight outcomes include failed selections.
    require(len(updater.cases)==8 and set(updater.cases.values())=={24*len(cuts)},
            "missing interrupted writer update cases")
    print(len(cuts),"packed writer checkpoints passed",2*len(cuts),
          "supplied restarts and",sum(updater.cases.values()),"selection cases.")
    if not survey:
        check_normal(stock, normal, gate, fixtures)


def check_reports(stock, source):
    """Read the actual service after native game events, with no writer."""
    from copy import deepcopy
    from pr03_start import Shutdown
    from pr03_update import ACCESS, CID, READ, REPLY
    from pr03_writer import BLANK, sticker
    from pr03_antenna import BUFFER

    class Diagnostics(Shutdown):
        now = 9

        def call(self, target):
            m,s,sp = self.mem,self.symbol,self.mem[Y]
            if target==s["golden_csr_now"]:
                m[AH],m[AL] = divmod(self.now,65536)
            elif target==s["memcpy"]:
                dst,src,n = m[AL],m[AH],m[sp]
                require(src==s["report"] and n==14 and sp<=dst<=STACK-n,
                        "bad inventory response buffer")
                m[dst:dst+n] = m[src:src+n]
            elif target==REPLY and m[AH]==59:
                status,n,data = m[sp:sp+3]
                require(m[AL]==CID and not status and n==14 and sp<=data<=STACK-14,
                        "wrong inventory ATT reply")
                self.log.append(bytes(m[data:data+n]))
            else:
                super().call(target)

    reader = Diagnostics(stock,source)
    scan = deepcopy(source)
    m,s = scan.mem,scan.symbol
    scan.cards = [[] for _ in range(5)]
    seq = s["sequence"]
    m[seq] = 65534
    missing = (255,0)
    reports = []
    def expect(number, positions, now=9):
        reader.now = now
        before = m[BUFFER:BUFFER+1760]
        reader.start(ram=m)
        reader.event(ACCESS,59,READ)
        packet = bytes([0x47,3,number>>8,number&255] +
                       [b for pos in range(5) for b in positions.get(pos,missing)])
        require(s["board_read_report"] in reader.visited and reader.log==[packet] and m[seq]==number and m[BUFFER:BUFFER+1760]==before and
                not reader.actions and not m[s["port_state"]] and not m[s["timer"]],
                f"wrong read-only slot report {reader.log} vs {packet}")
        reports.append(reader.log[0])

    expect(65534,{})
    scan.cards[1]=[bytes([0xaa,i,0,100+i,1,2,3,4,5,i]) for i in range(2)]
    scan.cards[4]=[bytes([0xaa,0,0,22,1,2,3,4,5,6])]
    scan.check_mask(31)
    originals={0:(0,0),1:(2,64),2:(0,0),3:(0,0),4:(1,64)}
    expect(65535,originals)
    expect(65535,originals,3008)
    expect(65535,{},3009)
    scan.check_mask(8)
    expect(0,{1:(2,64)})
    scan.cards[1]=scan.cards[4]=[]
    for slot in range(5):
        scan.scan_sticker(sticker(22),slot,22)
        expect(slot+1,{slot:(1,8)})
    scan.playing = scan.present = True
    scan.request(0xa1,4)
    for k,card in enumerate((22,0,189)):
        scan.slot = 2
        scan.storage = sticker(card) if card else BLANK.copy()
        scan.expire()
        expect(6+k,{2:(1,8) if card else (0,0)})
    # Test the observation boundary separately from the RF model. PR03
    # presents counts in reverse slot order, followed by one result each.
    # A nonzero count does not make a failed inventory a successful one.
    def observe(counts, results, mapped=0, mask=31, start=9, elapsed=0):
        m[AH],m[AL] = divmod(start,65536)
        scan.run(s["board_pr03_scan_start"])
        now = (start+elapsed)&0xffffffff
        m[BUFFER:BUFFER+10] = counts+results
        m[AL],m[AH],m[Y] = BUFFER,mask,STACK-3
        m[STACK-3:STACK] = [mapped,now>>16,now&65535]
        scan.run(s["board_pr03_observe"])
        require(m[Y]==STACK-3 and m[BUFFER:BUFFER+10]==counts+results,
                "observation changed native results or stack")
        m[Y] = STACK
        return now

    error = (254,0)
    observe([1,0,2,36,35],[0xa003,0x900,0,0,0xa006],mapped=4)
    expect(9,{i:error for i in range(5)})
    observe([0,35,1,0,0],[0,0,0,0xa003,0],mapped=5)
    expect(10,{0:(0,0),1:(0,0),2:(1,8),3:(35,64),4:error})
    for mask in (0,32,65535):
        observe([1]*5,[0]*5,mask=mask)
        expect(10,{})
    for age in (2999,3000):
        now = observe([1]*5,[0]*5,mask=1,start=0xffffff00,elapsed=age)
        expect(11,{4:(1,64)} if age<3000 else {},now)
    print("GATT reports rejected inconsistent counts, errors, invalid masks and stale scans across wrap.")
    print("Native five-slot reports passed GATT reads, stack count, age, partial scans,")
    print("all five sticker positions, sequence wrap, removal and recurring scans.")
    return reports


def check_port(stock, source):
    """The requested owner and SDK connection are independent inputs."""
    from pr03_start import Shutdown
    from pr03_radio import mailbox
    from pr03_update import ACCESS, CURRENT, READ, WRITE, COMPLETE
    s = source.symbol
    state, game, pending = s["port_state"], s["game_scan"], s["pr03_update_pending"]
    own, close, claim = (s["golden_pr03_"+name] for name in ("owns","release","exclusive"))
    test = Shutdown(stock, source)
    test.start(ram=source.mem.copy())
    m = test.mem
    for port in (0, 1, 2, 0xffff):
        for active in (0, 1):
            for blocked in (0, 1):
                m[state], m[game], m[pending] = port, active, blocked
                before = mailbox(test)
                test.run(own)
                expected = (port,active,blocked) in ((0,1,0), (1,0,0))
                require(m[AL]==int(expected) and m[Y]==STACK and mailbox(test)==before,
                        "shared port granted the wrong caller")
    for active in (0, 1):
        m[game],m[pending],m[state] = active,0,1-active
        for ok in (1, 0, 1):
            m[AL] = ok
            test.run(close)
            if not ok:
                require(m[state]==2, "bad restore left port available")
        m[AL] = 0
        test.run(claim)
        require(m[state]==2 and m[Y]==STACK, "release cleared lost port state")

    command = [1,1,0,0,0,1,0,22,2]
    for key in ("game_scan", "pr03_busy", "pr03_done", "port_state"):
        memory = source.mem.copy()
        memory[s[key]] = 2 if key=="port_state" else 1
        busy = bool(memory[s["pr03_busy"]])
        test.actions.clear()
        test.start(busy=busy, ram=memory)
        before = mailbox(test)
        before_state = memory[s["state"]:s["state"]+186]
        test.command(command)
        require(test.log==[("reply",0xa03,())] and not memory[s["timer"]] and
                memory[s["state"]:s["state"]+186]==before_state and not test.actions and
                memory[s["port_state"]]==(2 if key=="port_state" else 0)
                and mailbox(test)==before, f"writer touched a contested port on {key}")
        if key!="port_state":
            # Only the independent simulator input changes. The link,
            # owner generation and request number remain the same.
            saved = memory.copy()
            memory[s[key]] = 0
            test.command(command)
            require(test.log==[("reply",0,())] and memory[state]==1 and
                    test.actions==[("exclusive",1),"schedule"] and memory[s["timer"]]==88,
                    "writer could not retry after the port became idle")
            memory = saved
        for accepted in (False, True):
            test.start(accepted=accepted, busy=busy, ram=memory.copy())
            for event in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
                test.event(*event)
                require(mailbox(test)==before, "update disturbed an occupied port")
            require(test.log[-1]==("reset request" if accepted else "ordinary"),
                    "reader contention affected update selection")
    print("16 access decisions and two failed releases passed with compiled ownership callbacks.")
    print("Four busy writer requests refused. Three same-session retries and eight update handoffs passed.")


def check_normal(stock, app, gate, fixtures):
    """Exercise the registered event handler after actual XAP expansion."""
    from copy import deepcopy
    from pr03_button import handoff
    from pr03_radio import bind_radio, check_register_path
    from pr03_start import Shutdown, check_catalog_commands
    from pr03_writer import check_writer_timer, check_slot_paths

    app.expected_registration = (316,app.services)
    unbound = deepcopy(app)
    unbound.advertise()
    unbound.open_att()
    unbound.open_link()
    unbound.pair()
    require(not unbound.live_owner(), "missing board callbacks granted write access")

    # Only the inventory and analogue settings are supplied by the fixture.
    app.mem[app.platform+2] = 0x7101
    bind_radio(app)
    app.advertise()
    app.open_att()
    app.open_link()
    app.pair()
    require(app.live_owner() and app.mem[app.symbol["caps"]]==0x3000 and
            app.mem[gate.active:gate.active+len(ROUTES)]==list(gate.template) and
            {gate.symbol["golden_event"], gate.symbol["golden_table"],
             app.symbol["golden_pr03_event"],app.symbol["golden_pr03_database"]}<=app.visited,
            "expanded controller not reached through resident entries")
    app.check_tables()
    app.check_bounds()
    updater = Shutdown(stock,app)
    count = 0

    def update(test):
        nonlocal count
        for busy in (False, True):
            for accepted in (False, True):
                attempt = deepcopy(test)
                attempt.mem[0x6e12] = int(busy)
                updater.power_calls.clear()
                handoff(attempt, updater, accepted=accepted, busy=busy)
                require({app.process, app.symbol["golden_pr03_event"]}<=updater.visited and
                        updater.power_calls==([gate.template[-2],gate.template[-1]] if accepted else [])
                        and attempt.mem[gate.active:gate.active+len(ROUTES)]==list(gate.template),
                        "normal update lost resident dispatch")
                count += 1

    update(unbound)
    update(app)
    check_port(stock, app)
    check_system_inputs(stock, app)
    check_reports(stock, app)
    check_catalog_commands(app,updater)
    check_register_path(stock,app,Shutdown,fixtures)
    check_slot_paths(app, update)
    check_writer_timer(stock,app,Shutdown,fixtures)
    print("Expanded controller passed",count,"normal or faulted handoffs through resident events.")
