"""Recover and rebuild the stock XAP application in an offline test.

The disassembly is a one-time input to a local source project. The compiler
and linker only consume C, symbolic assembly and the verified A05 ABI.
No board I/O. Addresses in this file are PR03 program-space word addresses.
"""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import os
import re
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_firmware import ROOT, XAP
from pr03_control import EXTERNAL, FUNCTIONS, compare_pack
import pr03_data_control as data
from pr03_play import check_pr03, require
from pr03_xuv import convert, original
from xap_link import INPUTS, A05

FIRST, END = 0x2e5, 0x44bd
PROGRAM_HASH = "8a556af2a2b03a2da4e253ddba2255b6f3e044e00dc3740719ea92574d8d546f"
SOURCE = ROOT / ".cache/pr03-stock/stock.s"

# Symbols named by matching A05 imports or the bounded PR03 replays. Keep
# generated labels for everything that still needs behavioral analysis.
NAMES = {
    0x0576: "AppPowerOnReset", 0x0580: "AppInit", 0x06d7: "AppProcessSystemEvent",
    0x0ace: "AppProcessLmEvent", 0x0629: "game_parse", 0x0803: "game_notify",
    0x0836: "route_access", 0x08ab: "link_complete", 0x0cd6: "schedule_scan",
    0x0db0: "ota_read", 0x0ded: "ota_write", 0x0e98: "ota_in_range",
    0x145a: "unpack_record", 0x15a4: "scan_slots", 0x1643: "scan_slot",
    0x1d27: "reader_dispatch", 0x2068: "incoming", 0x2148: "report_prints",
    0x22c6: "report_records", 0x2501: "report_counts", 0x2714: "status_update",
    0x27d0: "button_init", 0x27f9: "button_interrupt", 0x2b43: "indicator",
    0x14c2: "peripheral_unpack", 0x1518: "peripheral_finish", 0x1532: "peripheral_pack",
    0x2288: "compact_prints", 0x25cd: "combine_prints", 0x2767: "lights_off",
    0x2bfd: "light_pattern", 0x2c1d: "status_walk", 0x2c2d: "status_step",
    0x2e54: "timer_dispatch", 0x2f4b: "count_lights", 0x3c86: "peripheral_start",
    0x3bf6: "ram_app_init",
    **{addr: name for name, addr in EXTERNAL.items() if FIRST <= addr < END},
    **{a: name for name, (a, b) in FUNCTIONS.items()},
}


def tools(out, bins):
    def run(tool, *args):
        cmd = [bins/("xap2-"+tool+(".exe" if os.name=="nt" else "")), *args]
        proc = subprocess.run(cmd, cwd=out, timeout=90, capture_output=True, text=True)
        if proc.returncode:
            raise ValueError(tool+" failed: "+(proc.stderr or proc.stdout)[:1600])
        return proc.stdout
    return run


def rom_names(sdk, run):
    rom = A05+"rom_img.elf"
    require(sha256((sdk/rom).read_bytes()).hexdigest() == INPUTS[rom], "unexpected A05 reference")
    table = run("nm", "--defined-only", sdk/rom)
    return {int(a, 16): "rom_"+name for a, name in
            re.findall(r"^([\da-fA-F]+) T (\w+)$", table, re.M)}


def pieces():
    at = FIRST
    for name, (lo, hi) in FUNCTIONS.items():
        require(at <= lo < hi <= END, "overlapping C sources")
        if at < lo:
            yield at, lo, "asm_%04x" % at
        yield lo, hi, name
        at = hi
    if at < END:
        yield at, END, "asm_%04x" % at


def decode(rows, rom):
    insn, refs, labels = {}, Counter(), dict(NAMES)
    targets = {}
    at = FIRST
    for pc in range(FIRST, END):
        entry = rows[pc]
        if entry.split() == ["**prefx", "0x0"]:
            entry = "nop"
        if entry.startswith(("**prefx", "**unsigned")):
            continue
        field = " ".join(entry.split()).split(" <")[0].replace("+0x", "0x")
        op = field.split()[0]
        require(re.fullmatch("[a-z0-9]+", op) is not None, "undecoded instruction")
        if "[p]" in entry:
            target = int(re.search(r"0x([\da-fA-F]+)\[p\]>", entry)[1], 16)
            if FIRST <= target < END:
                if op == "bsr" and target not in labels:
                    labels[target] = "sub_%04x" % target
            else:
                require(target in rom, "unknown external branch")
                refs[target] += 1
            targets[at] = target
        insn[at] = field
        at = pc+1
    require(at == END, "trailing prefix")
    for pc, instr in insn.items():
        if instr.startswith("enter "):
            labels.setdefault(pc, "sub_%04x" % pc)
    for pc, target in targets.items():
        if target in rom:
            token = rom[target]
        else:
            require(target in insn, "jump into prefix")
            token = labels.setdefault(target, "loc_%04x" % target)
        insn[pc] = insn[pc].split()[0]+" "+token
    require({pc for pc, op in insn.items() if op == "brxl"} ==
            {pc for pc, _ in data.SWITCH.values()}, "unmapped switch instruction")
    for addr, (pc, destinations) in data.SWITCH.items():
        require(insn[pc-3] == f"add x, #0x{addr:X}" and set(destinations) <= insn.keys(),
                f"unexpected switch at {pc:#x}")
    require(set(data.DESTINATIONS.values()) <= insn.keys(), "invalid SDK table target")
    require(labels.keys() <= insn.keys(), "label outside code")
    require((len(insn), len(targets), len(refs), sum(refs.values())) == (13275, 2226, 126, 319),
            "instruction or direct branch coverage changed")
    print("Decoded", len(insn), "instructions,", len(targets), "direct branches,",
          len(refs), "A05 ROM targets")
    return insn, labels, refs


def assembly(rows, rom):
    insn, labels, _ = decode(rows, rom)
    lines = [".variant xap2+", ".small"]
    for lo, hi, name in pieces():
        if not name.startswith("asm_"):
            continue
        lines.append(f'.section .text.{name},"ax",@progbits')
        for pc in range(lo, hi):
            if pc not in insn:
                continue
            if pc in labels:
                label = labels[pc]
                if not label.startswith("loc_"):
                    lines.append(f"\n.global {label}")
                lines.append(f"{label}:")
            lines.append("    "+insn[pc]+f"    ; {pc:04x}")
    return "\n".join(lines)+"\n"


def compile_text(out, compiler, run, rom):
    script = ['OUTPUT_ARCH("xap2+")', 'SECTIONS {']
    for pc, _, name in pieces():
        section = ".text."+name
        script.append(f"{section} {pc:#x} : AT(ADDR({section})+0x80000000) {{ *({section}) }}")
    script.append("/DISCARD/ : { *(.comment) }\n}")
    # Only memory and ROM use fixed addresses. Application calls resolve
    # through real symbols in the complementary C and assembly objects.
    for name, addr in EXTERNAL.items():
        if not FIRST <= addr < END:
            script.append(f"{name} = {rom.get(addr, hex(addr))};")
    script.extend(f"{name} = {addr:#x};" for addr, name in rom.items())
    (out/"stock.ld").write_text("\n".join(script)+"\n", encoding="ascii")
    subprocess.run([compiler, *XAP, "-O0", "-c", "control.c", "-o", "control.o"],
                   cwd=out, timeout=60, check=True)
    run("as", "-Axap2+", "-o", "stock.o", "stock.s")
    run("ld", "-T", "stock.ld", "-o", "stock.elf", "control.o", "stock.o")
    require(not run("nm", "-u", "stock.elf").strip(), "unresolved symbols")
    return read_text(out, run)


def read_text(out, run):
    blob = (out/"stock.elf").read_bytes()
    names = {name: int(value, 16) for value, name in
             re.findall(r"^([\da-fA-F]+) T (\w+)$", run("nm", "stock.elf"), re.M)}
    require(all(names.get(name) == addr for addr, name in NAMES.items()), "named code moved")
    plan = iter(pieces())
    code = []
    for line in run("objdump", "-h", "stock.elf").splitlines():
        fields = line.split()
        if len(fields) < 6 or not fields[0].isdigit():
            continue
        size, pc, address, offset = (int(v, 16) for v in fields[2:6])
        require(next(plan, None) == (pc, pc+size, fields[1].removeprefix(".text."))
                and len(code)+FIRST == pc and address == 0x80000000+pc,
                "unexpected section or range: " + line)
        code.extend(struct.unpack_from(f">{size}H", blob, offset))
    require(next(plan, None) is None and len(code) == END-FIRST, "incomplete program")
    return code


def recover(apk, bins, sdk):
    """Create editable mnemonic source once. Never overwrite a local edit."""
    layout = []
    check_pr03.verify(apk, layout=layout)
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        run = tools(out, bins)
        rom = rom_names(sdk, run)
        rows = {}

        def inspect(folder):
            listing = run("objdump", "-dz", folder/"ram.elf")
            for line in listing.split("Disassembly of section .text:")[-1].splitlines():
                fields = line.strip().split(None, 2)
                if len(fields) == 3 and re.fullmatch(r"[\da-fA-F]{1,4}:", fields[0]):
                    pc = int(fields[0][:-1], 16)
                    require(pc not in rows, "repeated instruction address")
                    rows[pc] = fields[2]

        convert(out, run, layout, original(apk, layout), stock_probe=inspect)
        require(set(rows) == set(range(8, END)), "short disassembly")
        text = assembly(rows, rom)
        SOURCE.parent.mkdir(parents=True, exist_ok=True)
        if SOURCE.exists():
            require(SOURCE.read_text(encoding="ascii") == text, "local source differs, retained as is")
        else:
            with SOURCE.open("x", encoding="ascii", newline="\n") as target:
                target.write(text)
        print("Verified local mnemonic source", SOURCE.name, sha256(text.encode("ascii")).hexdigest())


def from_source(compiler, bins, sdk):
    """Build without an APK, a disassembly process or the original executable."""
    import pr03_io_control
    import pr03_header_control
    header = list(pr03_header_control.rebuild(sdk))
    payload = pr03_io_control.rebuild()
    require(len(header) == 8 and len(payload) == 1450, "unexpected header or I/O program")
    io = struct.unpack(">725H", payload)
    require(io[0] == 912 and io[457] == 534, "bad I/O program lengths")
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        run = tools(out, bins)
        rom = rom_names(sdk, run)
        text = SOURCE.read_text(encoding="ascii")
        require(sum(s.startswith("    ") for s in text.splitlines()) == 12825, "assembly count")
        require(all(not s.strip().startswith(".") or s.startswith((".variant ", ".small", ".section ", ".global "))
                    for s in text.splitlines()), "unexpected directive")
        (out/"stock.s").write_text(text, encoding="ascii")
        (out/"control.c").write_bytes((ROOT/"firmware/probe/pr03_control.c").read_bytes())
        code = compile_text(out, compiler, run, rom)
        require(pr03_header_control.verify_prefix(sdk, out, run) == code[:648],
                "linked SDK prefix differs from assembled prefix")
    program = [*header, *io, *code]
    require(len(program) == 17589 and sha256(struct.pack(">17589H", *program)).hexdigest() == PROGRAM_HASH,
            "reconstructed program differs from stock")
    print("All 17,589 program words from source. Eight header words, 725 I/O words,",
          "634 C words and 16,222 assembly words. No APK needed for compilation.")
    return program


def check(apk, compiler, bins, sdk, *, converter=None, android=False):
    program = from_source(compiler, bins, sdk)
    generated = data.definitions(sdk)
    n = sum(v is not None for row in generated.values() for v in row)
    require(n == 1445, "unexpected data coverage")
    print("Reconstructed", n, "data words. 27 configuration words require the stock asset.")
    if not apk:
        return
    # The packaged configuration has four opaque ranges. Do not log
    # or store them. Do not use any stock word as executable input.
    text, layout = [], []
    check_pr03.verify(apk, stock_text=text, layout=layout)
    stock = original(apk, layout)
    require(program == stock[0x2008], "program differs from verified APK")
    linked = {0x2008: program}
    for base, values in generated.items():
        linked[base] = []
        for i, word in enumerate(values):
            if word is None:
                require(base == data.CONFIG and i in data.OPAQUE, "unexpected stock dependency")
                word = stock[base][i]
            linked[base].append(word)
    require(linked == stock and sum(map(len, linked.values())) == 19061, "load comparison failed")
    print(apk.name, "matched all 19,061 words across six regions.")
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        return compare_pack(apk, out, tools(out, bins), text[0], layout, stock, linked, converter, android)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--binutils", type=Path, required=True)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--stock-apk", type=Path, help="Optional comparison, read only after the build")
    parser.add_argument("--recover", type=Path, help="First run only. Recover the local assembly from a verified APK")
    args = parser.parse_args()
    compiler, bins, sdk = (p.resolve(strict=True) for p in (args.compiler, args.binutils, args.reference))
    if args.recover:
        recover(args.recover, bins, sdk)
    check(args.stock_apk, compiler, bins, sdk)
