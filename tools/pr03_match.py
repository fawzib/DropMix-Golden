"""Recompile stock PR03, check every function and optionally write an exact match.

No input listings, update connections or device operations. Code generation
never takes the reference image as input. Use the local protected profile for an independent build, and optionally
compare it to an image. Changed images cannot be saved.
"""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory

import pr03_rebuild as stock
import pr03_rom_abi
import pr03_profile
import pr03_packet_regs
from pr03_play import check_pr03, require

WAIT_CYCLE = '#define wait_cycle() __asm__ volatile ("nop")'
INLINE_ASM = re.compile(r"\b(?:asm|__asm__|__asm)\b")
FUNCTION = re.compile(r"^\w+\s+\**(\w+)\([^;\n]*\)\s*\n\{", re.M)

SOURCES = stock.ROOT / "firmware/probe/stock_c"
PROGRAM = 0x2008
ORDER = (0x9f84, PROGRAM, 0x64be, 0x6e63, 0x9950, 0x9fdc)
TRANSFER = "710eed051e7cef219bea16a089b33a377326d6018e57ba8a7a84c2b9ba0cdb45"


# The pinned layout includes the boundaries independently checked against the
# dated PR03 listing. Only C definitions and addresses go into the new link.
REQUIRED = ((stock.FIRST, stock.END),)
BOUNDARIES = "557b7890ef4c95f391164042d26cb8e9085379181d01e14c933ad8765d61f798"


def source_map(folder, symbols):
    pcs = [symbols[n] for f in folder.glob("*.c")
           for n in FUNCTION.findall(f.read_text(encoding="ascii"))]
    old = dict(stock.FUNCTIONS.values())
    bounds = sorted([*pcs, *old, stock.END])
    require(len(set(bounds)) == len(bounds), "duplicate function address")
    end = dict(zip(bounds, bounds[1:]))
    for start, stop in old.items():
        require(end.pop(start, None) == stop, "wrong control function boundary")
    fingerprint = b"".join(struct.pack(">HH", a, b) for a, b in sorted(end.items()))
    require(sha256(fingerprint).hexdigest() == BOUNDARIES, "changed C function boundaries")
    return end


def coverage(targets, end):
    spans = {a: b for a, b in stock.FUNCTIONS.values()}
    spans.update({pc: end[pc] for pc in targets})
    covered = {i for a, b in spans.items() for i in range(a, b)}
    require(len(covered) == sum(b-a for a, b in spans.items()), "overlap in C map")
    for start, stop in REQUIRED:
        missing = set(range(start, stop)) - covered
        if missing:
            raise ValueError(f"lost C coverage at {min(missing):04x}")
    return spans


def report_ranges(spans):
    for start, stop, purpose in [
        (stock.FIRST, 0x056d, "SDK prefix"),
        (0x056d, 0x137e, "startup, link and settings"),
        (0x137e, 0x301c, "board and game"),
        (0x301c, stock.END, "support and SDK"),
    ]:
        words = sum(max(0, min(stop, b) - max(start, a)) for a, b in spans.items())
        print(f"{start:04x}..{stop-1:04x} {purpose}  {words}/{stop-start} words in C")


class Reference:
    """Use the stock control metadata only for identical, fixed-layout comparisons."""

    def __init__(self, raw, definitions):
        require(sha256(raw).hexdigest() == check_pr03.SHA256, "wrong PR03 reference")
        self.raw = raw
        self.words = [int(row.split()[1], 16) for row in raw.splitlines()[1:]]
        require(len(self.words) == 19088, "wrong record count")
        self.header = self.words[:27]
        self.sections = {}
        self.layout = []
        at = 27
        for i, base in enumerate(ORDER):
            offset, address, size = self.header[3+i*4:6+i*4]
            require((offset, address) == (at*2, base) and size % 2 == 0, "invalid section")
            self.layout.append(check_pr03.Region(offset, address, size))
            if base == PROGRAM:
                require(size == 35178, "program length")
                self.code = self.words[at:at+size//2]
            else:
                values = list(definitions[base])
                require(len(values) == size//2, "data length")
                for j, value in enumerate(values):
                    if value is None:
                        require(base == stock.data.CONFIG and j in stock.data.OPAQUE,
                                "unrecognized stock input")
                        values[j] = self.words[at+j]
                self.sections[base] = values
            at += size//2
        require(at == len(self.words), "trailing records")

    def compare_xuv(self, program, out, run, converter=None):
        """Repack all six linked regions. An optional private SDK runner regenerates the header."""
        regions = self.sections | {PROGRAM: program}
        original = {}
        for offset, base, size in self.layout:
            original[base] = self.words[offset//2:(offset+size)//2]
        return stock.compare_pack(None, out, run, self.raw.decode("ascii"), self.layout,
                           original, regions, converter, False)

    def verify(self, program, label):
        words = list(self.header)
        for base in ORDER:
            words.extend(program if base == PROGRAM else self.sections[base])
        require(len(words) == 19088, label + " changed length")
        if words != self.words:
            pos = next(i for i, pair in enumerate(zip(words, self.words)) if pair[0] != pair[1])
            raise ValueError(f"{label} differs at firmware byte {pos*2:#x}")
        payload = struct.pack("<19088H", *words)
        require(sha256(payload).hexdigest() == TRANSFER, label + " changed the transfer")
        text = "// Control Header\r\n" + "".join(
            f"@{2*i:06X}   {w:04X}\r\n" for i, w in enumerate(words))
        result = text.encode("ascii")
        require(result == self.raw, label + " changed the file")
        return result


def listing(source):
    """Take exact boundaries from the pinned mnemonic listing and existing C map."""
    require(sha256(source.encode("ascii")).hexdigest() ==
            "142c10b9e02d4d4a13f1232b824e84d5315e6f7fd878149747350dd8ed294a67",
            "wrong PR03 assembly baseline")
    labels, rows, pending = {}, {}, []
    for line in source.splitlines():
        if line.endswith(":"):
            pending.append(line[:-1])
        if line.startswith("    "):
            op, addr = line.split(";")
            pc = int(addr, 16)
            for name in pending:
                if not name.startswith("loc_"):
                    labels[pc] = name
            rows[pc] = (pending, op.strip())
            pending = []
    # Address-taken entries without a prologue or a direct call. Six
    # appear in the SDK table. Three are passed to a registration call.
    registrations = {0x365e: 0x37ff, 0x3664: 0x37f4, 0x3c27: 0x3c0e}
    for pc in (*registrations, 0x3afd, 0x3b1a, 0x3bed, 0x4026, 0x430d, 0x4391):
        require(pc in rows and pc not in labels, "unexpected SDK boundary")
        if pc in registrations:
            require(rows[registrations[pc]][1].endswith(f"#0x{pc:04X}"), "callback reference")
        else:
            require(pc in stock.data.DESTINATIONS.values(), "callback evidence")
        labels[pc] = f"callback_{pc:04x}"
        rows[pc][0].append(labels[pc])
    # sm_ram.o has three exported functions. The third follows the
    # five-argument feature setup and has no direct caller in the image.
    require(rows[0x352][1] == "leave #0x3" and rows[0x353][1] == "tst @0xFFE1"
            and 0x353 not in labels, "unexpected SDK feature boundary")
    labels[0x353] = "sdk_distribution"
    rows[0x353][0].append(labels[0x353])
    bounds = sorted([*labels, *(a for a, _ in stock.FUNCTIONS.values()), stock.END])
    require(len(set(bounds)) == len(bounds) and len(rows) == 12825, "unexpected XAP map")
    end = {a: b for a, b in zip(bounds, bounds[1:]) if a in labels}
    return labels, rows, end


def declarations(folder):
    symbols = {}
    for header in sorted(folder.glob("*.h")):
        for line in header.read_text(encoding="ascii").splitlines():
            if INLINE_ASM.search(line):
                require(header.name == "bus.h" and line == WAIT_CYCLE, "unexpected inline assembly")
            match = re.search(r"(\w+)(?:\([^;]*\)|(?:\[\d*\])+)?;\s*/\* ([0-9a-f]{4}) \*/$", line)
            if match:
                name, pc = match.groups()
                require(name not in symbols, "duplicate declaration " + name)
                symbols[name] = int(pc, 16)
    return symbols


def compile_c(out, compiler, folder, symbols, end):
    targets, objects = {}, []
    options = {
        "events.c": ("-O0", "events"),
        "opt_client_records.c": ("-Os -fno-tree-ter -fno-crossjumping -fno-tree-sra", "records"),
        "opt_temperature.c": ("-Os -fno-tree-vrp -fno-tree-loop-optimize", "temperature"),
        "opt_packet_callbacks.c": ("-Os -fno-tree-sink", "packet"),
    }
    for flags, files, stem in [
        ("-O0", sorted(f for f in folder.glob("*.c") if not f.name.startswith("opt_") and f.name not in options), "app"),
        ("-Os", sorted(f for f in folder.glob("opt_*.c") if f.name not in options), "opt"),
        *((flags, [folder/file], stem) for file, (flags, stem) in options.items() if (folder/file).exists()),
    ]:
        if not files:
            continue
        text = "\n".join(f.read_text(encoding="ascii") for f in files)
        require(not INLINE_ASM.search(text), "inline assembly in new C")
        for name in FUNCTION.findall(text):
            require(name in symbols, "missing address for " + name)
            pc = symbols[name]
            require(pc in end and pc not in targets, "bad entry " + name)
            targets[pc] = name
        (out/(stem+".c")).write_text(text, encoding="ascii")
        obj = stem + ".o"
        subprocess.run([compiler, *stock.XAP, *flags.split(), "-I", str(folder), "-S", stem+".c", "-o", stem+".s"],
                       cwd=out, check=True, timeout=90)
        asm = out/(stem+".s")
        source = asm.read_text(encoding="ascii")
        if stem == "events":
            source = pr03_rom_abi.direct_frame_access(source)
        if stem == "packet":
            source = pr03_packet_regs.allocate(source, ordinary_objects=True)
        asm.write_text(pr03_rom_abi.lower(source),
                       encoding="ascii", newline="\n")
        subprocess.run([compiler, *stock.XAP, *flags.split(), "-c", stem+".s", "-o", obj],
                       cwd=out, check=True, timeout=90)
        objects.append(obj)
    require(targets, "no converted functions found")
    return targets, objects


def xap_header(sdk, auxiliary):
    """Recreate the two relocated pointers and six bitmap words from A05."""
    import pr03_header_control as header
    archive = header._a05(sdk, "libgatt_lib_ram.a")
    main = header._sections(archive, 0x399aa)
    patch = header._sections(archive, 0x486e0)
    aux = header._sections(archive, 0x3b4f2)
    require(aux[".hw_patch"][1] == struct.pack(">457H", *auxiliary),
            "compiled auxiliary program differs from A05")
    entry = header._pointer(main, "RAM_APP_INIT", ".text.ram_app_init", b"ram_app_init", 0x3bf6)
    table = header._pointer(patch, "FW_PATCH_TABLE", ".data.patch_table_data",
                            b"___libgatt_lib_db_4542", 0x6f87)
    return [entry, *struct.unpack(">6H", patch["FW_PATCH_BITMAP"][1]), table]


def save_verified(path, result):
    """Only write a byte-identical new file. Never replace an existing file."""
    require(sha256(result).hexdigest() == check_pr03.SHA256, "output is not factory PR03")
    with path.open("xb") as stream:
        stream.write(result)
    require(path.read_bytes() == result, "disk verification failed")
    print(f"Verified rebuilt file {path} SHA-256 {check_pr03.SHA256}")


def link(out, run, sections, objects, symbols, targets, diagnostic=False, switches=None):
    script = ['OUTPUT_ARCH("xap2+")', 'SECTIONS {']
    for pc, _, name in sections:
        key = ".text." + name
        script.append(f"{key} {pc:#x} : AT(ADDR({key})+0x80000000) {{ *({key}) }}")
    tables = {}
    for base, (jump, destinations) in stock.data.SWITCH.items():
        for pc, stop, name in sections:
            if pc <= jump < stop and pc in targets:
                key = ".rodata." + name
                script.append(f"{key} {base:#x} : {{ *({key}) }}")
                tables[key] = (pc, base, [dest-jump-1 for dest in destinations])
    script.append("/DISCARD/ : { *(.comment) }\n}")
    for name, value in symbols.items():
        script.append(f"{name} = {value:#x};" if isinstance(value, int) else f"{name} = {value};")
    (out/"match.ld").write_text("\n".join(script)+"\n", encoding="ascii")
    # Allow oversized candidates to be inspected only in diagnostic mode.
    flags = ["--no-check-sections"] if diagnostic else []
    run("ld", *flags, "-T", "match.ld", "-o", "match.elf", *objects)
    require(not run("nm", "-u", "match.elf").strip(), "unresolved references")
    blob = (out/"match.elf").read_bytes()
    result = {}
    for line in run("objdump", "-h", "match.elf").splitlines():
        fields = line.split()
        if len(fields) < 6 or not fields[0].isdigit():
            continue
        size, pc, address, offset = (int(v, 16) for v in fields[2:6])
        if fields[1] in tables:
            owner, base, values = tables.pop(fields[1])
            actual = list(struct.unpack_from(f">{size}H", blob, offset))
            require(pc == address == base and size == len(values), "switch placement " + fields[1])
            require(values == actual, "changed switch targets " + fields[1])
            if switches is not None:
                switches.setdefault(owner, []).append((base, actual))
            continue
        name = fields[1].removeprefix(".text.")
        require(fields[1].startswith(".text.") and pc not in result and (diagnostic or address == pc+0x80000000),
                "unexpected linked section " + line)
        result[pc] = (name, list(struct.unpack_from(f">{size}H", blob, offset)))
    require(not tables, f"missing switch tables {list(tables)}")
    require(set(result) == {pc for pc, _, _ in sections}, "unaccounted linked section")
    for pc, stop, name in sections:
        actual, words = result[pc]
        require(name == actual and (diagnostic or len(words) == stop-pc),
                f"{name} expected {stop-pc} words, linked {len(words)}")
    return result


# These are instruction-byte boundaries, relative to each independent 8051.
# A function can start or end in the middle of an XAP word.
AUX = (("poll_events", 86), ("clear_state_bit", 13), ("dispatch_state", 56),
       ("adjust_pair", 71), ("save_pair", 177), ("compare_counters", 177),
       ("compare_samples", 39), ("merge_flags", 97), ("serve_request", 116),
       ("inspect_request", 80))
IO = (("reset_vector", 3), ("external_interrupt", 2), ("initialize", 73),
      ("handle_request", 53), ("transfer", 87), ("special", 316))


def compile_peripherals():
    try:
        from pr03_aux_c import compile_aux
    except ModuleNotFoundError as exc:
        if exc.name != "pycparser":
            raise
        raise ValueError("Auxiliary C requires pycparser. Run with uv run --with pycparser==3.0") from exc
    from pr03_io_c import compile_io
    return compile_aux(), compile_io()


def verify_peripherals(program, ref, images, checkpoints=None):
    """Check cumulative changes in bytes and independently construct the final words."""
    packed = []
    for title, start, stop, expected, sections in [
        ("aux", 0x10, 0x1d9, AUX, images[0]), ("io", 0x1d9, stock.FIRST, IO, images[1])
    ]:
        count = stop - start - 1
        index = start - 8
        require(tuple((name, len(data)) for name, data in sections) == expected,
                f"{title} changed function boundaries")
        require(sum(n for _, n in expected) == 2*count, f"{title} changed program length")
        fmt = f"<{count}H"
        if ref is not None:
            require(program[index] == 2*count, f"{title} changed reference length")
            working = bytearray(struct.pack(fmt, *program[index+1:stop-8]))
        result = bytearray()
        for name, body in sections:
            offset = len(result)
            result.extend(body)
            if ref is not None:
                working[offset:len(result)] = body
                program[index+1:stop-8] = struct.unpack(fmt, working)
                ref.verify(program, f"{title}.{name}")
            if checkpoints is not None:
                pr03_profile.check_body(checkpoints, f"{title}.{name}", body)
            print(f"PASS-8051 {title} {offset:04x} {len(body):3} {name}")
        # Build this independently from the compiler's output, without any
        # bytes from the baseline or from the cumulative test buffer.
        packed.extend([len(result), *struct.unpack(fmt, result)])
        print(f"{title} matched all {len(result)} instruction bytes from C.")
    require(len(packed) == 725, "incomplete 8051 programs")
    return packed


def run_check(options, folder=SOURCES, *, converter=None):
    folder = folder.resolve()
    symbols = declarations(folder)
    end = source_map(folder, symbols)
    with TemporaryDirectory() as tmp:
        out = Path(tmp)
        run = stock.tools(out, options.binutils)
        targets, objects = compile_c(out, options.compiler, folder, symbols, end)
        rom = {name: addr for addr, name in stock.rom_names(options.reference, run).items()}
        external = {k: v for k, v in stock.EXTERNAL.items() if not stock.FIRST <= v < stock.END}
        external.update({"$XAP_AH": 0xffe0, "$XAP_UXL": 0xffe3})
        bindings = {k: v for k, v in symbols.items() if k not in targets.values()}
        if options.diagnose:
            ref = Reference(options.image.read_bytes(), stock.data.definitions(options.reference))
            plan = [(pc, end[pc], name) for pc, name in sorted(targets.items())]
            linked = link(out, run, plan, objects, rom | external | bindings, targets, True)
            errors = []
            for pc, stop, name in plan:
                actual = linked[pc][1]
                want = ref.code[pc-8:stop-8]
                if actual != want:
                    errors.append(name)
                    diff = next((i for i, (x, y) in enumerate(zip(actual, want)) if x != y),
                                min(len(actual), len(want)))
                    print(f"{pc:04x} {name} length {len(actual)}/{len(want)} first delta +{diff}")
            print("Diagnostics only.", len(errors), "mismatches in", len(plan), "functions.")
            for name in options.show:
                print(run("objdump", "-dz", "-j", ".text."+name, "match.elf"))
            return not errors

        spans = coverage(targets, end)
        plan = sorted([(pc, end[pc], name) for pc, name in targets.items()] +
                      [(a, b, name) for name, (a, b) in stock.FUNCTIONS.items()])
        (out/"control.c").write_bytes((SOURCES.parent/"pr03_control.c").read_bytes())
        subprocess.run([options.compiler, *stock.XAP, "-O0", "-c", "control.c", "-o", "control.o"],
                       cwd=out, check=True, timeout=60)
        imports = {k: v for k, v in bindings.items() if k not in stock.FUNCTIONS}
        switches = {}
        linked = link(out, run, plan, [*objects, "control.o"],
                      rom | external | imports, targets, switches=switches)
        images = compile_peripherals()
        definitions = stock.data.definitions(options.reference)
        # A source build can run with neither a .img file nor a listing.
        # Optional audit mode also checks the full cumulative file at each step.
        profile = getattr(options, "profile", None)
        ref = Reference(options.image.read_bytes(), definitions) if options.image is not None else None
        require(ref is not None or profile is not None, "missing profile or reference")
        program = ref.code.copy() if ref is not None else None
        checkpoints = pr03_profile.checkpoints()
        parts = {base: list(row) for base, row in definitions.items()}
        for pc, stop, name in plan:
            section = linked[pc][1]
            for base, table in switches.get(pc, []):
                i = base - stock.data.CONSTANTS
                parts[stock.data.CONSTANTS][i:i+len(table)] = table
                if ref is not None:
                    ref.sections[stock.data.CONSTANTS][i:i+len(table)] = table
            if ref is not None:
                program[pc-8:stop-8] = section
                ref.verify(program, name)
            pr03_profile.check_body(checkpoints, "xap."+name, struct.pack(f">{len(section)}H", *section))
            print(f"PASS {pc:04x} {stop-pc:3} {name}")
        packed = verify_peripherals(program, ref, images, checkpoints)
        require(not checkpoints, "unverified functions")
        combined = [*xap_header(options.reference, packed[:457]), *packed]
        for pc, stop, _ in plan:
            require(len(combined) == pc-8, "gap in final program")
            combined.extend(linked[pc][1])
        require(sha256(struct.pack(">17589H", *combined)).hexdigest() == stock.PROGRAM_HASH,
                "wrong complete program")
        if profile is not None:
            result = pr03_profile.package(profile, parts, combined, ORDER, TRANSFER)
            print("Built all six regions using source and the protected factory profile.")
            if ref is not None:
                require(ref.verify(combined, "full link") == result, "profile differs from reference")
            else:
                # Parse only our new, digest-checked output for the XUV cross-check.
                ref = Reference(result, parts)
        else:
            result = ref.verify(combined, "full link")
        converted = ref.compare_xuv(combined, out, run, converter)
        if converter is not None:
            require(converted == result, "converter disagrees with complete link")
            result = converted
        if getattr(options, "output", None) is not None:
            save_verified(options.output, result)
        report_ranges(spans)
        if getattr(options, "remaining", False):
            print("No remaining assembly functions in the verified PR03 layout.")
        count = sum(end[pc]-pc for pc in targets)
        total = sum(b-a for a, b in spans.items())
        size = stock.END - stock.FIRST
        print(f"{len(targets)} new functions, {count} words. Total {len(spans)} C functions,"
              f" {total}/{size} XAP words. {size-total} XAP words still in assembly.")
        print(f"{sum(map(len, switches.values()))} compiler-generated switch tables matched.")
        print(f"{len(AUX)+len(IO)} 8051 entries, 1,446/1,446 instruction bytes from C.")
        if options.image is not None:
            print("Every step and the final link matched 38,176 payload bytes and 305,427 file bytes.")
        else:
            print("371 function digests, 38,176 payload bytes and 305,427 file bytes verified.")
            print("No firmware image used as input.")
        return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, help="Private user-protected factory configuration")
    parser.add_argument("--image", type=Path, help="Optional stock image for the cumulative byte audit")
    for arg in ("compiler", "binutils", "reference"):
        parser.add_argument("--"+arg, required=True, type=lambda s: Path(s).resolve(strict=True))
    parser.add_argument("--diagnose", action="store_true", help="Inspect only the candidate C sections")
    parser.add_argument("--show", nargs="*", default=[], help="Disassemble named diagnostic sections")
    parser.add_argument("--remaining", action="store_true", help="List unconverted XAP ranges after verification")
    parser.add_argument("--output", type=Path, help="Write a new .img only after exact verification")
    args = parser.parse_args()
    if not args.profile and not args.image:
        parser.error("supply --profile for a source build or --image for a comparison")
    if args.diagnose and not args.image:
        parser.error("--diagnose requires --image")
    if args.diagnose and args.output:
        parser.error("--output requires the full check")
    if args.diagnose and args.remaining:
        parser.error("--remaining requires the full check")
    if args.show and not args.diagnose:
        parser.error("--show requires --diagnose")
    if not run_check(args):
        raise SystemExit(1)
