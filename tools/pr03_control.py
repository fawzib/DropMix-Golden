"""Recompile a fixed subset of PR03 from C. Reject any non-identical result.

All other words are retained from verified stock. No output images, installation
or live BLE. The optional SDK hook is used by the local converter emulator.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_firmware import XAP, ROOT
from pr03_play import check_pr03, require
from pr03_xuv import compare_update, convert, delivered_regions, original

# Program word addresses, end exclusive. XAP maps code to data at +0x2000.
FUNCTIONS = {
    "AppPowerOnReset": (0x0576, 0x0580),
    "scan_timer": (0x0cf8, 0x0cff),
    "reader_init": (0x19f2, 0x1a0a),
    "prepare_scan": (0x1a0a, 0x1a36),
    "clear_irq": (0x1a36, 0x1a48),
    "enable_irq": (0x1a48, 0x1a5b),
    "reader_present": (0x1a5b, 0x1a71),
    "field": (0x1a71, 0x1a8c),
    "enable_bit": (0x1a8c, 0x1a9d),
    "configure": (0x1a9d, 0x1b40),
    "io_setup": (0x1ba2, 0x1bc1),
    "wait_pin": (0x1bc1, 0x1bdc),
    "delay_ticks": (0x1bdc, 0x1bee),
    "write_reg": (0x1bee, 0x1c03),
    "read_reg": (0x1c03, 0x1c21),
    "antenna_setup": (0x1c46, 0x1c8e),
    "select_antenna": (0x1c8e, 0x1cb4),
    "reader_start": (0x1cb4, 0x1cd5),
    "button_down": (0x27ec, 0x27f9),
}
EXTERNAL = {
    "$XAP_AL": 0xffe1, "$XAP_UY": 0xffe4,
    "early_start": 0x2cf5, "scan": 0x1e08, "send": 0x13f2, "receive": 0x143b,
    "set_pin": 0xf5ac, "get_pin": 0xf5ee, "scan_context": 0x65d4,
    "scan_buffer": 0x65e1, "boot_state": 0x6d87, "active_buffer": 0x6d91,
    "irq": 0x6cf1, "pin_mode": 0x3dae, "pin_direction": 0xf774,
    "pin_pull": 0xf60c, "descriptor": 0x2a0d, "clear_counts": 0x1cd5,
    "pins": 0x6f7d, "scratch": 0x6d11, "reg": 0x6d0f,
}


def build(out, compiler, run, *, negative=False):
    # The compiler and linker have no original executable or object as input.
    src = ROOT / "firmware/probe/pr03_control.c"
    source = src.read_text(encoding="ascii")
    if negative:
        # Same-size, one-tick difference. Never use this build for conversion.
        require(source.count("delay_ticks(2000)") == 1, "missing delay control")
        source = source.replace("delay_ticks(2000)", "delay_ticks(2001)")
    (out/"control.c").write_text(source, encoding="ascii")
    subprocess.run([compiler, *XAP, "-O0", "-c", "control.c", "-o", "control.o"],
                   cwd=out, timeout=60, check=True)
    script = ['OUTPUT_ARCH("xap2+")', 'SECTIONS {']
    for name, (pc, _) in FUNCTIONS.items():
        section = ".text." + name
        script.append(f"{section} {pc:#x} : AT(ADDR({section})+0x80000000) {{ *({section}) }}")
    script.append("/DISCARD/ : { *(.comment) }\n}")
    script.extend(f"{key} = {value:#x};" for key, value in EXTERNAL.items())
    (out/"control.ld").write_text("\n".join(script)+"\n", encoding="ascii")
    run("ld", "-T", "control.ld", "-o", "control.elf", "control.o")
    require(not run("nm", "-u", "control.elf").strip(), "unresolved imports")
    blob = (out/"control.elf").read_bytes()
    result = {}
    for line in run("objdump", "-h", "control.elf").splitlines():
        fields = line.split()
        if len(fields) < 6 or not fields[0].isdigit():
            continue
        size, pc, address, offset = (int(v, 16) for v in fields[2:6])
        name = fields[1].removeprefix(".text.")
        require(fields[1].startswith(".text.") and name in FUNCTIONS and name not in result
                and (pc, pc+size) == FUNCTIONS[name] and address == 0x80000000+pc,
                "unexpected section or range: " + line)
        result[name] = struct.unpack_from(f">{size}H", blob, offset)
    require(result.keys() == FUNCTIONS.keys(), "missing compiled routines")
    return result


def substitute(stock, program, result):
    base = program - 0x2000
    trial = []
    for name, (pc, end) in FUNCTIONS.items():
        require(base+len(trial) <= pc < end <= base+len(stock), "bad function boundaries")
        trial.extend(stock[len(trial):pc-base])
        trial.extend(result[name])
        require(len(trial) == end-base and trial[pc-base:] == stock[pc-base:end-base],
                "different instructions: "+name)
    trial.extend(stock[len(trial):])
    require(trial == stock, "program changed")
    return trial


def check(apk, compiler, bins, *, sdk=None, android=False):
    with TemporaryDirectory() as tmp:
        out = Path(tmp)

        def run(tool, *args):
            exe = bins/("xap2-"+tool+(".exe" if os.name=="nt" else ""))
            return subprocess.run([exe, *args], cwd=out, timeout=90, check=True,
                                  capture_output=True, text=True).stdout

        result = build(out, compiler, run)
        text, layout = [], []
        check_pr03.verify(apk, stock_text=text, layout=layout)
        stock = original(apk, layout)
        program = layout[1].start
        trial = substitute(stock[program], program, result)
        print(apk.name, len(result), "routines,", sum(map(len, result.values())),
              "of", len(trial), "program words recompiled exactly")
        negative = build(out, compiler, run, negative=True)
        diffs = [(name, i) for name, words in negative.items()
                 for i, value in enumerate(words) if value != result[name][i]]
        require(len(diffs) == 1 and diffs[0][0] == "configure", "unexpected negative control")
        try:
            substitute(stock[program], program, negative)
        except ValueError as error:
            require(str(error) == "different instructions: configure", "wrong rejection")
        else:
            raise ValueError("one-tick source change accepted")
        print("One changed word from a one-tick source edit rejected before conversion.")

        compare_pack(apk, out, run, text[0], layout, stock, {**stock, program: trial}, sdk, android)


def compare_pack(apk, out, run, text, layout, stock, linked, sdk, android):
    """Compare either reconstruction with independent verified Settings records."""
    reference = [int(row.split()[1], 16) for row in text.splitlines()[1:]]
    require(len(reference) == 19088, "wrong reference length")
    expected = struct.pack("<19088H", *reference)
    require(delivered_regions(reference, linked) == stock, "wrong reference regions")
    checked = []

    def compare(directory):
        image = sdk(directory)
        compare_update(image, reference)
        words = [int(line.split()[1], 16) for line in image.splitlines() if line.startswith(b"@")]
        require(delivered_regions(words, linked) == stock, "changed SDK regions")
        require(struct.pack("<19088H", *words) == expected, "SDK changed transfer bytes")
        canonical = "// Control Header\r\n" + "".join(
            f"@{2*i:06X}   {word:04X}\r\n" for i, word in enumerate(words))
        require(canonical == text and sha256(canonical.encode("ascii")).hexdigest() == check_pr03.SHA256,
                "canonical Settings text differs from stock")
        print("All", len(canonical), "Settings text bytes match after removing SDK section comments.")
        print("SDK matched all 19,088 addresses and values. Transfer SHA-256", sha256(expected).hexdigest())
        if android:
            from test_update_transfer import replay_application
            received = replay_application(apk, sdk_text=canonical, linked_words=words)
            require(received == expected, "Android changed the rebuilt control")
            print("Stock-profile simulated return matched all 38,176 bytes.")
        checked.append(canonical.encode('ascii'))

    require(not android or sdk is not None, "Android check requires converter output")
    parsed = convert(out, run, layout, linked, stock_probe=compare if sdk else None)
    require(parsed == stock and len(checked) == int(sdk is not None), "incomplete comparison")
    print("Six XUV regions identical. No board access.")
    if not sdk:
        print("SDK converter and Android simulation not requested.")
    return checked[0] if checked else None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", type=Path)
    parser.add_argument("--compiler", type=Path, required=True)
    parser.add_argument("--binutils", type=Path, required=True)
    args = parser.parse_args()
    check(args.apk.resolve(strict=True), args.compiler.resolve(strict=True),
          args.binutils.resolve(strict=True))
