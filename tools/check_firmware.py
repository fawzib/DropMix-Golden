"""Compile Golden's C modules to temporary objects. No linking or board access."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCES = [ROOT / "firmware" / (name + ".c") for name in
           ("golden", "board", "slrc610", "csr_boot", "csr_writer", "csr_runtime", "csr_pio", "csr_reader",
            "probe/inventory", "probe/classic_probe")]
COMMON = """-Os -Wall -Wextra -Werror -Wshadow -Wpointer-arith -Wbad-function-cast
-Wcast-align -Wwrite-strings -Wstrict-prototypes -Wmissing-prototypes -Wmissing-declarations
-Wredundant-decls -Wcast-qual -Wundef -fno-inline-functions -fno-strict-aliasing
-ffunction-sections -fdata-sections -fno-builtin""".split()
XAP = [*COMMON, "-std=gnu99", "-msmall-mode", "-mconst-switch-tables", "-mas-mode",
       "-mno-initc", "-Wnested-externs", "-Wno-long-long", "-Wno-unused-parameter",
       "-fno-inline-small-functions", "-fno-delete-null-pointer-checks",
       "--param", "large-stack-frame=10", "--param", "large-stack-frame-growth=50",
       "-DCSR101x", "-DCSR101x_A05", "-DHAVE_ROM", "-DGOLDEN_SLRC610_ONLY"]


def compile_objects(out, compiler, flags, *, measure=False):
    frames = {}
    for src in SOURCES:
        obj = out / (src.stem + ".o")
        result = subprocess.run([*compiler, *flags, "-c", src, "-o", obj], cwd=out,
                                stderr=subprocess.PIPE, text=True, timeout=120)
        if result.returncode:
            raise SystemExit(f"{src.name} failed\n{result.stderr}")
        if not obj.is_file() or obj.stat().st_size == 0:
            raise SystemExit(f"Missing object for {src.name}")
        if measure:
            for size, name in re.findall(r"stack frame size \((\d+)\).*?in '([^']+)'", result.stderr):
                frames[name] = max(frames.get(name, 0), int(size))
    if measure:
        for name in ("golden_tick", "read_sticker", "golden_csr_start"):
            if name not in frames:
                raise SystemExit(f"Incomplete compiler frame diagnostics for {name}")
        largest = max(frames, key=frames.get)
        print("  Individual frames in bytes", {k: frames[k] for k in
              ("golden_tick", "read_sticker", "golden_csr_start", largest)})
        # A regression limit for these two fixed compiler configurations only.
        if frames[largest] > 160:
            raise SystemExit("Large local object or new frame growth. Review the call chain.")


def host(base):
    cc = ["uv", "run", "--no-project", "--with", "ziglang==0.13.0", "python", "-m", "ziglang", "cc"]
    flags = [*COMMON, "-std=c99", "-ffreestanding", "-Wpedantic", "-I", ROOT / "tools/csr_mock",
             "-Wframe-larger-than=0", "-Wno-error=frame-larger-than"]
    for name, extra in (("x86_64-linux-gnu", []), ("avr-freestanding-none",
                         ["-mcpu=atmega328p", "-mmcu=atmega328p", "-nostdlib"])):
        out = base / name
        out.mkdir()
        if extra:
            (out / "string.h").write_text(
                "#include <stddef.h>\nvoid *memcpy(void*,const void*,size_t);\n"
                "void *memset(void*,int,size_t);\nint memcmp(const void*,const void*,size_t);\n",
                encoding="ascii")
        print(name, "with test headers")
        # Zig can reuse a cached object without replaying Clang's diagnostics.
        # Give each measurement a unique preprocessor input.
        marker = out / "measurement.h"
        marker.write_text(f"/* {base.name} */\n", encoding="ascii")
        compile_objects(out, cc, [*flags, "-target", name, *extra, "-I", out, "-include", marker],
                        measure=True)
    print("Host checks only. Neither target has the XAP ABI.")


def xap(base, tools):
    tools = tools.resolve()
    include = tools / "include/CSR101x_A05"
    lib = tools / "lib/CSR101x_A05"
    cc = tools / "bin" / ("xap-local-xap-gcc.exe" if os.name == "nt" else "xap-local-xap-gcc")
    for f in [cc, lib / "memory.h", include / "id.h", include / "panic.h", include / "fault.h",
              include / "gatt.h", include / "bt_event_types.h", include / "timer.h", include / "time.h",
              include / "pio.h",
              tools / "lib/otau/v6/csr_ota.h"]:
        if not f.is_file():
            raise SystemExit(f"Missing local CSR101x dependency {f}")
    identifier = (include / "id.h").read_text(encoding="latin1")
    if not re.search(r'^\s*#define\s+BUILD_IDENTIFIER_STRING\s+"bdkSDK2_6_1_275_16\.\.\."', identifier, re.M):
        raise SystemExit("Expected CSR101x A05 SDK 2.6.1 build 275")
    version = subprocess.check_output([cc, "-dumpversion"], cwd=base, text=True, timeout=15).strip()
    machine = subprocess.check_output([cc, "-dumpmachine"], cwd=base, text=True, timeout=15).strip()
    if version != "4.3.4" or not machine.startswith("xap-"):
        raise SystemExit(f"Unexpected compiler {machine} {version}")
    print(machine, version)
    check = base / "word_size.h"
    check.write_text(
        "#include <limits.h>\n#include <stdint.h>\n"
        "#if CHAR_BIT != 16 || UINT_MAX != 65535U || ULONG_MAX != 4294967295UL\n"
        "#error Unexpected XAP word sizes\n#endif\n"
        "typedef char golden_word_sizes[(sizeof(uint16_t)==1 && sizeof(uint32_t)==2) ? 1 : -1];\n",
        encoding="ascii")
    flags = [*XAP, "-I", include, "-I", lib, "-I", tools / "lib/otau/v6",
             "-include", check]
    # Exercise both compile-time variants without deciding which chip is fitted.
    for storage in ("EEPROM", "FLASH"):
        out = base / storage
        out.mkdir()
        compile_objects(out, [cc], [*flags, "-DNVM_TYPE_" + storage])
        print(storage, "compiled", len(SOURCES), "temporary XAP objects")
    print("No C3410 project link, runtime stack measurement, image or recovery test.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--host", action="store_true", help="Use uv and pinned Zig for two stack regression checks")
    mode.add_argument("--xap-tools", type=Path, help="Trusted local CSR SDK tools directory containing bin, include and lib")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as temp:
        if args.host:
            host(Path(temp))
        else:
            xap(Path(temp), args.xap_tools)
