"""Compile the Golden modules with the source-built XAP GCC.

This is independent of the full SDK test in check_firmware.py. The optional
reference check also links a disposable test program with SDK libraries.
Optional read-only PR03 comparison. No bootable image, installer or device access.
"""
import argparse
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile

from check_firmware import ROOT, SOURCES, XAP


def allocated(path, constants=None):
    """Count section sizes in ELF octets before linking or discarding anything."""
    data = path.read_bytes()
    if len(data) < 52 or data[:6] != b"\x7fELF\x01\x02":
        raise ValueError(f"{path.name} is not big-endian ELF32")
    endian = ">"
    kind, machine = struct.unpack_from(endian + "HH", data, 16)
    variant, = struct.unpack_from(endian + "I", data, 36)
    phnum, = struct.unpack_from(endian + "H", data, 44)
    if (kind, machine, variant, phnum) != (1, 0x9BA0, 2, 0):
        raise ValueError(f"{path.name} is not a relocatable XAP2+ object")
    start, = struct.unpack_from(endian + "I", data, 32)
    stride, count = struct.unpack_from(endian + "HH", data, 46)
    if stride != 40 or not count or start + count * stride > len(data):
        raise ValueError("invalid ELF section table")
    totals = [0] * 4
    for i in range(count):
        _, typ, flags, _, off, size = struct.unpack_from(endian + "6I", data, start + stride * i)
        if not flags & 2:  # SHF_ALLOC
            continue
        if typ != 8 and off + size > len(data):
            raise ValueError("truncated ELF section")
        index = 3 if typ == 8 else 0 if flags & 4 else 2 if flags & 1 else 1
        if index == 1 and constants is not None:
            constants.append(data[off:off+size])
        totals[index] += size
    if not sum(totals) or any(n % 2 for n in totals):
        raise ValueError("unexpected allocated section lengths")
    return tuple(n // 2 for n in totals)


def packed_catalog(path):
    table = path.read_text(encoding="ascii")
    items = re.sub(r"/\*.*?\*/", "", table, flags=re.S).strip().rstrip(",")
    ids = [int(n) for n in items.split(",")]
    if len(ids) != 440 or ids != sorted(set(ids)) or not 0 < ids[0] <= ids[-1] <= 65535:
        raise SystemExit("Expected 440 sorted nonzero printed IDs")
    encoded = bytearray()
    previous = 0
    for current in ids:
        carry, tail = divmod(current - previous - 1, 255)
        encoded.extend(bytes(carry))
        encoded.append(tail + 1)
        previous = current
    return bytes(encoded + bytes(len(encoded) % 2))


def format_catalog(data):
    words = [f"0x{word:04x}," for word, in struct.iter_unpack(">H", data)]
    rows = ["    " + " ".join(words[i:i+8]) for i in range(0, len(words), 8)]
    return "/* Generated from catalog.inc with tools/xap_objects.py. */\n" + "\n".join(rows) + "\n"


def check_catalog(out, constants):
    # Only allocated constant sections count. ELF strings and debug records
    # cannot satisfy this check. XAP stores one character per 16-bit word.
    encoded = packed_catalog(out / "firmware/catalog.inc")
    for data in (encoded, "DMXG".encode("utf-16-be"),
                 "application/vnd.dropmix.golden\0".encode("utf-16-be")):
        if sum(block.count(data) for block in constants) != 1:
            raise SystemExit("Missing or duplicate XAP catalog or sticker format constant")
    print("Verified 440 printed IDs and both sticker constants in read-only sections.")


def prepare(out, api):
    # Relative paths work with both POSIX and MSYS-hosted toolchains.
    src = out / "firmware"
    for f in [*SOURCES, *(ROOT / "firmware").rglob("*.h"), ROOT / "firmware/catalog.inc",
              ROOT / "firmware/catalog_packed.inc"]:
        target = src / f.relative_to(ROOT / "firmware")
        target.parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(f, target)
    if (src / "catalog_packed.inc").read_text(encoding="ascii") != format_catalog(packed_catalog(src / "catalog.inc")):
        raise SystemExit("Packed catalog differs from the printed ID list")
    inc = out / "test"
    if api:
        # Do not fill any missing CSR declarations from mocks in this mode.
        required = ("id.h", "types.h", "gatt.h", "bt_event_types.h", "panic.h",
                    "fault.h", "timer.h", "time.h", "pio.h", "sleep.h")
        for name in required:
            if not (api / name).is_file():
                raise SystemExit(f"Missing interface header {name}")
        if not re.search(r'^\s*#define\s+BUILD_IDENTIFIER_STRING\s+"bdkSDK2_6_1_275_16\.\.\."',
                         (api / "id.h").read_text(encoding="latin1"), re.M):
            raise SystemExit("Expected CSR101x A05 interface 2.6.1 build 275")
        inc.mkdir()
        for header in api.glob("*.h"):
            if header.name not in {"stdint.h", "stddef.h", "limits.h", "stdbool.h", "string.h"}:
                shutil.copyfile(header, inc / header.name)
    else:
        shutil.copytree(ROOT / "tools/csr_mock", inc)
    # The standalone port has no C library. Check the compiler's own types
    # and never let a host stdint.h or string.h enter the measurement.
    (inc / "limits.h").write_text("""\
#define CHAR_BIT __CHAR_BIT__
#define UCHAR_MAX 65535U
#define UINT_MAX 65535U
#define ULONG_MAX 4294967295UL
#if CHAR_BIT != 16 || __INT_MAX__ != 32767 || __LONG_MAX__ != 2147483647L
#error Expected the XAP 16-bit character and integer model
#endif
""", encoding="ascii")
    (inc / "stdint.h").write_text("""\
#ifndef GOLDEN_TEST_STDINT_H
#define GOLDEN_TEST_STDINT_H
typedef unsigned short uint16_t;
typedef unsigned long uint32_t;
#define UINT16_MAX 65535U
#define UINT32_MAX 4294967295UL
#define UINT32_C(x) x##UL
#endif
""", encoding="ascii")
    (inc / "string.h").write_text("""\
#include <stddef.h>
void *memcpy(void *, const void *, size_t);
void *memset(void *, int, size_t);
int memcmp(const void *, const void *, size_t);
""", encoding="ascii")
    (out / "width.c").write_text("""\
#include <limits.h>
#include <stdint.h>
#include <gatt.h>
#include <bt_event_types.h>
#include <sleep.h>
#include <stddef.h>
typedef char boot_reasons[(sleep_state_cold_powerup==0 && sleep_state_warm_powerup==1 &&
                           sleep_state_dormant==2 && sleep_state_hibernate==3 &&
                           sleep_state_warm_reset==4) ? 1 : -1];
typedef char att_layout[(offsetof(GATT_ACCESS_IND_T, cid)==1 &&
                         offsetof(GATT_ACCESS_IND_T, handle)==2 &&
                         offsetof(GATT_ACCESS_IND_T, flags)==3 &&
                         offsetof(GATT_ACCESS_IND_T, offset)==4 &&
                         offsetof(GATT_ACCESS_IND_T, size_value)==5 &&
                         offsetof(GATT_ACCESS_IND_T, value)==6 &&
                         sizeof(GATT_ACCESS_IND_T)==7) ? 1 : -1];
typedef char att_status[(sys_status_success==0 &&
                         gatt_status_read_not_permitted==0x0a02 &&
                         gatt_status_write_not_permitted==0x0a03) ? 1 : -1];
typedef char db_event[(GATT_ADD_DB_CFM==0xa80 &&
                       offsetof(GATT_ADD_DB_CFM_T, result)==1) ? 1 : -1];
typedef char game_link[(GATT_CONNECT_CFM==0xa82 && SM_SIMPLE_PAIRING_COMPLETE_IND==0xac0 &&
                        sizeof(TYPED_BD_ADDR_T)==5 && sizeof(BD_ADDR_T)==4 &&
                        offsetof(TYPED_BD_ADDR_T,addr)==1 &&
                        offsetof(GATT_CONNECT_CFM_T,bd_addr)==1 &&
                        offsetof(GATT_CONNECT_CFM_T,cid)==6 &&
                        offsetof(GATT_CONNECT_CFM_T,result)==7 &&
                        offsetof(LM_EVENT_T,connection_complete.data.status)==1 &&
                        offsetof(LM_EVENT_T,connection_complete.data.connection_handle)==2 &&
                        offsetof(LM_EVENT_T,connection_complete.data.peer_address_type)==4 &&
                        offsetof(LM_EVENT_T,connection_complete.data.peer_address)==5 &&
                        offsetof(LM_EVENT_T,disconnect_complete.data.handle)==2 &&
                        offsetof(SM_SIMPLE_PAIRING_COMPLETE_IND_T,bd_addr)==1 &&
                        offsetof(SM_SIMPLE_PAIRING_COMPLETE_IND_T,status)==6) ? 1 : -1];
typedef char lm_codes[(LM_EV_CONNECTION_COMPLETE==0x3e && LM_EV_DISCONNECT_COMPLETE==5 &&
                       offsetof(LM_EVENT_T, connection_complete.data.conn_interval)==9 &&
                       offsetof(LM_EVENT_T, connection_complete.data.conn_latency)==10 &&
                       offsetof(LM_EVENT_T, connection_complete.data.supervision_timeout)==11 &&
                       ATT_ACCESS_READ==1 && ATT_ACCESS_WRITE==2 &&
                       ATT_ACCESS_PERMISSION==0x8000u && ATT_ACCESS_WRITE_COMPLETE==0x4000u &&
                       GATT_ACCESS_IND==0x0a9c && GATT_DISCONNECT_IND==0x0a86 &&
                       GATT_DISCONNECT_CFM==0x0a85 &&
                       offsetof(LM_EVENT_T, disconnect_complete.data.status)==1 &&
                       offsetof(LM_EVENT_T, prim_access_ind)==0 &&
                       offsetof(LM_EVENT_T, prim_disconnect_cfm.cid)==1 &&
                       offsetof(LM_EVENT_T, prim_disconnect_ind.cid)==1) ? 1 : -1];
typedef char sizes[(sizeof(uint16_t)==1 && sizeof(uint32_t)==2 &&
                    sizeof(void *)==1 && sizeof(void (*)(void))==1 &&
                    (unsigned char)-1==UCHAR_MAX) ? 1 : -1];
const uint16_t reference[7] = {1,2,3,4,5,6,7};
""", encoding="ascii")


def partial_link(out, tools, totals):
    """Catch conflicts and unresolved internal symbols without binding addresses."""
    def tool(name, *args):
        exe = tools / ("xap2-" + name + (".exe" if os.name == "nt" else ""))
        return subprocess.check_output([exe, *args], cwd=out, text=True, timeout=90)

    # Default ld architecture is incompatible with XAP2+ relocations.
    (out / "arch.ld").write_text('OUTPUT_ARCH("xap2+")\nSECTIONS { }\n', encoding="ascii")
    obj = "modules.o"
    tool("ld", "-r", "-T", "arch.ld", "-o", obj, *(src.stem + ".o" for src in SOURCES))
    constants = []
    if allocated(out / obj, constants) != tuple(totals):
        raise SystemExit("Partial link changed allocated section totals")
    check_catalog(out, constants)
    required = {line.split()[-1] for line in tool("nm", "-u", obj).splitlines() if line.strip()}
    external = {
        "$XAP_AH", "$XAP_AL", "$XAP_UXL", "$XAP_UY", "__udivhi3", "__umodhi3",
        "memcpy", "memset", "GattAccessRsp", "PanicReadAppPanic",
        "PanicReadFwFault", "PioGetDirs", "PioGets", "PioSets", "TimeGet48",
        "TimerCreate", "TimerDelete",
    }
    if required - external:
        raise SystemExit(f"Review new unresolved references {sorted(required - external)}")
    print("Partial link left", len(required), "external symbols", *sorted(required))


def measure(out, cc, tools, api, reference=None, stock=None, record_object=None, replay_inputs=None,
            mapped_only=False, check_packing=False, check_survey=False):
    if replay_inputs and not stock:
        raise SystemExit("--replay-inputs requires --stock-apk and --reference")
    if record_object and (not reference or record_object.suffix != ".o" or record_object.exists()):
        raise SystemExit("--record-object requires --reference and a new .o path")
    layout = []
    if stock:
        if not reference:
            raise SystemExit("--stock-apk requires --reference")
        sys.path.insert(0, str(ROOT / "firmware/probe"))
        import check_pr03
        check_pr03.verify(stock, layout=layout)
        if len(layout) != 6:
            raise SystemExit("Incomplete PR03 layout")
        print("Settings PR03 verified", check_pr03.SHA256)

    def run(*args):
        proc = subprocess.run([cc, *args], cwd=out, text=True, timeout=90, stdout=subprocess.PIPE)
        if proc.returncode:
            raise SystemExit(f"XAP compiler returned {proc.returncode}")
        return proc.stdout.strip()

    machine, version = run("-dumpmachine"), run("-dumpversion")
    if (machine, version) != ("xap-local-xap", "4.3.4"):
        raise SystemExit(f"Unexpected compiler {machine} {version}")
    if reference:
        from xap_link import reference_headers, reference_link
        if not tools or api:
            raise SystemExit("--reference requires --binutils and replaces --api")
        api = reference / "include/CSR101x_A05"
    prepare(out, api)
    includes = ["-Itest"]
    if mapped_only:
        print("Mapped Type 5 only. Original game and updater supplied by native application.")
        includes.append("-DGOLDEN_MAPPED_ONLY=1")
    if reference:
        reference_headers(out, reference)
        includes.insert(0, "-nostdinc")
    print(machine, version, "with A05 and XAP C headers" if reference else
          "with A05 interface headers" if api else "with test declarations only")

    frames = {}

    def build(source):
        obj = source.stem + ".o"
        run(*XAP, *includes, "-save-temps", "-c", source.as_posix(), "-o", obj)
        asm = (out / (source.stem + ".s")).read_text(encoding="ascii")
        if not re.search(r"^\s*\.variant\s+xap2\+\s*$", asm, re.M):
            raise SystemExit("Unexpected assembly variant")
        for func, size in re.findall(r"^(\w+):\s*enterl?\s*#0x([\da-fA-F]+)", asm, re.M):
            frames[(source.name, func)] = int(size, 16)
        return allocated(out / obj)

    if build(Path("width.c")) != (0, 7, 0, 0):
        raise SystemExit("Failed XAP width calibration with a seven-word constant")
    print("16-bit words before linking        code   const    data     bss")
    totals = [0] * 4
    for f in SOURCES:
        values = build(f.relative_to(ROOT))
        print(f"{f.name:30}", *[f"{n:7}" for n in values])
        totals = [x + y for x, y in zip(totals, values)]
    print(f"{'all objects':30}", *[f"{n:7}" for n in totals])
    print("Largest individual ENTER operands in words")
    for (src, func), count in sorted(frames.items(), key=lambda pair: -pair[1])[:6]:
        print(f"  {src} {func} {count}")
    if tools:
        partial_link(out, tools.resolve(strict=True), totals)
    print("Object totals exclude native libraries, final link, stack, PR03 and service database.")
    if reference:
        reference_link(out, cc, tools.resolve(strict=True), reference, check_catalog, layout,
                       stock, record_object, replay_inputs, mapped_only, check_packing, check_survey)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler", type=Path, help="Trusted source-built xap-local-xap-gcc")
    parser.add_argument("--binutils", type=Path, help="Directory with corresponding xap2-ld and xap2-nm")
    parser.add_argument("--api", type=Path, help="Local CSR101x A05 application header directory")
    parser.add_argument("--reference", type=Path, help="Run the temporary A05 SDK link test with a trusted local tools tree")
    parser.add_argument("--stock-apk", type=Path, help="Compare deltas to the bundled PR03 ranges (read only)")
    parser.add_argument("--record-object", type=Path, help="Save only the standalone unbound playback object")
    parser.add_argument("--replay-inputs", type=Path, help="Directory of synthetic data from GOLDEN_REPLAY_OUT")
    parser.add_argument("--controller-object", type=Path, help="Save the relocatable controller for offline review")
    parser.add_argument("--startup-object", type=Path, help="Save the separate PR03 application adapter for review")
    parser.add_argument("--mapped-only", action="store_true", help="Limit custom media to mapped Type 5")
    parser.add_argument("--optimize-storage", action="store_true",
                        help="Compare a smaller mapped XAP build using GCC partial redundancy elimination")
    parser.add_argument("--check-packing", action="store_true",
                        help="Replay a packed controller and separate recovery selector offline")
    parser.add_argument("--check-survey", action="store_true",
                        help="Test the packed five-antenna NFC-V scanner instead of the supplied inventory profile")
    args = parser.parse_args()
    if args.check_survey and not args.check_packing:
        parser.error("--check-survey needs --check-packing")
    if args.check_packing and not args.optimize_storage:
        parser.error("--check-packing needs --optimize-storage")
    if args.optimize_storage:
        if not (args.reference and args.mapped_only and args.stock_apk):
            parser.error("--optimize-storage needs --mapped-only, --reference and --stock-apk")
        # Keep the controller flags consistent across links. The optional
        # resident reset and startup file has its own size constraint.
        XAP.extend(("-ftree-pre", "-fno-tree-sink"))
        print("Testing XAP storage optimizations", *XAP[-2:])
    controller = args.controller_object
    startup = args.startup_object
    if startup and (not (args.reference and args.mapped_only and args.stock_apk)
                    or startup.exists() or startup.suffix!=".o"
                    or any(p and p.resolve()==startup.resolve() for p in (controller,args.record_object))):
        raise SystemExit("--startup-object needs --reference --mapped-only --stock-apk and its own new .o path")
    if controller and (not args.reference or controller.suffix != ".o" or controller.exists()
                       or (args.record_object and controller.resolve() == args.record_object.resolve())):
        raise SystemExit("--controller-object requires --reference and a separate new .o path")
    with tempfile.TemporaryDirectory() as folder:
        measure(Path(folder), args.compiler.resolve(strict=True), args.binutils, args.api,
                args.reference, args.stock_apk, args.record_object, args.replay_inputs, args.mapped_only,
                args.check_packing, args.check_survey)
        if controller:
            with controller.open("xb") as dest:
                dest.write((Path(folder) / "modules.o").read_bytes())
            print("Saved unbound Golden controller for review only", controller.name)
        if startup:
            with startup.open("xb") as dest:
                dest.write((Path(folder) / "quiet.o").read_bytes())
            print("Saved separate application adapter for review only", startup.name)
