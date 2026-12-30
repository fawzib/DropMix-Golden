"""Compare the known PR03 application with an A05 application containing no reader.

This diagnostic prints only aggregate references to public SDK functions.
It checks selected instruction patterns in memory without executing or
altering the DropMix program. The GNU disassembler runs on our own temporary
calibration program only.
"""
from collections import Counter
import re
import struct


API = """GattAccessRsp GattAddDatabaseReq GattCharValueNotification GattDisconnectReq
GattConnectReq GattCancelConnectReq_A05 LsStartStopAdvertise_A05 GapSetMode GapSetAdvInterval
SleepModeChange WarmReset NvmWrite
TimerCreate TimerDelete TimerInit TimeGet32 TimeDelayUSec
PioGet PioSet PioSetDir PioSetEventMask PioSetPullModes PioSetMode_A05
I2cInit I2cEnable I2cConfigClock I2cEepromRead I2cEepromWrite NvmConfigureI2cEeprom_A05
I2cRawCommand I2cRawRead I2cRawWrite I2cRawReadByte I2cRawWriteByte""".split()


def calls(program, base, names):
    """Direct XAP2+ calls only. Embedded data can also match a call pattern."""
    words = list(struct.iter_unpack(">bB", program))
    counts = Counter()
    for index, (imm, op) in enumerate(words):
        if op != 0x9c:
            continue
        for back in (1, 2):
            if index < back or words[index-back][1]:
                break
            imm += words[index-back][0] << (8*back)
        name = names.get((base + index + imm) & 0xffffff)
        if name:
            counts[name] += 1
    return counts


def compare(archive, elf, linker_map, run):
    import check_pr03
    sdk = run("nm", "--defined-only", "rom_img.elf")
    from pr03_button import check_sdk
    check_sdk(run,sdk)
    names = {int(address, 16): name for address, name in
             re.findall(r"^([a-f0-9]+) T (\w+)$", sdk, re.M) if name in API}
    if set(names.values()) != set(API):
        raise ValueError("A05 public interface list changed")
    # Confirm the simulated call boundaries against the pinned reference
    # symbols. No device calls or hardware pin assignments are installed.
    from pr03_antenna import (PIN_SET, PIO_DIR, PIO_GET, PIO_PULL, TIMER_CREATE, TIMER_DELETE)
    boundary = {PIN_SET: "PioSet", PIO_DIR: "PioSetDir", PIO_GET: "PioGet",
                PIO_PULL: "PioSetPullModes", 0xf64d: "PioSetMode_A05",
                TIMER_CREATE: "TimerCreate", TIMER_DELETE: "TimerDelete",
                0xb0de: "GattAddDatabaseReq", 0xb35c: "TimeDelayUSec",
                0xf719: "PioSetEventMask", 0xdfaa: "TimerInit"}
    from pr03_update import UPDATE_API
    from pr03_button import CONNECT, ADVERTISE, CANCEL_CONNECT
    boundary.update({CANCEL_CONNECT:"GattCancelConnectReq_A05", CONNECT:"GattConnectReq", ADVERTISE:"LsStartStopAdvertise_A05",
                     0x8dfc:"GapSetMode", 0x8e6f:"GapSetAdvInterval"})
    boundary.update(UPDATE_API)
    from pr03_store import ROM
    boundary.update(ROM)
    boundary[0xefc4] = "NvmConfigureI2cEeprom_A05"
    if any(names.get(k)!=v for k,v in boundary.items()):
        raise ValueError("Unexpected antenna, scheduler or update interface")
    print("Checked", len(boundary), "PR03 call boundaries against the reference A05 ROM symbols.")
    if not all(re.search(r"^\s+" + symbol +
                         r"\s+0x[\da-f]+\s+0x[\da-f]+\s+[^\n]*libgatt_lib_ram\.a\(sw_patch_ram\.o\)",
                         linker_map, re.M) for symbol in ("FW_PATCH_BITMAP", "FW_PATCH_TABLE")):
        raise ValueError("Unexpected A05 library map")
    raw = elf.read_bytes()
    sections = {}
    for line in run("objdump", "-h", elf.name).splitlines():
        row = line.split()
        if len(row) >= 6 and row[1] in (".fw_patch_bitmap", ".fw_patch_table", ".text"):
            size, base, _, pos = (int(v, 16) for v in row[2:6])
            sections[row[1]] = base, raw[pos:pos+size*2]
    bits, bitmap = sections[".fw_patch_bitmap"]
    entry, table = sections[".fw_patch_table"]
    base, body = sections[".text"]
    if (bits, len(bitmap), entry, len(table), base) != (9, 12, 15, 2, 16):
        raise ValueError("Changed A05 section sizes")
    calibration = calls(body, base, names)
    listing = run("objdump", "-d", elf.name)
    matched = re.findall(r"\bbsr\s+[+-]0x\w+\s+<[^<>]+:0x([a-fA-F0-9]+)\[p\]>", listing)
    expected = Counter(names[int(v, 16)] for v in matched if int(v, 16) in names)
    if not expected or expected != calibration:
        raise ValueError("Public ROM call check disagrees with reference disassembler")

    counts = Counter()

    def observe(region, data):
        # The A05 linker maps code into data space with a 0x2000-word bias.
        first = region.start - 0x2000
        if first != 8 or data[2:14] != bitmap:
            raise ValueError("The six reference library bitmap words differ")
        print("Reference library bitmap matches PR03. Single table word matches", data[14:16] == table)
        counts.update(calls(data[2*(base-first):], base, names))

    check_pr03.verify(archive, observe=observe)
    print("Public API patterns in PR03 and in the no-reader control, respectively")
    for name in API:
        print(f"  {name:30} {counts[name]:3} {calibration[name]:3}")
    print("These are static matches. No interface binding, execution or hardware activity inferred.")
