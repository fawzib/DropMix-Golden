"""A single PR03 and Golden address space for the offline startup test.

The linker consumes only the local controller, application adapter and
verified A05 references. The Settings program stays in the existing replay.
No modified application file, boot records, installation or device access.
"""
from copy import deepcopy
import re
import shutil
import struct

from check_firmware import ROOT, XAP
from golden_service import service_words
from xap_objects import packed_catalog
from pr03_antenna import BOOT, BUFFER, CONTEXT, DISPATCH, FIELD, NOTIFY, TIMER_CREATE, TIMER_DELETE
from pr03_button import (ALTERNATE, BUTTON_GET, BUTTON_INIT, HANDLERS, INIT, RESET,
                         STATUS_MODE, ADVERTISE, CONNECT, CANCEL_CONNECT, ButtonReplay, handoff)
from pr03_play import AH, AL, STACK, Y, instructions, ram_code, require
from pr03_recovery import STATUS_INIT
from pr03_lights import LightRoute, check_display
from pr03_radio import bind_radio, RadioPath, check_register_path, SURVEY_PROFILE
from pr03_writer import ScanModel, TIMED_BODIES, check_slot_paths, check_writer_timer, sticker
from pr03_update import (LinkedCode, UpdateReplay, PROCESS, EVENT, ACCESS, READ, WRITE,
                         REPLY, CID, EXTENSION, COMPLETE, LOCAL, REMOTE, DISCONNECT)

# Names and instruction references are local to the verified application.
NATIVE = dict(status_send=0x13f2, idle_lights=0x2767, activity=0xb6a, game_edge=0x2810, game_press=BUTTON_GET, event=PROCESS, update_pending=0x6cc1, game_state=0x6de0,
              remote=0x6de1, cid=0x6de6, game_cid=0x6e18,
              reset=RESET, init=INIT, pressed=BUTTON_GET, early_press=ALTERNATE,
              bus_init=0x13c4, outputs_init=0x2a43, power_reader=0x2a69, power_lights=0x2a6f, reader_init=BOOT,
              status_init=STATUS_INIT, button_init=BUTTON_INIT,
              status_mode=STATUS_MODE, dispatch=DISPATCH, context=CONTEXT, slots=BUFFER,
              slot_count=0x6d0a, slot_result=0x6d0c, wire=0x6d10,
              field=FIELD, notify=NOTIFY, io_low=0x3c33, io_high=0x3c2f, submit=0x1507,
              select=0x1c8e, settle=0x1bdc, busy=0x6e12, done=0xe823,
              tx=0xe834, length=0xe820, options=0xe83f, rx=0xe828)
SITES = dict(status_send=(0x26e4,), field=(0x1633,), notify=(0x1d73,), idle_lights=(0xb9f,), game_edge=(0x704,), game_press=(0x1eae,),
             reset=(HANDLERS["AppPowerOnReset"][0],), init=(HANDLERS["AppInit"][0],),
             bus_init=(0x59b,), outputs_init=(0x5a5,), power_reader=(0xc9c,), power_lights=(0xc9f,),
             reader_init=(0x5b0,0xc8e), status_init=(0x5ba,), button_init=(0x5c4,),
             status_mode=(0x5da,0x5dd,0x620,0x800,0x8e6,0xc23,0xc43,0xc46,0xc80),
             dispatch=(0x1e0e,), event=(HANDLERS["AppProcessLmEvent"][0],))
ENTRY = {"golden_pr03_"+key for key in SITES} | {
    "golden_pr03_database","golden_pr03_current","golden_pr03_empty"}
BODIES = ENTRY | TIMED_BODIES | {"golden_csr_recovery_boot","golden_csr_reader_allowed",
                  "same_remote","revoke","same_game","current_link","golden_csr_consumes_button","board_game_button","board_nfc_stopped","golden_csr_quiesce","board_tick",
                  "golden_begin","known_id","valid_octets","apply_command","configure","board_catalog_id",
                  "board_enable_nfc","u16","end","golden_contact",
                  "golden_csr_start","board_init_slrc610","start","board_status","put16",
                  "board_writer_read","board_writer_write","golden_cancel","board_owner_lost",
                  "golden_csr_install","golden_csr_handles_lm","golden_csr_dispatch",
                  "golden_csr_access","schedule","board_writer_active","sample","board_writer_live",
                  "board_slrc610_ready","board_writer_bind","board_begin_play","golden_equal",
                  "golden_csr_run_reader","board_reader_blocked","board_reader_fault",
                  "board_prepare_update","board_disconnected","invalidate_game","clear_report",
                  "allow_status","golden_pr03_light","shared_io","golden_pr03_register","golden_pr03_bus_lost",
                  "golden_csr_now",
                  "golden_pr03_window","direct_exchange","read_reg","send_reg","live",
                  "board_frame_live","board_frame_cleanup","matches","check_regs","reply_length",
                  "board_frame_slot","restore_mode","load_mode","reader_settings","put","check","port","quiet","idle_reader"}
IMPORTS = {"PanicReadAppPanic","PanicReadFwFault"}
FIRST = 0x6fd2
# The direct controller has no portable bus, command or mode pointers.
# Runtime uses 366 words after dropping the duplicate modem snapshot.
# Startup shares that range and needs its metadata, decoder and route table.
# Decoder parameters, XAP routine and normal callback table. The linker
# separately checks that all runtime globals fit after this area is cleared.
DEFAULT_BSS = 130+227+16
BSS_WORDS = DEFAULT_BSS
TIMER_BASE = 0x6598
OLD_WORDS = 18+18  # antenna snapshot and scan state in the optional workspace
# Standalone reference application space. No flash or bootloader layout.
SCRIPT = """
OUTPUT_ARCH(xap2+)
$CODE$ = 0x80000000;
PROVIDE(golden_pr03_owns = 0);
PROVIDE(golden_pr03_release = 0);
PROVIDE(golden_pr03_inventory = 0);
PROVIDE(golden_pr03_exclusive = 0);
PROVIDE($XAP_AH = 0xFFE0);
PROVIDE($XAP_AL = 0xFFE1);
PROVIDE($XAP_UXL = 0xFFE3);
PROVIDE($XAP_UY = 0xFFE4);
SECTIONS {
 . = 0x4fd2;
 .text : AT(ADDR(.text) + $CODE$) { *(.text) *(.text.*) }
 after_program = . + 0x2001 ;
 .catalog 0x6e63 : {
   *(.rodata.gaps.*)
   *(.rodata.golden_pr03_platform) *(.data.golden_pr03_platform)
   . = . + 2; /* Retain the 281-word footprint of the original table. */
 }
 . = after_program ;
 .rodata : { *(.rodata) *(.rodata.*) *(CONST) *(CONST.*) }
 .bss : { golden_pr03_bss = . ; *(.bss) *(.bss.*) *(COMMON)
          . = state_words; }
 .data : {
   KEEP(*(.data.golden_pr03_services)) *(.data) *(.data.*)
   golden_pr03_radio = golden_pr03_default; golden_pr03_type5 = . ; . = . + 18;
 }
 guard_end = . ;
}
"""


def reference_startup(out, cc, invoke, binary, stock, required, layout, planned, fixtures=None,
                      packing=False, survey=False):
    require(layout[3].end==FIRST and planned==41, "unexpected PR03 data or service size")
    source = "firmware/pr03_start.c"
    shutil.copyfile(ROOT/source,out/source)
    shutil.copyfile(ROOT/"firmware/golden_service.inc",out/"firmware/golden_service.inc")
    # Keep the portable register and full-frame transports available to
    # the standalone links. Only this adapter binds the fixed PR03 port.
    common = (*XAP,"-nostdinc","-Itest","-DGOLDEN_MAPPED_ONLY=1")
    invoke(cc,*common,f"-DGOLDEN_PR03_STATE_WORDS={BSS_WORDS}",
           "-c",source,"-o","app.o")
    invoke(cc,*common,"-DGOLDEN_PR03_DIRECT=1","-c","firmware/slrc610.c","-o","direct.o")
    invoke(binary("ld"),"-r","-T","arch.ld","-o","quiet.o","app.o","direct.o")
    defs = "".join(f"pr03_{key} = {v:#x};\n" for key,v in NATIVE.items())
    (out/"quiet.ld").write_text(f"state_words = {BSS_WORDS};\n"+SCRIPT+defs,encoding="ascii")
    elf = out/"quiet.elf"
    # Discovery supplies the record directly. The independent resolver
    # accepts a preclassified Field and is only needed in the other build.
    # The combined build uses the fixed controller. Remove the portable
    # transport roots, then verify the linker discarded them all.
    roots = sorted((set(required)-{"board_game_resolve","golden_csr_mailbox_attach",
                                  "slrc610_attach_mode","slrc610_window","slrc610_attach",
                                  "slrc610_bus_lost","slrc610_exchange","slrc610_faulted"})|ENTRY|
                   {"golden_pr03_timers","golden_pr03_light","golden_pr03_default"})
    result = invoke(binary("ld"),"-L.","-T","quiet.ld","--just-symbols=rom_img.elf",
                    "--gc-sections",*("-u"+key for key in roots),"quiet.o","modules.o",
                    "-lgatt_lib_ram","libgcc.a","-Map=quiet.map","-o",elf.name)
    require(not result.stderr, "unexpected application adapter linker warning")

    def run(tool,*args):
        return invoke(binary(tool),*args).stdout

    names = run("nm",elf.name)
    require(set(re.findall(r"^\s+U (\S+)$",names,re.M))=={"persistent_mem","ptest_slut"},
            "unexpected application imports")
    symbols = {k:int(a,16) for a,k in re.findall(r"^([0-9a-f]+) \w (\w+)$",names,re.M)}
    require(not any(name.startswith("slrc610_") for name in symbols),
            "portable transport retained in direct application")
    require(set(roots)|{"golden_tick","board_writer_write","board_game_discover_v",
                        "golden_pr03_register","golden_pr03_radio","golden_csr_handles_lm"} <= symbols.keys(),
            "mapped controller was not retained")
    total, limit = storage_report(layout,elf,run,symbols)
    if packing:
        from pr03_packing import check_packing
        check_packing(out,cc,invoke,binary,run,stock,roots,layout,fixtures,survey=survey)
    check_start(stock,elf,run,symbols,fixtures)


def storage_report(layout, elf, run, symbols):
    """Account for loaded words once. Keep RAM and NVM results separate."""
    from check_pr03 import contiguous_limit
    loaded = {}
    lines = run("objdump","-h",elf.name).splitlines()
    for i,line in enumerate(lines):
        row = line.split()
        if len(row)<6 or not row[0].isdigit() or "ALLOC" not in lines[i+1]:
            continue
        section = row[1]
        if section in (".bss",".workspace"):
            require("LOAD" not in lines[i+1],"workspace became initialized data")
            continue
        require(section not in loaded and "LOAD" in lines[i+1],"unexpected allocated section")
        loaded[section] = int(row[2],16)
    require(set(loaded)=={".text",".rodata",".catalog",".data"} and loaded[".catalog"]==281,
            "unaccounted application payload")
    # The new catalog replaces 281 initialized stock words. The relocated
    # database occupies real space in .data and must still be counted.
    extra = sum(loaded.values())-loaded[".catalog"]
    require(extra==symbols["guard_end"]-FIRST-BSS_WORDS-1,
            "loaded sections disagree with application RAM ranges")
    stock_bytes = layout[-1].offset + layout[-1].length
    total = stock_bytes+2*extra
    limit = contiguous_limit()
    print(f"PR03 packed {stock_bytes} bytes plus {extra} loaded words gives at least {total} bytes.")
    print(f"Contiguous 64 KiB EEPROM model: {limit} bytes maximum, {limit-total:+d} bytes",
          "OVER LIMIT" if total>limit else "before additional reservations, fit unproven")
    return total, limit


# Logical device callbacks in the simulated platform only. None of these
# input values can be submitted to a real transport.
EXCLUSIVE = 0x7102



# SDK layouts are checked in the A05 width object. The synthetic peer
# occupies five words. No real address or stored pairing material is used.
ATT_OPEN,LINK,PAIRED = 0xa82,0x3e,0xac0
ADDRESS = (1,0,9,10,11)
OTHER = (1,0,9,10,12)
HCI = 0x123
BOND_WORDS = 0x6df1
SESSION = ((0x3c2f,0x3c37),(0x1b40,0x1b51),(0x2a69,0x2a6f),(0x7d9,0x803),(0x8ab,0x8ec),(0xbdf,0xc0c),(0x11ba,0x11c4),
           (0x334e,0x3354),(0x2bfd,0x2c1d),(0xb90,0xbd3),(0x6d7,0x727),(0x8ec,0x949),(0x9ff,0xa2e),(0xa5b,0xa6b),(0x1e3d,0x1e64))


class StructureCopies:
    def copy_struct(self, src, dst, count):
        if count==5 and src==EVENT+1 and dst in (0x6de1,BOND_WORDS):
            self.mem[dst:dst+count] = self.mem[src:src+count]
            return
        if (src,dst,count)==(0x6d94,BOND_WORDS,15):
            require(not any(self.mem[src:src+count]), "nonempty synthetic profile")
            self.mem[dst:dst+count] = [0]*count
            return
        require((src,dst,count)==(self.symbol["golden_pr03_platform"],self.symbol["io"],11) or
                (src==self.symbol["peer"] and count==6 and self.mem[Y]<=dst<=STACK-6),
                "unexpected platform or peer copy")
        self.mem[dst:dst+count] = self.mem[src:src+count]


class Combined(StructureCopies, ButtonReplay):
    bodies = BODIES
    vector_sites = {}
    system_callback = HANDLERS["AppProcessSystemEvent"][1]

    def callback(self, name):
        return self.symbol["golden_pr03_"+name]

    def __init__(self, apk, elf, run, symbols):
        def receive(table, tail, constants):
            require(table.readonly and len(table)==562 and tail.readonly and
                    constants.readonly, "invalid native table or data")
            self.native_tail = struct.unpack(">86H",tail)
            self.constants = struct.unpack(">206H",constants)
            for start,values in ((0x6f7c,self.native_tail),(0x64be,self.constants)):
                end = start+len(values)
                require(all(x in (0,y) for x,y in zip(self.mem[start:end],values)),
                        "conflicting initial PR03 data")
                self.mem[start:end] = values
            require(bytes(table[130:148])==b"C3410_CSR_GTR_PR03", "PR03 revision moved")
            self.native = list(struct.unpack(">281H",table))

        super().__init__(apk,database=receive)
        self.ops.update(instructions(self.raw,self.base,SESSION))
        require(self.ops[0xb67][4]==NATIVE["activity"] and
                self.ops[0xb9f][4]==NATIVE["idle_lights"] and
                self.ops[0x708][3]==3 and self.ops[0x709][4]==0x726,
                "native inactivity timer or button ignore path moved")
        require(self.ops[0x8f9][3]==NATIVE["cid"] and self.ops[0x8fd][3]==NATIVE["remote"] and
                self.ops[0x1e16][3]==NATIVE["game_cid"] and self.ops[0xc13][3]==NATIVE["game_state"]
                and self.ops[0xa17][3]==4 and self.ops[0xa18][4]==0xc0c,
                "unexpected game connection statements")
        self.services = symbols["golden_pr03_services"]
        self.pool = symbols["golden_pr03_timers"]
        self.timer_init = []
        self.stops = []
        self.deleted = []
        self.link_timers = {}
        require(self.ops[0xc0b][1]==0xe2 and self.ops[0xc0b][3]==0 and
                self.ops[0xd01][4]==0xe4a0,"connection cleanup or reset callback moved")
        for site,name,value in ((0x13f5,"io_low",0),(0x13f7,"io_high",1)):
            start = NATIVE[name]
            require(self.ops[site][4]==start and
                    self.ops[start][1:4]==(0x14,AL,value) and
                    self.ops[start+1][1:4]==(0x25,AL,0xf67f) and
                    self.ops[start+3][1:4:2]==(0xe2,0), "unexpected request preparation")
            self.leaf_returns.add(start+3)
        self.leaf_returns.add(0xc0b)
        self.native_edges = 0
        # Inspect every pair including possible wider immediate suffixes.
        # Only the native getter loads this range directly. This check
        # cannot exclude computed pointers or references from the ROM.
        hits = []
        for offset in range(0,len(self.raw)-2,2):
            high,prefix,low = struct.unpack_from(">bBb",self.raw,offset)
            if not prefix and 0x6e63<=((high*256+low)&0xffff)<0x6f7c:
                hits.append(self.base+offset//2)
        require(hits==[0x573], "unexpected direct database address")
        self.catalog = list(struct.unpack(">268H",packed_catalog(ROOT/"firmware/catalog.inc")))
        linked = LinkedCode(elf,run,self.bodies,IMPORTS)
        self.symbol = symbols
        self.reads = []
        self.diagnostic = ((0,0),(0,0))
        self.entries = {}
        require(self.ops[0x582][3]==10 and self.ops[0x583][3]==0x6598 and
                self.ops[0x585][4]==0xdfaa and 0x6598+10*6==CONTEXT and
                self.ops[0x570][3]==281 and self.ops[0x573][3]==0x6e63 and
                0x6e63+281==0x6f7c, "changed timer or service boundary")
        self.clears = []
        self.bss = symbols["golden_pr03_bss"]
        self.limit = symbols["guard_end"]
        self.margin = 0x8f00-1-self.limit
        require(self.margin>=0, "mapped controller exceeds reference space")
        self.mapped = {symbols[key] for key in self.bodies-{"golden_csr_now"}}
        require(not self.ops.keys() & linked.ops.keys(), "application program overlap")
        self.leaf_returns.update(pc for pc,ins in linked.ops.items() if ins[1]==0xe2 and ins[3]==0)
        self.stack_returns = set()
        for pc,ins in linked.ops.items():
            if ins[1]==0xe3 and ins[3]==0xfffe:
                require(linked.ops[pc-1][1:3]==(0x3c,Y), "unexpected stack return")
                self.stack_returns.add(pc)
        self.load_sections(elf,run)
        self.ops.update(linked.ops)
        self.platform = symbols["golden_pr03_platform"]
        direct = bool(self.vector_sites)
        exclusive, owns, release = (symbols["golden_pr03_"+op] if direct else 0
                                    for op in ("exclusive","owns","release"))
        require(self.platform==0x6f6f and
                self.mem[self.platform:0x6f7c]==[0x3000,0,symbols.get("golden_pr03_approve_v",0),symbols["golden_pr03_window"],0,0,exclusive,
                symbols["golden_pr03_light"],symbols["golden_pr03_current"],0,0,0,0],
                "incorrect compiled platform or padding")
        self.radio_profile = symbols["golden_pr03_radio"]
        self.type5 = symbols["golden_pr03_type5"]
        expected_profile=SURVEY_PROFILE if "golden_pr03_approve_v" in symbols else [0]*18
        require(self.type5+18==self.limit and self.mem[self.type5:self.limit]==expected_profile and
                self.radio_profile==symbols["golden_pr03_default"] and
                FIRST<=self.radio_profile<=self.bss-3 and
                self.mem[self.radio_profile:self.radio_profile+3]==[owns,symbols["configure"],release],
                "unexpected radio callback or linked tuning profile")
        require((self.done,self.tx,self.rx,self.tx+11)==tuple(NATIVE[k] for k in
                ("done","tx","rx","options")) and self.ops[0x1508][3]==NATIVE["busy"] and
                self.ops[0x150f][4]==0x3c86 and self.ops[0x1517][1]==0xf,
                "unexpected peripheral map or submission routine")
        self.suffix = service_words()
        require(self.bss<=self.pool<=self.bss+BSS_WORDS-66 and
                self.bss+BSS_WORDS<=self.services<=self.limit-316 and
                self.mem[self.services:self.services+316]==self.candidate+self.suffix and
                self.mem[0x6e63:0x6f6f]==self.catalog,
                "Golden database or timer pool misplaced")
        self.bind(elf.parent,run)
        # A simulated loader provides initialized data, leaving dirty BSS.
        self.mem[self.bss:self.bss+BSS_WORDS] = [0xa55a]*BSS_WORDS
        self.mem[self.limit] = 0xbeef
        self.mem[0x658c:0x6e63] = [0x5aa5]*0x8d7
        if not self.vector_sites:
            self.register()

    def register(self):
        # In the resident link even the first startup sees only compressed
        # text. Register after loading, never while the ELF is still present.
        self.run(0x3bf6,0x3c0e)  # stop before the next SDK registration
        require(self.mem[Y]==STACK-2 and self.entries=={
            0xe789:self.callback("reset"),0xe78c:self.callback("init"),
            0xe78f:self.system_callback}, "unexpected callback pair")
        # Check the later LM registration independently of SDK initialization.
        self.run(0x3c22,0x3c26)
        self.process = self.entries[0x94ba]
        require(self.mem[Y]==STACK-2 and self.process==self.callback("event"),
                "incorrect LM handler")
        self.mem[Y] = STACK

    def load_sections(self, elf, run):
        data = elf.read_bytes()
        ends = {}
        listing = run("objdump","-h",elf.name).splitlines()
        for line_number,line in enumerate(listing):
            cols = line.split()
            if len(cols)<6 or not cols[0].isdigit() or cols[1]==".comment":
                continue
            name = cols[1]
            size,address,_,offset = (int(v,16) for v in cols[2:6])
            if name==".text":
                address += 0x2000
            fits = (address,size)==(0x6e63,281) if name==".catalog" else (
                FIRST<=address<address+size<=self.limit)
            if name==".workspace":
                # Only the opt-in timer-storage experiment has this section.
                fits = ((address,size)==(TIMER_BASE,OLD_WORDS) and
                        listing[line_number+1].strip()=="ALLOC" and
                        self.symbol["previous"]==TIMER_BASE and
                        self.symbol["game"]==TIMER_BASE+18 and TIMER_BASE+OLD_WORDS<=CONTEXT)
            require(name not in ends and fits,
                    "controller section outside reserved space")
            ends[name] = (address,address+size)
            if name not in (".bss",".workspace"):
                self.mem[address:address+size] = struct.unpack_from(f">{size}H",data,offset)
        if BSS_WORDS==DEFAULT_BSS-OLD_WORDS:
            require(ends.pop(".workspace",None)==(TIMER_BASE,TIMER_BASE+OLD_WORDS),
                    "retired timer workspace did not fit")
        require(set(ends)=={".text",".rodata",".bss",".data",".catalog"} and
                ends[".text"][0]==FIRST and ends[".text"][1]+1==ends[".rodata"][0] and
                ends[".rodata"][1]==self.bss and ends[".bss"]==(self.bss,self.bss+BSS_WORDS)
                and self.bss+BSS_WORDS==self.services and
                ends[".data"]==(self.services,self.limit), "controller layout mismatch")
        # Keep the original table local to the replay. The compiled prefix
        # must contain exactly the public revision change, also in quiet mode.
        start = self.services
        prefix = self.mem[start:start+281]
        require(prefix == [0]*72 + [0x4744,0x3031] + [0]*207, "unexpected service initializer")
        self.mem[start:start+72] = self.native[:72]
        self.mem[start+74:start+281] = self.native[74:]
        self.candidate = self.mem[start:start+281]
        current = struct.pack(">281H", *self.candidate)
        require(current[130:148] == b"C3410_CSR_GTR_GD01" and
                current.replace(b"C3410_CSR_GTR_GD01", b"C3410_CSR_GTR_PR03", 1) ==
                struct.pack(">281H", *self.native), "unexpected change outside public revision")

    def link_calls(self, folder, run, sites):
        """Assemble just the Golden call sites. No PR03 bytes enter this link."""
        bodies = {0x56d:"bra dm_database", 0x582:"ld AL,#11\nld AH,#dm_pool",
                  0x1779:"ld AL,@(6,Y)\nld AH,@(3,Y)\nbsr dm_empty"}
        targets = dict(database=self.callback("database"), pool=self.pool,
                       empty=self.symbol["golden_pr03_empty"])
        for name,locations in sites.items():
            if name in self.vector_sites:
                op, targets[name] = "bsr @", self.vector_sites[name]
            else:
                op = "ld AL,#" if name in ("reset","init","event","system") else "bsr "
                targets[name] = self.callback(name)
            for pc in locations:
                require(pc not in bodies, "duplicate Golden binding")
                bodies[pc] = op+"dm_"+name
        assembly = []
        script = ['OUTPUT_ARCH("xap2+")', "SECTIONS {"]
        for pc,body in sorted(bodies.items()):
            section = f".bind{pc:x}"
            assembly.append(f'.section {section},"ax"\n{body}\n')
            script.append(f"{section} {pc:#x} : AT(ADDR({section})+0x80000000) {{ *({section}) }}")
        script.append("}")
        script.extend(f"dm_{key} = {value:#x};" for key,value in targets.items())
        (folder/"calls.s").write_text("".join(assembly),encoding="ascii")
        (folder/"calls.ld").write_text("\n".join(script)+"\n",encoding="ascii")
        run("as","-Axap2+","-o","calls.o","calls.s")
        run("ld","-T","calls.ld","-o","calls.elf","calls.o")
        require(not run("nm","-u","calls.elf").strip(),"unresolved Golden callback")
        blob = (folder/"calls.elf").read_bytes()
        calls = {}
        for line in run("objdump","-h","calls.elf").splitlines():
            row = line.split()
            if len(row)<6 or not row[0].isdigit():
                continue
            size,pc,address,offset = (int(v,16) for v in row[2:6])
            require(row[1]==f".bind{pc:x}" and pc in bodies and pc not in calls and
                    address==0x80000000+pc and size=={0x582:3,0x1779:4}.get(pc,2) and
                    offset+2*size<=len(blob), "Golden callback moved or changed width")
            calls[pc] = blob[offset:offset+2*size]
        require(calls.keys()==bodies.keys(),"missing linked calls")
        return calls

    def bind(self, folder, run):
        sites_by_name = dict(SITES)
        if self.vector_sites:
            sites_by_name["system"] = (HANDLERS["AppProcessSystemEvent"][0],)
        calls = self.link_calls(folder,run,sites_by_name)
        # Start with the verified Settings program in volatile XAP memory.
        # Keep self.raw immutable for independent stock comparisons.
        first, end = self.base+0x2000, self.base+0x2000+len(self.raw)//2
        require((first,end)==(0x2008,0x64bd), "unexpected program limits")
        original = struct.unpack(f">{end-first}H",self.raw)
        require(all(x in (0,y) for x,y in zip(self.mem[first:end],original)),
                "program overlaps a replay fixture")
        self.mem[first:end] = original
        bound = set()

        def install(pc):
            data = calls.pop(pc)
            stop = pc+len(data)//2
            require(len(data)%2==0 and first<=pc+0x2000<stop+0x2000<=end and
                    bound.isdisjoint(range(pc,stop)), "incorrect binding extent")
            old = instructions(self.raw,self.base,[(pc,stop)])
            require(all(self.ops[p]==ins for p,ins in old.items()),
                    "binding does not cover whole stock instructions")
            for p in old:
                del self.ops[p]
            bound.update(range(pc,stop))
            self.mem[pc+0x2000:stop+0x2000] = struct.unpack(f">{stop-pc}H",data)
            result = instructions(data,pc,[(pc,stop)])
            self.ops.update(result)
            return result

        # The native call to the getter is too short for a direct binding.
        # Use a two-word tail branch at its only verified entry point.
        pc = 0x56d
        require(self.ops[0x5e5][4]==pc and self.ops[pc][0:2]==(pc+1,0x0b) and
                self.ops[pc+1][0:2]==(pc+2,0x27), "unexpected database getter")
        branch = install(pc)[pc]
        require(branch[1]==0xe0 and branch[4]==self.callback("database"),
                "database entry out of range")
        # Replace only the four words that supply the native empty status.
        # Preserve its preceding zero count and its own publication epilogue.
        # Supply the existing list and count pointers from this scan frame.
        require(self.ops[0x16b3][4]==0x1776 and self.ops[0x1643][3]==6 and
                self.ops[0x1645][1:4]==(0x23,AH,3) and
                self.ops[0x1776][1:4]==(0x14,AL,0) and
                self.ops[0x1777][1:4]==(0x25,AL,NATIVE["slot_count"]) and
                self.ops[0x1779][1:4]==(0x14,AL,0xa003) and
                self.ops[0x177b][1:4]==(0x25,AL,NATIVE["slot_result"]) and
                self.ops[0x177d][1:4]==(0x15,AL,NATIVE["slot_count"]),
                "unexpected native empty slot")
        hook = install(0x1779)
        require(hook[0x1779][1:4]==(0x17,AL,6) and hook[0x177a][1:4]==(0x13,AH,3) and
                hook[0x177b][1]==0x9c and hook[0x177b][4]==self.symbol["golden_pr03_empty"],
                "empty slot reference out of range")
        # Same TimerInit call, one more slot, dedicated zeroed storage.
        previous = {pc:self.ops[pc] for pc in (0x582,0x583)}
        timers = install(0x582)
        for pc,expected in ((0x582,11),(0x583,self.pool)):
            require(timers[pc][:3]==previous[pc][:3] and timers[pc][3]==expected,
                    "timer operand changed width or register")
        # Check the same two-word operand width and register as the input.
        for name,sites in sites_by_name.items():
            for pc in sites:
                old = self.ops[pc]
                registration = name in ("reset","init","event","system")
                idx = 3 if registration else 4
                native = HANDLERS["AppProcessSystemEvent"][1] if name=="system" else NATIVE[name]
                require(old[0]==pc+2 and old[1]==(0x14 if registration else 0x9c) and
                        old[idx]==native, f"wrong application reference {pc:x}")
                if name in self.vector_sites:
                    # The alternate reference build keeps one live table.
                    # Decode a same-width indirect call in the replay only.
                    require(not registration, "unexpected indirect registration")
                    address = self.vector_sites[name]
                    slot = install(pc)[pc]
                    require(slot[0]==old[0] and slot[1]==0x9d and slot[3]==address,
                            "unexpected indirect call operand")
                    continue
                target = self.callback(name)
                new = install(pc)[pc]
                require(new[idx]==target and new[:3]==old[:3],"application operand changed width")
        self.program = struct.pack(f">{end-first}H",*self.mem[first:end])
        changed = {self.base+i for i,word in enumerate(original)
                   if word!=self.mem[first+i]}
        require(not calls and changed<=bound and len(bound)==9+2*sum(map(len,sites_by_name.values())),
                "unaccounted change to the Settings program")
        self.bound_words = len(bound)
        self.changed_words = len(changed)
        # Dispatch only instructions decoded from their final RAM locations.
        self.ops = ram_code(self.mem,self.ops)

    def call(self, target):
        m,sp = self.mem,self.mem[Y]
        if target in self.mapped or target in (RESET,INIT,PROCESS):
            self.run(target)
        elif target in (0xe789,0xe78c,0xe78f,0x94ba):
            require(target not in self.entries, "duplicate registration")
            self.entries[target] = m[AL]
        elif target==self.symbol["golden_csr_now"]:
            m[AH],m[AL] = divmod(getattr(self,"scan_ms",9),65536)
        elif target==NATIVE["game_edge"]:
            # Bound the control at the native debounce routine. This test
            # verifies routing, it makes no assumptions about contact bounce.
            require(m[AL]==EVENT and not m[AH],"changed game switch callback")
            self.native_edges += 1
            m[AL] = 1
        elif target in (0x7f4,0x11ba,0x334e,0x2bfd,0x8ab,0x8bf,0xbdf):
            self.run(target)
        elif target==0x10a5:
            # Supply only a successful profile reload at the storage boundary.
            require(m[AL]==0x6d94,"unexpected storage input")
            m[AL] = 0
        elif target==DISCONNECT:
            self.stops.append((target,m[AL]))
        elif target==CANCEL_CONNECT:
            self.stops.append((target,))
        elif target==ADVERTISE and m[AL]==0:
            self.stops.append((target,m[AL],m[AH],m[sp]))
            m[AL] = 0
        elif target in (0x8ec,0xa5b,0x9ff,0x1e3d):
            self.run(target)
        elif target==0x949:
            # Native lookup result only. No device records read or derived.
            require(m[AL]==EVENT+1, "unexpected lookup")
            m[AL] = int(self.saved)
        elif target in (0x556,0x3290,0xea3,0xedf):
            # Leave profile and storage operations at the application boundary.
            m[AL] = 0
        elif target==0xfcc:
            require(not m[0x6dea] and m[AH]==BOND_WORDS, "unexpected new peer")
            m[AL] = 1
        elif target==0x1093:
            require(not m[0x6dea] and m[AL]==1, "unexpected profile callback")
            m[AL] = 0
        elif target==TIMER_DELETE and m[AL] in (0,42,43,61,62,63,64,65):
            self.deleted.append(m[AL])
            self.link_timers.pop(m[AL],None)
            m[AL] = 0
        elif target==TIMER_CREATE and m[sp+1] in (0xb90,0xa89):
            duration = m[AH]<<16|m[AL]
            require(m[sp]==1 and (duration==5000000 or
                    (m[sp+1]==0xb90 and duration==120000000)),"unexpected link timer")
            m[AL] = 42 if m[sp+1]==0xb90 else 43
            self.link_timers[m[AL]] = (m[sp+1],duration)
        elif target==0xdfaa:
            require(not any(m[self.pool:self.pool+66]), "dirty timer storage")
            self.timer_init.append((m[AL],m[AH]))
            super().call(target)
        elif target==0x8d0d and m[AL] in (0x658c,self.bss):
            addr,size = m[AL],m[sp]
            require(m[AH]==0 and size==(0x8d7 if addr==0x658c else BSS_WORDS),
                    "unexpected clear")
            self.clears.append((addr,size))
            m[addr:addr+size] = [0]*size
        elif target in (self.symbol["PanicReadAppPanic"],self.symbol["PanicReadFwFault"]):
            index = int(target==self.symbol["PanicReadFwFault"])
            require(len(self.reads)==index and m[AL]==sp+index and m[m[AL]]==0xffff,
                    "unexpected diagnostic destination")
            self.reads.append(index)
            status,value = self.diagnostic[index]
            if value is not None:
                m[m[AL]] = value
            m[AL] = status
        else:
            super().call(target)

    def indirect(self, target):
        require(target==DISPATCH and self.mem[AL]==CONTEXT, "unexpected task")
        super().call(target)

    def check_bounds(self):
        self.check_program()
        require(tuple(self.mem[0x6f7c:FIRST])==self.native_tail and
                tuple(self.mem[0x64be:0x658c])==self.constants,
                "PR03 data outside the relocated table changed")
        require(self.mem[Y]==STACK and self.mem[self.limit]==0xbeef
                and self.guard is None and not self.recovery,"boundary or Python guard interference")

    def start(self, reason, first, current):
        self.down = first
        self.run(self.entries[0xe789])
        require(self.clears==[(0x658c,0x8d7),(self.bss,BSS_WORDS)] and
                not any(self.mem[self.bss:self.bss+BSS_WORDS]) and
                not any(self.mem[TIMER_BASE:CONTEXT]) and
                self.mem[ALTERNATE]==int(first) and self.mem[0x6d91]==BUFFER, "bad reset")
        self.down = current
        self.mem[AL] = reason
        self.run(self.entries[0xe78c])
        self.check_bounds()
        require(self.button_reads==[first,current], "incorrect samples")
        require(self.timer_init==[(11,self.pool)], "timer registration mismatch")
        blocked = self.mem[self.symbol["reader_fault"]]
        self.expected_registration = (281 if blocked else 316,self.services)
        if self.registration is not None:
            require(self.registration==self.expected_registration, "wrong service registration")
        extended = self.registration is not None and not blocked
        require(self.mem[self.symbol["extended"]]==int(extended), "extension state mismatch")
        require([self.mem[self.symbol[key]] for key in
                 ("report_handle","writer_handle","sample_button")]==
                ([59,61,self.symbol["sample"]] if extended else [0,0,0]),
                "unexpected runtime handles or button sampler")
        self.check_tables()

    def deliver(self, *values):
        m = self.mem
        m[EVENT:EVENT+len(values)] = values
        m[AL],m[AH] = values[0],EVENT
        self.run(self.process)
        require(m[AL]==1 and m[Y]==STACK and tuple(m[EVENT:EVENT+len(values)])==values,
                "LM callback stalled or changed its input")

    def open_att(self, status=0, saved=True):
        self.saved = saved
        self.deliver(ATT_OPEN,*ADDRESS,CID,status)
        if not status:
            require(self.mem[0x6de6]==CID and tuple(self.mem[0x6de1:0x6de6])==ADDRESS,
                    "missing GATT confirmation data")

    def open_link(self, address=ADDRESS, status=0, hci=HCI):
        self.deliver(LINK,status,hci,1,*address,24,0,400,0)
        require(self.mem[0x6de0]==3,"unexpected native connection state")

    def pair(self, status=0, address=ADDRESS):
        self.deliver(PAIRED,*address,status,0,2)
        if not status:
            require(self.mem[0x6de0]==4, "game never entered its connected state")

    def live_owner(self):
        return bool(self.mem[self.symbol["owner_bound"]])

    def check_program(self):
        words = self.mem[self.base+0x2000:0x64bd]
        require(struct.pack(f">{len(words)}H",*words)==self.program,
                "program memory changed after registration")

    def check_tables(self):
        require(self.mem[0x6e63:0x6f6f]==self.catalog and
                self.mem[self.services:self.services+316]==self.candidate+self.suffix,
                "unexpected change to the catalog or service records")


class Shutdown(StructureCopies, UpdateReplay):
    """Use the same compiled power callbacks for the native update handoff."""
    require_live_link = True

    def __init__(self, apk, linked):
        super().__init__(apk)
        self.process = linked.process
        self.mapped = linked.mapped
        self.symbol = linked.symbol
        self.leaf_returns = linked.leaf_returns
        self.stack_returns = linked.stack_returns
        self.power = {linked.symbol["golden_pr03_power_"+n] for n in ("reader","lights")}
        self.resident = bool(getattr(linked, "vector_sites", None))
        self.activity = 0
        self.power_calls = []
        self.actions = []
        require(self.ops[0xe90][3]==NATIVE["update_pending"]==self.ops[0x8ad][3] and
                self.ops[0xe94][4]==0xaf5a, "stock update flag or close path moved")
        for name in ("power_reader","power_lights"):
            pc, = SITES[name]
            require(self.ops[pc][4]==NATIVE[name],"unexpected shutdown callback")
            self.ops[pc] = linked.ops[pc]
        self.ops = ram_code(linked.mem,self.ops)
        self.ops.update({pc:ins for pc,ins in linked.ops.items() if pc>=FIRST-0x2000})

    def indirect(self, target):
        if self.resident and (target in self.power or target==self.symbol["golden_pr03_event"]):
            self.call(target)
            return
        expected = self.symbol["golden_pr03_exclusive"] if self.resident else EXCLUSIVE
        require(target==expected and self.mem[AL] in (0,1),
                f"unexpected platform callback {target:x}")
        active = self.mem[AL]
        if self.resident:
            self.run(target)
        self.actions.append(("exclusive",active))

    def command(self, payload):
        m = self.mem
        require(len(payload)==9, "writer command length")
        data = [ACCESS,CID,61,WRITE,0,len(payload),EVENT+16]
        m[EVENT:EVENT+7] = data
        m[EVENT+16:EVENT+25] = payload
        m[AL],m[AH] = ACCESS,EVENT
        self.visited.clear()
        self.log.clear()
        self.run(self.process)
        require(m[AL]==1 and m[Y]==STACK and PROCESS not in self.visited and
                m[EVENT:EVENT+7]==data and m[EVENT+16:EVENT+25]==payload,
                "write request changed the packet or reached PR03")

    def event(self, code, handle=0, flags=0):
        if code==COMPLETE:
            should_stop = self.accepted and self.mem[self.symbol["extended"]]
            require(self.mem[self.symbol["stopped"]]==int(should_stop) and
                    self.mem[self.symbol["updating"]]==int(should_stop),
                    "controller not quiescent before update disconnect")
        super().event(code,handle,flags)

    def call(self, target):
        if target==NATIVE["activity"]:
            self.activity += 1
            self.run(target)
        elif target in self.power:
            require(not self.mem[AL],"unexpected power-on during update")
            self.power_calls.append(target)
            self.run(target)
        elif target==0x8d0d and self.mem[AL]==self.symbol["state"]:
            m = self.mem
            require(not m[AH] and m[m[Y]]==186,"unexpected session size")
            m[m[AL]:m[AL]+186] = [0]*186
        elif target==TIMER_CREATE and self.mem[self.mem[Y]+1]==self.symbol["expired"]:
            m = self.mem
            require((m[AH]<<16|m[AL])==20000 and m[m[Y]]==1 and
                    self.log==[("reply",0,())], "writer timer ran before the ATT response")
            self.actions.append("schedule")
            m[AL] = 88
        elif target==TIMER_DELETE and self.mem[AL]==88:
            self.actions.append("cancel")
        elif target==0x8d0d:
            m = self.mem
            require(m[Y]<=m[AL]<=STACK-16 and not m[AH] and m[m[Y]]==16,
                    "unexpected status clear")
            m[m[AL]:m[AL]+16] = [0]*16
        elif target==REPLY and self.mem[AH]==61 and self.mem[self.mem[Y]+1]==16:
            m = self.mem
            status,size,data = m[m[Y]:m[Y]+3]
            require(m[AL]==CID and not status and m[Y]<=data<=STACK-16,
                    "malformed writer capability reply")
            self.log.append(("reply",status,tuple(m[data:data+size])))
        elif target in self.mapped or target==PROCESS:
            self.run(target)
        elif target==self.symbol["golden_csr_now"]:
            self.mem[AH],self.mem[AL] = 0,9
        else:
            super().call(target)


def check_nvm_startup(source):
    # Advertising is observable even if a simulated storage setup failed.
    # Check the native dispatch decision, not the contents of the store.
    for held in (False,True):
        for setup,app in ((0,0),(0,1),(1,0),(0x100,0),(0xffff,0)):
            test = deepcopy(source)
            test.nvm_setup_status,test.nvm_app_status = setup,app
            test.start(0,held,held)
            require({0x594,0xfa5,0x3cd4}<=test.visited and
                    (0xfae in test.visited)==(setup in (0,0x100)),
                    "unexpected startup storage decision")
            require(test.registration==(281 if held else 316,test.services) and
                    test.transfers==(0 if held else 30) and test.status_sent==(0 if held else 3),
                    "storage result changed registration or quiet startup")
            test.advertise()
    print("Ten storage result cases reached modeled advertising. No physical EEPROM calls.")


def check_catalog_commands(writable,updater):
    # Use the independent sorted source, not the compressed XAP constants,
    # as the expected set. Every request starts from the same clean link.
    source_ids = (ROOT/"firmware/catalog.inc").read_text(encoding="ascii")
    catalog = [int(i) for i in re.findall(r"\b[0-9]+\b",source_ids.split("*/",1)[1])]
    require(len(catalog)==440 and len(set(catalog))==440,"source catalog mismatch")
    for card in [0,1,65535,*catalog]:
        for slot in range(5):
            updater.actions.clear()
            updater.start(ram=writable.mem.copy())
            hi,lo = divmod(card,256)
            updater.command([1,1,0,0,0,1,hi,lo,slot])
            if card not in catalog:
                require(updater.log==[("reply",0xa03,())] and not updater.actions,
                        "unknown printed ID claimed writer")
                continue
            require(updater.log==[("reply",0,())] and updater.actions==[("exclusive",1),"schedule"],
                    f"placement failed at ID {card} slot {slot}")
            updater.event(ACCESS,61,READ)
            result = updater.log[-1]
            require(result[1]==0 and result[2][2:9]==(0,0,0,1,1,0,slot)
                    and result[2][10:12]==(hi,lo),"wrong printed card or slot in response")
    print("XAP game link accepted 440 selections in five slots and rejected 15 unknowns.")


def startup_fixture(stock, elf, run, symbols):
    class Wired(LightRoute,RadioPath,ScanModel,Combined):
        pass

    source = Wired(stock,elf,run,symbols)
    source.setup_lamps(stock)
    return source


def check_start(stock, elf, run, symbols, fixtures=None):
    source = startup_fixture(stock,elf,run,symbols)
    check_nvm_startup(source)
    updater = Shutdown(stock,source)
    require(source.clears==[(0x658c,0x8d7)],"missing original startup clear")
    print("Single-address-space PR03 replay with",len(ENTRY),"compiled application callbacks.")
    print("Golden data range",hex(FIRST),"to",hex(source.limit),"exclusive.",
          source.margin,"word(s) left including the full service table and timer pool.")
    print("Read-only catalog 0x6e63..0x6f6e. Single table with only PR03 revision changed to GD01.")
    print("Normal GATT at",hex(source.services),"with handles 1-61. Quiet uses 1-56. Both report GD01.",
          "Eleven timers at",hex(source.pool))
    trials = 0

    def verify_update(test):
        nonlocal trials
        for accepted in (False,True):
            for busy in (False,True):
                attempt = deepcopy(test)
                attempt.mem[0x6e12] = int(busy)
                updater.power_calls.clear()
                handoff(attempt,updater,accepted=accepted,busy=busy)
                require(updater.power_calls==([symbols["golden_pr03_power_reader"],
                        symbols["golden_pr03_power_lights"]] if accepted else []),
                        "unexpected power transition during update")
                expected = deepcopy(test)
                if accepted and test.mem[symbols["extended"]]:
                    expected.run(symbols["golden_csr_quiesce"])
                    require(expected.mem[AL]==1 and symbols["golden_csr_quiesce"] in updater.visited,
                            "update failed to release the reader")
                elif test.mem[symbols["owner_bound"]]:
                    expected.mem[AH],expected.mem[AL] = 0,9
                    expected.run(symbols["board_disconnected"])
                if expected.mem[symbols["phase"]]>=3:
                    expected.mem[symbols["phase"]] = 1
                require(attempt.mem[TIMER_BASE:CONTEXT]==expected.mem[TIMER_BASE:CONTEXT] and
                        attempt.mem[source.bss:source.limit]==expected.mem[source.bss:source.limit],
                        "unexpected controller state change in shutdown")
                attempt.check_tables()
                trials += 1

    def check_idle(test, silent):
        case = deepcopy(test)
        m = case.mem
        before = case.status_sent
        m[AL] = m[0x6e03]
        require(m[0x6e03:0x6e06]==[42,0x4c,0x4b40] and
                case.link_timers.pop(m[AL],None)==(0xb90,5000000), "native idle timer not armed")
        if silent:
            case.status_stall = before+1
            # Negative control. Restore the original idle call and status send.
            hang = deepcopy(case)
            hang.ops.update(instructions(hang.raw,hang.base,[(0xb9f,0xba1),(0x26e4,0x26e6)]))
            hang.visited.clear()
            try:
                hang.run(0xb90)
            except ValueError as exc:
                require("execution budget" in str(exc) and 0x151b in hang.visited and
                        hang.mem[0x6e12]==1 and hang.status_sent==before+1,
                        "unexpected unguarded idle failure")
            else:
                raise ValueError("control should stall on missing light completion")
        case.run(0xb90)
        require(case.status_sent==before+int(not silent) and
                m[0x6e03:0x6e06]==[42,0x727,0xe00] and
                symbols["golden_pr03_idle_lights"] in case.visited and not m[0x6e12],
                "idle lighting or two-minute timer changed")
        case.check_tables()
        case.check_bounds()
        return case


    def check_advertising(test, silent):
        # A successful GATT connection deletes the advertising timer. Also
        # check a run where nobody connects before the original expiry.
        pending = deepcopy(test)
        m = pending.mem
        require(pending.timers==[(0xcff,300000000),(0x7d9,37200000)] and
                m[0x6def]==62 and m[0x6d92]==61 and m[0x6de0]==2 and
                not pending.stops, "unexpected power or advertising timer")
        m[AL] = m[0x6def]
        if silent:
            lost = deepcopy(pending)
            lost.ops.update(instructions(lost.raw,lost.base,[(0x800,0x802),(0x26e4,0x26e6)]))
            lost.visited.clear()
            try:
                lost.run(0x7d9)
            except ValueError as exc:
                require("execution budget" in str(exc) and 0x151b in lost.visited and
                        lost.mem[0x6e12]==1 and lost.status_sent==1,
                        "unexpected unguarded advertising failure")
            else:
                raise ValueError("unanswered advertising light should stall")
        pending.run(0x7d9)
        # Normal expiry clears the current pattern and starts the timeout pattern.
        expected_status = [] if silent else [(0x1480,)+(0,)*10,(0x1480,15)+(0,)*9]
        require(pending.stops==[(CANCEL_CONNECT,),(ADVERTISE,0,0,1)] and
                m[0x6de0]==8 and pending.sleep==[0,0,1] and not pending.reset_requests and
                pending.transfers==test.transfers and pending.status==test.status+expected_status
                and pending.status_sent==test.status_sent+len(expected_status)
                and not m[0x6e12] and (not silent or not pending.status_calls),
                "advertising expiry missed shutdown or touched blocked peripherals")
        pending.check_tables()
        pending.check_bounds()
        # Test the separate callback in isolation. This does not assert
        # that it will run in sleep or that warm reset reaches any loader.
        power = deepcopy(test)
        power.mem[AL] = power.mem[0x6d92]
        power.run(0xcff)
        require(power.reset_requests==1 and not power.mem[0x6cc1] and
                power.status_sent==test.status_sent and power.transfers==test.transfers,
                "five-minute callback changed")
        power.check_bounds()

    def check_link_loss(test):
        # The timer completes after the five-second indicator expiry.
        # A completed disconnect should shut down after this second expiry.
        # A lost link before it should instead request advertising again.
        require(62 in test.deleted and not test.stops and
                test.mem[0x6e03:0x6e07]==[42,0x727,0xe00,0],
                "unexpected connection timer state")
        # Successful HCI completion after a peer close, supervision
        # timeout, or PR03's own idle-triggered disconnect, respectively.
        for reason in (0x13,0x08,0x16):
            timeout = reason==0x16
            case = deepcopy(test)
            m = case.mem
            if timeout:
                m[AL] = m[0x6e03]
                require(case.link_timers.pop(m[AL],None)==(0xb90,120000000),
                        "wrong callback on idle expiry")
                case.run(0xb90)
                require(case.stops==[(DISCONNECT,CID)] and m[0x6de0]==6 and
                        m[0x6e04:0x6e07]==[0,255,1],"missing idle disconnect")
            case.deliver(COMPLETE,0,HCI,reason,0,0,0)
            require(not case.live_owner() and m[0x6de6]==0xffff and not m[0x6cc1] and
                    not case.reset_requests and not m[0x6e03], "ordinary close reached the updater")
            if timeout:
                require(case.ble==test.ble and m[0x6de0]==8 and case.sleep[-1]==1 and
                        case.auxiliary==test.auxiliary+[0x2a69,0x2a6f],
                        "idle shutdown did not release power")
            else:
                require(not case.stops and m[0x6de0]==2 and case.sleep[-1]==0 and
                        case.ble==test.ble+[(CONNECT,0,20),(ADVERTISE,1,0,1)] and
                        case.timers[-1]==(0x7d9,37200000),"lost link did not advertise again")
                case.open_att()
                case.open_link()
                case.pair()
                require(m[0x6de0]==4 and not m[0x6e06] and not case.live_owner() and
                        m[symbols["reader_fault"]],"reconnect lost quiet state")
            require(case.status_sent==test.status_sent and case.status_calls==test.status_calls and
                    case.transfers==test.transfers and not m[0x6e12] and not case.errors,
                    "peripheral activity during quiet disconnect or reconnect")
            case.check_tables()
            case.check_bounds()
            if not timeout:
                verify_update(case)

    def quiet(test):
        require(test.registration==(281,test.services) and not test.mem[ALTERNATE] and
                test.mem[symbols["reader_fault"]]==1 and test.mem[symbols["sampled"]]==1 and
                not test.edges and not test.transfers and not test.status_calls and
                not test.auxiliary and not test.errors, "quiet registration touched peripherals")
        test.advertise()
        check_advertising(test,True)
        test.open_att()
        test.open_link()
        test.pair()
        require(not test.live_owner() and not test.mem[symbols["initialized"]],
                "quiet pairing started Golden")
        test = check_idle(test,True)
        check_link_loss(test)
        require(test.sleep==[0,0] and not test.errors and not test.auxiliary and
                not test.transfers and not test.status_calls,"activity on quiet link")
        for command in (0xa1,0xa3):
            test.request(command,4)
            test.expire()
            require(not test.mem[CONTEXT+10] and not test.timer and not test.scanned and
                    not test.reports and not test.seen and not test.packed and
                    not test.status_sent and not test.active and not test.errors,"unsafe scan")
        check_display(test,True,negative=True)
        game_only = {"golden_pr03_status_send","golden_pr03_game_edge","golden_pr03_game_press","golden_pr03_current",
                     "golden_pr03_empty","golden_pr03_field","golden_pr03_notify"}
        require(all(symbols[k] in test.visited for k in ENTRY-game_only),
                "missing application wrapper")
        test.check_bounds()
        verify_update(test)

    for reason in (0,1,2,3,4,0xffff):
        for first in (False,True):
            for second in (False,True):
                test = deepcopy(source)
                expected = reason in (0,1,4) and first and second
                if expected:
                    test.stall = test.status_stall = 1
                test.start(reason,first,second)
                require(test.mem[symbols["recovery"]]==int(expected) and
                        test.reads==([] if expected else [0,1]), "startup reason mismatch")
                if expected:
                    quiet(test)
                else:
                    require(test.transfers==30 and test.status_sent==3 and test.seen==[BOOT]
                            and not test.errors and test.edges==[3] and
                            (test.registration is None)==first, "changed native startup")
                    if first:
                        test.expire_held()

    for fault in (((0,1),(0,0)),((0,0),(0,1)),((1,0),(0,0)),((0,0),(1,0)),
                  ((0,None),(0,0)),((0,0),(0,None))):
        test = deepcopy(source)
        test.diagnostic = fault
        test.stall = test.status_stall = 1
        test.start(0,False,False)
        require(test.reads==[0,1] and not test.mem[symbols["recovery"]],
                "fault mode confused with manual recovery")
        quiet(test)

    low = deepcopy(source)
    low.power_sample = 0x329
    low.start(0,True,True)
    require(low.registration is None and not low.transfers and not low.status_sent and
            low.sleep==[0,1] and low.auxiliary==[0x2a69,0x2a6f] and 0x61c in low.visited,
            "native low-power shutdown lost")

    control = ButtonReplay(stock)
    control.power_on(0,False,False)
    normal = deepcopy(source)
    normal.start(0,False,False)
    unopened = deepcopy(normal)
    for test in (control,normal):
        test.advertise()
        test.connect()
        require(test.transfers==30 and test.status_sent==5 and not test.errors,
                "native link did not restart reader")
        test.check_mask(31)
    normal.check_bounds()
    for key in ("packed","status","sleep","timers","ble","seen","scanned","auxiliary",
                "reports","edges","actions"):
        require(getattr(normal,key)==getattr(control,key),f"changed normal {key}")
    # A connection has no writer rights. Exercise the compiled filter,
    # including actual error replies, before handing stock events to PR03.
    for down in (False,True,False):
        sample = deepcopy(normal)
        sample.down = down
        sample.mem[AL] = EVENT
        sample.run(symbols["sample"])
        require(sample.mem[AL]==0 and sample.mem[EVENT]==int(down) and
                sample.mem[Y]==STACK,"unauthorized sampler or button mismatch")
    trial = deepcopy(unopened)
    trial.advertise()
    check_advertising(trial,False)
    trial.open_att()
    trial.open_link()
    trial.pair()
    require(not trial.live_owner(),"unready board granted ownership")
    # Preserve the actual connected profile across the replay boundary.
    # Neither a missing connection nor a stale CID may be repaired here.
    for at,value in ((0x6de0,3),(0x6de6,CID+1),(0x6e18,CID+1)):
        invalid = trial.mem.copy()
        invalid[at] = value
        try:
            updater.start(ram=invalid)
        except ValueError as exc:
            require("original connected game context" in str(exc) and invalid[at]==value,
                    "wrong stale-link refusal")
        else:
            raise ValueError("handoff manufactured a connection")
    updater.start(ram=trial.mem.copy())
    require(updater.mem==trial.mem and updater.mem[0x6dea]==1,
            "handoff replaced the current profile")
    # Only the platform and external events are supplied here. The original
    # connection callbacks must populate the game link and decide state.
    ready = deepcopy(unopened)
    m = ready.mem
    # Negative control. Neither read nor write was requested.
    m[ready.platform] = 0
    bind_radio(ready)
    ready.advertise()
    require(m[symbols["initialized"]]==1 and not m[symbols["caps"]] and
            m[symbols["phase"]]==1,"invalid platform readiness")
    candidate = deepcopy(ready)
    ready.open_att()
    ready.open_link()
    require(not ready.live_owner(),"link alone granted ownership")
    ready.pair()
    require(ready.live_owner() and m[symbols["enabled"]] and m[symbols["phase"]]==4,
            "game-owned connection was not granted")
    for down in (False,True,False):
        ready.down = down
        m[AL] = EVENT
        ready.run(symbols["sample"])
        require(m[AL]==1 and m[EVENT]==int(down) and m[Y]==STACK,"bound button mismatch")
    updater.start(ram=deepcopy(m))
    updater.event(ACCESS,61,READ)
    status = (1,0,0,0,0,0,0,0,255,0,0,0,0,0,0,0)
    require(updater.log==[("reply",0,status)] and PROCESS not in updater.visited,
            "bound capability read allowed unavailable hardware")
    # Missing/failed confirmations, an unrelated peer and broken event
    # ordering cannot give a different connection access to the writer.
    for case in ("att","link","address","cid","pair","other","missing","order","closed"):
        check = deepcopy(candidate)
        if case!="missing":
            check.open_att(status=int(case=="att"))
        if case=="order":
            check.pair()
        check.open_link(address=OTHER if case=="address" else ADDRESS,status=int(case=="link"))
        if case=="cid":
            check.mem[0x6e18] = CID+1  # simulate a changed game connection
        if case=="closed":
            check.deliver(REMOTE,CID,0,0,0,0,0)
        if case!="order":
            check.pair(status=int(case=="pair"),address=OTHER if case=="other" else ADDRESS)
        require(not check.live_owner() and not check.mem[symbols["enabled"]],
                "ineligible owner accepted at "+case)
    fresh = deepcopy(candidate)
    fresh.open_att(saved=False)
    fresh.open_link()
    fresh.pair()
    require(fresh.live_owner() and fresh.mem[0x6dea]==1,"fresh profile did not connect")
    repeat = deepcopy(ready)
    repeat.pair()
    gen = symbols["owner_generation"]
    require(repeat.live_owner() and repeat.mem[gen:gen+2]==[0,1],"repeat grant changed generation")
    repeat.pair(status=1)
    require(not repeat.live_owner(),"failed revalidation kept writer access")
    for close in (LOCAL,REMOTE):
        rejoin = deepcopy(ready)
        rejoin.deliver(close,CID+1,0,0,0,0,0)
        require(rejoin.live_owner(),"other CID stopped the game owner")
        rejoin.deliver(close,CID,0,0,0,0,0)
        require(not rejoin.live_owner() and not rejoin.mem[symbols["enabled"]],
                "lost owner retained after ATT close")
        rejoin.pair()
        require(not rejoin.live_owner(),"stale confirmation reopened a closed owner")
        rejoin.open_att()
        rejoin.open_link(hci=HCI+1)
        rejoin.pair()
        require(rejoin.live_owner() and rejoin.mem[gen:gen+2]==[0,2],
                "CID reuse failed to create a new generation")
        for hci,status in ((HCI,0),(HCI+1,1),(HCI+1,0)):
            updater.start(ram=deepcopy(rejoin.mem))
            Combined.deliver(updater,COMPLETE,status,hci,0x13,0,0,0)
            require(bool(updater.mem[symbols["owner_bound"]])==bool(hci==HCI or status),
                    "HCI close did not match the live owner")
    print("New and returning game links, nine refused handshakes, repeated confirmations,")
    print("two CID reuses and six HCI close cases passed.")
    # Synthetic inventory and lease, with compiled status submissions.
    # No physical operation is possible.
    writable = deepcopy(unopened)
    port = writable.platform
    # Resolve only the two board dependencies left open by the C profile.
    writable.mem[port+2],writable.mem[port+6] = 0x7101,EXCLUSIVE
    radio = bind_radio(writable)
    for missing in ((2,),(6,),(2,6)):
        limited = deepcopy(writable)
        for offset in missing:
            limited.mem[port+offset] = 0
        limited.advertise()
        limited.open_att()
        limited.open_link()
        limited.pair()
        require(limited.live_owner() and limited.mem[symbols["caps"]]==0x1000,
                "incomplete board profile granted write capability")
        refused = Shutdown(stock,limited)
        refused.start(ram=limited.mem.copy())
        refused.command([1,1,0,0,0,1,0,22,2])
        require(refused.log==[("reply",0xa03,())] and not refused.actions,
                "incomplete board profile started a writer")
    print("The compiled platform rejected both missing callbacks singly and together.")
    for missing in range(4):
        incomplete = deepcopy(writable)
        incomplete.mem[incomplete.type5 if missing==3 else incomplete.radio_profile+missing] = 0
        incomplete.advertise()
        incomplete.open_att()
        incomplete.open_link()
        incomplete.pair()
        require(not incomplete.live_owner() and not incomplete.mem[symbols["initialized"]],"partial radio profile granted a writer")
        incomplete.scan_sticker(sticker(22),2,0)
        require(not incomplete.frames, "incomplete radio profile allowed play")
    writable.advertise()
    writable.open_att()
    writable.open_link()
    writable.pair()
    require(writable.live_owner() and writable.mem[symbols["caps"]]==0x3000 and
            tuple(writable.mem[writable.radio_profile:writable.radio_profile+3])==radio,
            "mapped platform failed to activate")
    print("Four incomplete radio profiles denied access. Complete register profile attached.")
    check_register_path(stock,writable,Shutdown,fixtures)
    check_slot_paths(writable,verify_update)
    check_writer_timer(stock,writable,Shutdown,fixtures)
    check_catalog_commands(writable,updater)
    updater.actions.clear()
    updater.start(ram=deepcopy(writable.mem))
    count = updater.activity
    updater.command([1,1,0,0,0,1,0,22,2])
    require(updater.log==[("reply",0,())] and updater.actions==[("exclusive",1),"schedule"]
            and updater.mem[symbols["state"]]==1, "printed card did not enter placement")
    active = deepcopy(writable)
    active.mem = deepcopy(updater.mem)
    updater.event(ACCESS,61,READ)
    require(updater.activity==count+2 and updater.mem[0x6e03:0x6e06]==[42,0x4c,0x4b40],
            "writer traffic failed to refresh native inactivity timer")
    require(updater.log[-1][1]==0 and updater.log[-1][2][2:9]==(0,0,0,1,1,0,2)
            and updater.log[-1][2][10:12]==(0,22),"incorrect card, session or slot before placement")
    updater.power_calls.clear()
    # A queued native request must retire without stealing the antenna
    # or touching a writer cue, even if an ordinary LED response is lost.
    for operation in (0xa1,0xa3):
        pending = deepcopy(active)
        before = pending.status_sent
        pending.status_stall = pending.status_sent+1
        pending.stall = 1  # request() starts a fresh count for each scan
        require(pending.mem[0x6de0]==4 and pending.mem[symbols["timer"]]==88,
                "expected an active game and writer timer")
        pending.request(operation,4)
        pending.expire()
        pending.mem[AL] = 16
        pending.run(symbols["golden_pr03_status_mode"])
        pending.run(symbols["golden_pr03_idle_lights"])
        require(not pending.timer and not pending.mem[CONTEXT+10] and
                before==pending.status_sent and not pending.transfers and not pending.scanned and
                pending.mem[symbols["timer"]]==88 and not pending.reports and
                pending.mem[symbols["state"]]==1 and pending.live_owner() and not pending.errors,
                "game interfered with sticker placement")
        pending.check_bounds()
    for at,value in ((None,None),(0x6de0,3),(0x6de6,CID+1),(0x6e18,CID+1),
                     (0x6cc1,1),(symbols["phase"],1),(symbols["owner_bound"],0),
                     (symbols["owner_generation"]+1,2),(symbols["reader_fault"],1)):
        check = deepcopy(active)
        ram = check.mem
        if at is not None:
            ram[at] = value
        ram[EVENT:EVENT+2] = [0xffff,0xffff]
        ram[AL] = EVENT
        check.run(ram[symbols["io"]+8])
        require(ram[AL]==int(at is None) and ram[EVENT:EVENT+2]==[0,9],
                "stale owner passed current-time check or missing clock")
        check.check_bounds()
    check_display(writable,False)
    check_display(active,True)
    print("Direct light writes preserved game output and stayed off the port in quiet, fault and writer modes.")
    print("Both queued scan paths and game cues deferred. Eight stale owners refused.")
    # The original button characteristic and ordinary game edge path must
    # stay quiet in sticker mode. The writer's actual sample remains live.
    for template,suppressed in ((writable,False),(active,True)):
        button = deepcopy(template)
        v = button.mem
        for down in (False,True,False):
            button.down = down
            v[AL] = EVENT
            button.run(symbols["sample"])
            require(v[AL]==1 and v[EVENT]==int(down),"writer lost physical button")
            v[EVENT:EVENT+7] = [ACCESS,CID,39,READ,0,0,0]
            v[AL] = EVENT
            button.run(0x1e67)
            require(button.button_reply==int(down and not suppressed),"button leaked to game read")
            v[STACK+2] = EVENT
            button.run(0x702,0x706)
            require(v[AL]==(3 if suppressed else 1) and v[Y]==STACK,"button edge leaked to game")
        require(button.native_edges==(0 if suppressed else 3),"unexpected debounce calls")
        button.check_bounds()
    print("Stock edge and button reads isolated while writer samples remained live.")
    handoff(active,updater,accepted=True,busy=False)
    require(updater.actions==[("exclusive",1),"schedule","cancel",("exclusive",0)]
            and not active.live_owner() and active.mem[symbols["stopped"]],
            "sticker mode survived accepted update")
    print("Compiled writer accepted card 22, reserved slot 3 and released it for stock update.")
    check_idle(ready,False)
    verify_update(ready)
    failure = deepcopy(ready)
    failure.mem[AH],failure.mem[AL] = 0,100
    failure.run(symbols["board_reader_fault"])
    require(failure.mem[symbols["reader_fault"]]==1, "fault failed to latch")
    failure = check_idle(failure,True)
    check_display(failure,True)
    check_link_loss(failure)
    for instance in (trial,failure):
        # Re-read the table after a fault. The SDK still owns this buffer.
        instance.mem[AL] = EVENT
        instance.run(0x56d)
        require((instance.mem[EVENT],instance.mem[AL])==instance.expected_registration,"repeat getter replaced the active database")
        for handle in EXTENSION:
            for flags,status in ((READ,0xa02),(WRITE,0xa03)):
                updater.start(ram=deepcopy(instance.mem))
                updater.event(ACCESS,handle,flags)
                require(updater.log==[("reply",status,())] and PROCESS not in updater.visited and
                        symbols["golden_csr_access"] in updater.visited and
                        symbols["schedule"] in updater.visited and not updater.mem[0x6cc1],
                        "unbound request reached the game or updater")
        instance.check_tables()
        instance.check_bounds()
        verify_update(instance)
    print("Five-second light timeout guarded after pairing and after a connected fault.")
    print("Verified button and game owner, zero-capability reply, repeated table lookup,")
    print("four pre-grant denials and four denials after a connected reader fault.")
    print("All combined handoffs require the reached state and both CIDs. Three invalid links refused.")
    print("Advertising expiry and isolated five-minute reset callback passed.")
    print("Twenty simulated peer closes or timeouts advertised and reconnected. Ten idle expiries requested sleep.")
    require(trials==148,"missing shutdown cases")
    print("24 startup combinations, six diagnostic failures, low voltage, five normal slots")
    print("and 148 modeled update outcomes passed with shared controller RAM and dirty BSS.")
