"""Offline A05 ABI and linker check. Only run from xap_objects.py.

No hardware transport or installer. The link fixture is missing all DropMix
drivers and exists solely to compare reference memory maps.
"""
from hashlib import sha256
import os
import re
import shutil
import struct
import subprocess

from check_firmware import ROOT, XAP

COMPILER = "lib/gcc/xap-local-xap/4.3.4/"
A05 = "lib/CSR101x_A05/"
OTA = ("OtaReadCurrentApp", "OtaWriteCurrentApp", "OtaReset")
INPUTS = {
    "lib/otau/v6/libotau.a": "fb464ea779460e6ac301b5d5bdb2597d0c56542467bc8068e7d3d8580a15079d",
    A05 + "rom_img.elf": "f791002c4f5687cd1b8a4d71d67939177e0bf27b380ffeb73576f8831ea9447a",
    A05 + "libgatt_lib_ram.a": "6867e050dd1356a8eeffb4d8781fc5deecc868058a62ccaf05c2cbe118cd96ad",
    COMPILER + "libgcc.a": "e0ca871705837d7dcfb37651eca4f582b6a54014fb0551bda8345b18d4b11f16",
    A05 + "xap_ram_rom.ld": "4808044348b2e6c51f576b35be8471952b4cc196987670cd7e45732c9e9fb5b9",
    A05 + "external_syms.ld": "5bd16ea789e9a190f0f66c5712eef2a5384b415944301a327674a2ef97e85ef2",
    A05 + "memory.cfg": "bb114863e542b054f24d4ab65c69e6abcac07aefd0e8751b7ca073df6f6e9317",
}
CALLBACKS = {"AppPowerOnReset", "AppInit", "AppProcessSystemEvent", "AppProcessLmEvent"}
# These paths must survive section garbage collection. No address, GPIO or
# requested tag type is inferred from the reference linker configuration.
ROOTS = """golden_csr_start golden_csr_recovery_boot golden_csr_run_reader golden_csr_handles_lm golden_csr_install golden_csr_now
golden_csr_quiesce golden_csr_consumes_button board_prepare_update
board_begin_play board_writer_bind board_observe board_disconnected
board_reader_fault board_game_open board_game_end board_game_expect
board_game_add board_game_summary board_game_stack board_game_details
board_game_card slrc610_attach slrc610_bus_lost slrc610_exchange slrc610_faulted""".split()
REGISTERS = {"slrc610_attach", "slrc610_exchange"}
FRAMES = {"slrc610_attach_command", "slrc610_command"}
REPORTS = {"board_game_expect", "board_game_add", "board_game_summary", "board_game_stack",
           "board_game_details", "board_game_card"}
# Model a native scanner feeding selected stickers to the existing read
# path. No new ATT handlers, writer, timer or reports may be linked.
PLAY = """golden_csr_start golden_csr_now board_slrc610_services board_begin_play
board_game_open board_game_resolve board_game_end board_disconnected
board_prepare_update board_reader_fault slrc610_bus_lost slrc610_faulted""".split()
WRITE_PATHS = """golden_tick golden_begin board_enable_nfc board_command apply_command board_tick
board_writer_write board_writer_bind golden_csr_handles_lm golden_csr_install
golden_csr_access write_compact write_block write_message write_v""".split()


def integration_estimate(reference):
    """Compare fixture deltas. The combined link accounts for the entire new pool."""
    from golden_service import service_words
    timer = (reference / "include/CSR101x_A05/timer.h").read_text(encoding="latin1")
    words, = re.findall(r"^#define\s+SIZEOF_APP_TIMER\s+(\d+)\b", timer, re.M)
    service = len(service_words())
    print("Incremental service and timer cost in words", service, "+", words)
    return service + int(words)


def reference_headers(out, reference):
    for rel in ("include/stdint.h", "include/stddef.h", "include/stdbool.h", "include/string.h",
                "include-fixed/limits.h", "include-fixed/syslimits.h"):
        path = reference / COMPILER / rel
        shutil.copyfile(path, out / "test" / path.name)


def linked_constants(elf):
    data = elf.read_bytes()
    if (data[:6] != b"\x7fELF\x01\x02" or struct.unpack_from(">HH", data, 16) != (2, 0x9ba0)
            or struct.unpack_from(">I", data, 36)[0] != 2):
        raise ValueError("Expected an XAP2+ test executable")
    start, = struct.unpack_from(">I", data, 32)
    step, count = struct.unpack_from(">HH", data, 46)
    if step != 40 or start + count * step > len(data):
        raise ValueError("Bad link result")
    blocks = []
    for pos in range(start, start + step * count, step):
        _, kind, flags, _, offset, length = struct.unpack_from(">6I", data, pos)
        if kind == 1 and flags & 7 == 2:
            if offset + length > len(data):
                raise ValueError("Bad read-only section")
            blocks.append(data[offset:offset+length])
    return blocks


def reference_link(out, cc, tools, reference, check_catalog, layout=(), stock=None, record_object=None,
                   replay_inputs=None, mapped_only=False, check_packing=False, check_survey=False):
    flags_profile = ["-DGOLDEN_MAPPED_ONLY=1"] if mapped_only else []
    for name, expected in INPUTS.items():
        source = reference / name
        data = source.read_bytes()
        if source.suffix in (".cfg", ".ld"):
            data = data.replace(b"\r\n", b"\n")
        if sha256(data).hexdigest() != expected:
            raise SystemExit(f"Unexpected A05 reference file {name}")
        (out / source.name).write_bytes(data)

    def invoke(command, *args, check=True):
        return subprocess.run([command, *args], cwd=out, timeout=90, text=True,
                              capture_output=True, check=check)

    def binary(name):
        return tools / ("xap2-" + name + (".exe" if os.name == "nt" else ""))

    def symbols(name, option):
        lines = invoke(binary("nm"), option, name).stdout.splitlines()
        return {line.split()[-1] for line in lines if line.strip()}

    def link(*inputs):
        # Retain the v6 application updater in both measurements. This tests
        # linkage only. Nothing calls into the updater or generates an image.
        return invoke(binary("ld"), "-L.", "-T", "xap_ram_rom.ld", "--just-symbols=rom_img.elf",
                      *inputs, *("-u" + f for f in OTA), "libotau.a", "-lgatt_lib_ram", "libgcc.a",
                      "-Map=test.map", "-o", "test.elf",
                      check=False)

    # Unmodified A05 linker script and libraries alone cannot supply
    # application behavior. Check the exact missing callback set first.
    negative = link("modules.o")
    errors = [s for s in negative.stderr.splitlines() if s and "In function" not in s]
    missing = {m.group(1) for s in errors if (m := re.search(r"undefined reference to .(\w+).$", s))}
    if (not negative.returncode or missing != CALLBACKS or
            any("undefined reference to" not in line for line in errors)):
        raise SystemExit("Unexpected missing-application result\n" + negative.stderr)
    print("Missing without a native application", *sorted(missing))
    rom = symbols("rom_img.elf", "--undefined-only")
    inherited = {"persistent_mem", "ptest_slut"}
    if not inherited <= rom:
        raise SystemExit("Unexpected reference ROM imports")
    shutil.copyfile(ROOT / "tools/xap_link_test.c", out / "fixture.c")
    for name in ("baseline", "extension"):
        flags = ["-DGOLDEN_LINK_EXTENSION"] if name == "extension" else []
        compiled = invoke(cc, *XAP, *flags_profile, "-nostdinc", "-Itest", "-DGOLDEN_LINK_TEST", *flags,
                          "-c", "fixture.c", "-o", name + ".o", check=False)
        if compiled.returncode:
            raise SystemExit(compiled.stderr)

    shutil.copyfile(ROOT / "firmware/playback.c", out / "firmware/playback.c")
    result = invoke(cc, *XAP, *flags_profile, "-nostdinc", "-Itest", "-DGOLDEN_LINK_TEST",
                    "-c", "firmware/playback.c", "-o", "decoder.o", check=False)
    if result.returncode:
        raise SystemExit(result.stderr)
    # This toolchain cannot combine -r and --gc-sections. Retain only the
    # decoder and its own helpers. Neither PR03 nor any SDK binary is input
    # to this partial link. Check it again in the normal A05 link below.
    helpers = {"golden_read_compact", "golden_read_ndef", "board_catalog_id",
               "golden_equal", "golden_slix2", "board_decode_record"}
    keep = [".text." + s for s in sorted(helpers | {"payload"})]
    keep += [".rodata", ".rodata.mime", ".rodata.gaps.*"]
    sections = "\n".join(f"{name.rstrip('.*')} : {{ *({name}) }}" for name in keep)
    (out / "play.ld").write_text('OUTPUT_ARCH("xap2+")\nSECTIONS {\n' + sections +
                                  '\n/DISCARD/ : { *(*) } }\n', encoding="ascii")
    invoke(binary("ld"), "-r", "-T", "play.ld", "-o", "filtered.o", "decoder.o", "modules.o")
    sizes = [s for s in symbols("filtered.o", "--defined-only") if s.startswith("__size_of_")
             and s[len("__size_of_"):] not in helpers]
    invoke(binary("objcopy"), "--strip-unneeded", "-Kpayload", *("-N" + s for s in sorted(sizes)),
           "filtered.o", "playback.o")
    remaining = symbols("playback.o", "--undefined-only")
    if remaining - {"$XAP_AH", "$XAP_AL", "$XAP_UXL", "$XAP_UY", "memcpy"}:
        raise SystemExit(f"Unexpected playback object imports {remaining}")
    from xap_objects import allocated
    constants = []
    footprint = allocated(out / "playback.o", constants)
    if footprint[2:] != (0, 0):
        raise SystemExit("The isolated decoder must have no persistent state")
    check_catalog(out, constants)
    print("Relocatable playback object in words", footprint, "imports", *sorted(remaining))

    linked_decoder = None

    def measure(name, extra, collect=True):
        nonlocal linked_decoder
        native = name == "baseline"
        decoder = name == "decoder"
        playback = name.startswith("play only")
        required = [] if native else ROOTS + extra
        if decoder:
            required = ["board_decode_record"]
        if playback:
            required = PLAY + sorted(REGISTERS) + extra
        if "discovery" in name:
            required.append("board_game_discover_v")
        if name.endswith("frame"):
            required = [s for s in required if s not in REGISTERS] + sorted(FRAMES)
        resolve = name.startswith("native game")
        if resolve:
            required = [s for s in required if s not in REPORTS] + ["board_game_resolve"]
        args = ["--gc-sections"] if collect else []
        args += ["-u" + symbol for symbol in required]
        if decoder or playback:
            args += ["baseline.o", "playback.o" if decoder else "modules.o"]
        else:
            args += ["baseline.o"] if native else ["extension.o", "modules.o"]
        result = link(*args)
        if result.returncode or result.stderr:
            raise SystemExit(f"Reference link failed ({name})\n{result.stderr}")
        elf = out / "test.elf"
        try:
            defined = symbols(elf.name, "--defined-only")
            pending = symbols(elf.name, "--undefined-only")
            if pending != inherited:
                raise SystemExit(f"Unexpected reference imports {sorted(pending)}")
            need = CALLBACKS | set(required) | set(OTA)
            constants = linked_constants(elf)
            if decoder:
                unexpected = {s for s in defined if s.startswith(("golden_", "board_", "slrc610_"))} - helpers
                if unexpected:
                    raise SystemExit(f"Unexpected controller code in decoder test {sorted(unexpected)}")
                need.update(helpers)
                check_catalog(out, constants)
                if replay_inputs:
                    from pr03_play import TargetDecoder, target_replay
                    linked_decoder = TargetDecoder(elf, lambda tool, *xs: invoke(binary(tool), *xs).stdout,
                                                   helpers)
                    target_replay(linked_decoder, replay_inputs, stock)
            elif playback:
                unexpected = set(WRITE_PATHS) & defined
                if unexpected:
                    raise SystemExit(f"Unexpected code in playback test {sorted(unexpected)}")
                need.update(("board_catalog_id", "golden_read_compact", "golden_read_ndef"))
                check_catalog(out, constants)
            elif not native:
                need.update(("golden_tick", "board_writer_write", "board_catalog_id"))
                if not resolve:
                    need.add("board_sticker_id")
                check_catalog(out, constants)
            if need - defined:
                raise SystemExit(f"Missing linked paths {sorted(need - defined)}")
            if ("golden_csr_pio_attach" in defined) != ("golden_csr_pio_attach" in extra):
                raise SystemExit("Unexpected PIO inclusion")
            if collect and defined & (FRAMES | REGISTERS) != set(required) & (FRAMES | REGISTERS):
                raise SystemExit("Unexpected reader path survived garbage collection")
            if collect and defined & (REPORTS | {"board_game_resolve"}) != set(required) & (REPORTS | {"board_game_resolve"}):
                raise SystemExit("Unexpected game path survived garbage collection")
            if stock and name == "native game + discovery + mailbox":
                from pr03_antenna import check_target_mailbox
                from pr03_update import TargetFilter, UpdateReplay, after_timeout, check_update
                from pr03_recovery import check_guard
                from pr03_button import check_button, check_stock

                def inspect(tool, *xs):
                    return invoke(binary(tool), *xs).stdout

                prefilter = TargetFilter(elf, inspect)
                check_update(stock, prefilter)
                check_guard(elf, inspect, stock, prefilter)
                check_stock(stock)
                check_button(elf, inspect, stock, prefilter)
                if mapped_only:
                    from pr03_start import reference_startup
                    reference_startup(out,cc,invoke,binary,stock,required,layout,planned,replay_inputs,
                                      check_packing, check_survey)
                app = UpdateReplay(stock)
                check_target_mailbox(elf, inspect, stock, replay_inputs, linked_decoder,
                                     lambda driver: after_timeout(app, prefilter, driver))
                print("Both timed-out transfers remained pending through the stock reset request.")
            text = (out / "test.map").read_text(encoding="latin1")
            if stock and native and collect:
                import xap_scope
                xap_scope.compare(stock, elf, text, lambda tool, *xs: invoke(binary(tool), *xs).stdout)

            def symbol(label, rhs=r"\."):
                matches = re.findall(r"^\s*(0x[\da-fA-F]+)\s+" + label + r"\s*=\s*" + rhs + r"\s*$", text, re.M)
                if len(matches) != 1:
                    raise SystemExit(f"Ambiguous linker mark {label}")
                return int(matches[0], 16)

            if layout and (symbol("DATA_RAM_START", "0x2000") + 8 != layout[1].start
                           or symbol("DATA_CSTORE_START", "0x9f84") != layout[0].start
                           or "ASSERT ((DATA_APPDATA_END > DATA_DATA_END)" not in text):
                raise SystemExit("PR03 and reference memory assumptions do not match")
            return (symbol("PROG_APPCODE_END"), symbol("DATA_DATA_END"),
                    symbol("DATA_APPDATA_END", "0x8f00"))
        finally:
            elf.unlink(missing_ok=True)

    if layout:
        planned = integration_estimate(reference)
    for collect in (True, False):
        control = measure("baseline", [], collect)
        print("Reference baseline endpoints", *(hex(n) for n in control[:2]), "section GC", collect)
        if layout:
            budget = control[2] - layout[3].end - 1
            print("Conditional maximum growth from Settings PR03", budget, "words under A05 limit")
        variants = [("PIO", ["golden_csr_pio_attach"])]
        if collect:
            code, end, limit = measure("decoder", [])
            if code <= control[0] or end <= control[1] or limit != control[2]:
                raise SystemExit("Unexpected decoder endpoints")
            print("Decoder alone, code delta", code-control[0], "total delta", end-control[1],
                  "words. Requires already-read, classified records. No reader or writer.")
            for transport in ("frame", "register"):
                name = "play only + " + transport
                code, end, limit = measure(name, [])
                if code <= control[0] or end <= control[1] or limit != control[2]:
                    raise SystemExit("Unexpected play-only endpoints")
                print(name, "code delta", code-control[0], "total delta", end-control[1],
                      "words. No writer or extra Bluetooth service. Requires native discovery.")
                name = "play only + discovery + " + transport
                code, end, limit = measure(name, [])
                print(name, "code delta", code-control[0], "total delta", end-control[1],
                      "words. Includes ISO 15693 discovery. Requires native antenna ownership.")
            switch = ["golden_csr_reader_attach", "slrc610_attach_mode", "slrc610_window"]
            mailbox = ["golden_csr_mailbox_attach", "slrc610_attach_mode", "slrc610_window"]
            name = "play only + discovery + mode switch"
            code, end, limit = measure(name, switch)
            print(name, "code delta", code-control[0], "total delta", end-control[1],
                  "words. Includes protocol change. Requires native tuning and ownership.")
            name = "play only + discovery + mailbox"
            code, end, limit = measure(name, mailbox)
            print(name, "code delta", code-control[0], "total delta", end-control[1],
                  "words. Includes bounded mailbox and protocol change.")
            variants.append(("native game + discovery + frame", []))
            variants.append(("native game + discovery + register", []))
            variants.append(("native game + discovery + peripheral", ["golden_csr_reader_attach"]))
            variants.append(("native game + discovery + mode switch", switch))
            variants.append(("native game + discovery + mailbox", mailbox))
            variants[:0] = [("native game + frame", []), ("native game + register", []),
                            ("native game + PIO", ["golden_csr_pio_attach"]),
                            ("frame", []), ("register", [])]
        for name, extra in variants:
            prog, end, limit = measure(name, extra, collect)
            if prog <= control[0] or end <= control[1] or limit != control[2]:
                raise SystemExit("Unexpected reference endpoints")
            print(name, "code delta", prog-control[0], "total delta", end-control[1], "words")
            if layout:
                margin = budget - (end - control[1]) - planned
                print("  Estimated margin", f"{margin:+d}", "words",
                      "OVER LIMIT" if margin < 0 else "before native bindings, unproven")
    print("Both fixtures retain ROM imports", *sorted(inherited))
    print("Retained v6 functions", *OTA)
    if record_object:
        with record_object.open("xb") as dest:
            dest.write((out / "playback.o").read_bytes())
        print("Saved application object for offline review only", record_object.name)
    print("Link test only. No PR03 drivers, OTA transfer, board memory fit or hardware test.")
