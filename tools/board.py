"""Generate the version-21 board edits. Requires keystone-engine 0.9.2.

The app publishes a private shared file (two swap banks and the local collection).
Map it once while loading the catalog. Translate CTIs on the way into the
card ID lookup and on the way back out of the reverse lookup. The Bluetooth
stack must keep original CTIs and GUIDs for comparisons and removal.
"""
import struct
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile

from keystone import Ks, KS_ARCH_ARM, KS_ARCH_ARM64, KS_MODE_ARM

import collection
import firmware_menu
from make_patch import APK, BUILD, patch_native
from tempfile import TemporaryDirectory


def assemble(is64, address, source):
    ks = Ks(KS_ARCH_ARM64 if is64 else KS_ARCH_ARM, 0 if is64 else KS_MODE_ARM)
    return bytes(ks.asm(source, address)[0])


# Keep the parser's original result and initialize the mapping before scans.
# The private pointer is in an extension of the library's zero-filled BSS.
INIT64 = """
    stp x19, x30, [sp, #-32]!
    str x20, [sp, #16]
    bl #0xb8782c
    mov w19, w0
    adrp x9, #0x2d92000
    ldr x9, [x9, #0x460]
    cbnz x9, done
    adr x0, key
    bl #0x73d1b0
    cbnz x0, open_file
    adr x0, key
    add x0, x0, #16
open_file:
    mov w1, #2
    bl #0x73c890
    cmp w0, #0
    b.lt done
    mov w20, w0
    mov w4, w0
    mov x0, #0
    mov x1, #0xb0000
    mov w2, #3
    mov w3, #1
    mov x5, #0
    bl #0x73c830
    cmn x0, #1
    b.eq close_file
    adrp x9, #0x2d92000
    str x0, [x9, #0x460]
    mov w8, #0x47
    strh w8, [x0]
close_file:
    mov w0, w20
    bl #0x73d290
done:
    mov w0, w19
    ldr x20, [sp, #16]
    ldp x19, x30, [sp], #32
    ret
key:
"""

def lookup64(dst, finish):
    return f"""
    lsr w9, w{dst}, #16
    cbnz w9, done
    adrp x9, #0x2d92000
    ldr x9, [x9, #0x460]
    cbz x9, done
    add x10, x9, #2
    ldarh w10, [x10]
    and w10, w10, #1
    add x9, x9, x10, lsl #17
    add x9, x9, #4
    ldrh w10, [x9, x{dst}, lsl #1]
    cmp w10, #0
    csel w{dst}, w{dst}, w10, eq
done:
    {finish}
"""


def arm32(address, source):
    # ARMv7 PLT calls exceed branch range. Resolve each target relative to
    # the ARM PC at the ADD instruction, so no runtime relocation is needed.
    result = []
    for line in source.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith("relative "):
            _, reg, target = line.split()
            pc = address + 4 * sum(not x.endswith(":") for x in result) + 16
            delta = (int(target, 16) - pc) & 0xffffffff
            result += [f"movw {reg}, #{delta & 65535}", f"movt {reg}, #{delta >> 16}",
                       f"add {reg}, pc, {reg}"]
        else:
            result.append(line)
    return assemble(False, address, "\n".join(result))


INIT32 = """
    push {r4, r5, r6, lr}
    bl #0x784c84
    mov r4, r0
    relative r5 2824d08
    ldr r0, [r5]
    cmp r0, #0
    bne done
    adr r0, key
    relative ip 270254
    blx ip
    cmp r0, #0
    bne open_file
    adr r0, key
    add r0, r0, #16
open_file:
    mov r1, #2
    relative ip 26fa98
    blx ip
    cmp r0, #0
    blt done
    mov r6, r0
    mov r1, #0
    push {r0, r1}
    mov r0, #0
    mov r1, #0xb0000
    mov r2, #3
    mov r3, #1
    relative ip 26fa2c
    blx ip
    add sp, sp, #8
    cmn r0, #1
    beq close_file
    str r0, [r5]
    mov r1, #0x47
    strh r1, [r0]
close_file:
    mov r0, r6
    relative ip 270344
    blx ip
done:
    mov r0, r4
    pop {r4, r5, r6, pc}
key:
"""

def lookup32(dst, finish):
    return f"""
    lsrs r2, r{dst}, #16
    bne done
    relative r1 2824d08
    ldr r1, [r1]
    cmp r1, #0
    beq done
    ldrh r2, [r1, #2]
    dmb ish
    and r2, r2, #1
    add r1, r1, r2, lsl #17
    add r1, r1, r{dst}, lsl #1
    ldrh r2, [r1, #4]
    cmp r2, #0
    movne r{dst}, r2
done:
    {finish}
"""


# CardInfoPanel sets its resolved CID before requesting the bundle. If
# Unity returns a null/destroyed texture, do what CardEnterMix already does:
# resolve that same CID and ask CardThumbnails for its built-in texture.
# Enter directly after Object.op_Equality. Resume in the original setter,
# marking borrowed textures so the panel never releases a shared thumbnail.
PANEL64 = """
    strb w21, [x19, #0xd0]
    tbnz w8, #0, missing
    b #0x12942b4
missing:
    cbnz w21, unknown
    ldr x1, [x19, #0xe0]
    cbz x1, unknown
    adrp x8, #0x2c3e000
    ldr x8, [x8, #0x670]
    ldr x8, [x8]
    ldr x8, [x8, #0xa0]
    ldr x0, [x8]
    cbz x0, unknown
    mov w2, #1
    mov x3, xzr
    bl #0x169904c
    cbz x0, unknown
    mov x1, x0
    adrp x8, #0x2bc5000
    ldr x8, [x8, #0x88]
    ldr x8, [x8]
    cbz x8, unknown
    ldr x8, [x8, #0xa0]
    cbz x8, unknown
    ldr x0, [x8]
    cbz x0, unknown
    mov x2, xzr
    bl #0x1c90ce4
    cbz x0, unknown
    mov w21, #1
    strb w21, [x19, #0xd0]
    str x0, [x19, #0xc8]
    b #0x12942b4
unknown:
    b #0x1294274
"""

PANEL32 = """
    strb r6, [r4, #0x68]
    beq #0xf96ec0
    cmp r6, #0
    bne unknown
    ldr r1, [r4, #0x74]
    cmp r1, #0
    beq unknown
    relative r0 2786b6c
    ldr r0, [r0]
    ldr r0, [r0]
    ldr r0, [r0, #0x50]
    ldr r0, [r0]
    cmp r0, #0
    beq unknown
    mov r2, #1
    mov r3, #0
    bl #0x146acec
    cmp r0, #0
    beq unknown
    mov r1, r0
    relative r0 274a044
    ldr r0, [r0]
    ldr r0, [r0]
    cmp r0, #0
    ldrne r0, [r0, #0x50]
    cmp r0, #0
    ldrne r0, [r0]
    cmp r0, #0
    beq unknown
    mov r2, #0
    bl #0x1b83a34
    cmp r0, #0
    beq unknown
    mov r6, #1
    strb r6, [r4, #0x68]
    str r0, [r4, #0x64]
    b #0xf96ec0
unknown:
    b #0xf96e6c
"""


# MenuController.Update keeps "this" in x19/r4 until its common epilogue.
# MenuController.GetState == kMainMenu and PopupPanel.GetState == kNone
# are both zero. BoardConnectPanel and FirmwareUpdateDisplay are separate
# from PopupPanel. Check the actual board and TopMenuBar canvases with
# Behaviour.get_isActiveAndEnabled. Missing references leave the bar hidden.
# The home flag follows the 4-byte header and both 0x20000-byte scan banks.
HOME64 = """
    adrp x20, #0x2d92000
    ldr x20, [x20, #0x460]
    cbz x20, done
    mov w21, wzr
    ldrb w8, [x20, #1]
    cbz w8, publish
    ldr w8, [x19, #0xf0]
    cbnz w8, publish
    ldr x8, [x19, #0xc8]
    cbz x8, publish
    ldr w8, [x8, #0x98]
    cbnz w8, publish
    ldr x8, [x19, #0xd8]
    cbz x8, publish
    ldr w8, [x8, #0x30]
    cbnz w8, publish
    ldr x8, [x19, #0xd0]
    cbz x8, publish
    ldr x0, [x8, #0x30]
    cbz x0, publish
    mov x1, xzr
    bl #0xb991b0
    tbnz w0, #0, publish
    ldr x8, [x19, #0xc0]
    cbz x8, publish
    ldr x0, [x8, #0x40]
    cbz x0, publish
    mov x1, xzr
    bl #0xb991b0
    and w21, w0, #1
publish:
    add x20, x20, #0x40000
    strb w21, [x20, #4]
done:
"""

HOME32 = """
    relative r5 2824d08
    ldr r5, [r5]
    cmp r5, #0
    beq done
    mov r6, #0
    ldrb r0, [r5, #1]
    cmp r0, #0
    beq publish
    ldr r0, [r4, #0x7c]
    cmp r0, #0
    bne publish
    ldr r0, [r4, #0x68]
    cmp r0, #0
    beq publish
    ldr r0, [r0, #0x4c]
    cmp r0, #0
    bne publish
    ldr r0, [r4, #0x70]
    cmp r0, #0
    beq publish
    ldr r0, [r0, #0x18]
    cmp r0, #0
    bne publish
    ldr r0, [r4, #0x6c]
    cmp r0, #0
    ldrne r0, [r0, #0x18]
    cmp r0, #0
    beq publish
    mov r1, #0
    bl #0x798694
    cmp r0, #0
    bne publish
    ldr r0, [r4, #0x64]
    cmp r0, #0
    ldrne r0, [r0, #0x20]
    cmp r0, #0
    beq publish
    mov r1, #0
    bl #0x798694
    and r6, r0, #1
publish:
    add r5, r5, #0x40000
    strb r6, [r5, #4]
done:
"""


class Edits:
    def __init__(self, data):
        self.data = bytearray(data)
        self.rows = []

    def replace(self, pos, count, new):
        old = self.data[pos:pos + count]
        self.data[pos:pos + count] = new
        self.rows.append(f"{pos:x}\t{old.hex() or '-'}\t{new.hex()}")

    def add(self, pos, amount, size=4):
        value = int.from_bytes(self.data[pos:pos + size], "little")
        self.replace(pos, size, (value + amount).to_bytes(size, "little"))

    def native(self, is64):
        # Keep all virtual addresses fixed. On ARM64, move the RW file data
        # by its 64 KiB alignment to expose the existing gap after RX.
        if is64:
            start, call, lookup = 0x29e2070, 0x16b6024, 0x16b1d38
            extra = 0x10000
            shoff = struct.unpack_from("<Q", self.data, 40)[0]
            self.data[start:start] = bytes(extra)
            self.rows.append(f"{start:x}\t-\t+{extra}")
            self.add(40, extra, 8)
            for i in (1, 2):  # RW and PT_DYNAMIC
                self.add(64 + 56 * i + 8, extra, 8)
            for i in range(26):
                off = shoff + extra + i * 64 + 24
                if struct.unpack_from("<Q", self.data, off)[0] >= start:
                    self.add(off, extra, 8)
            routine = assemble(True, start, INIT64)
            # CTIToCardId saves its raw 32-bit argument before any table lookup.
            # Only the local copy changes. Never truncate a generated MixLink CTI.
            assert self.data[lookup:lookup+4] == assemble(True, lookup, "mov w21, w1")
            get = assemble(True, start + 320, collection.PRINT64 + lookup64(21, "b #0x16b1d3c"))
            reverse = (0x16b73d0, 0x16b781c)
            item = 0xcbbf44
            self.add(64 + 56 + 40, 8 + 256, 8)  # map pointer and firmware session
        else:
            start, call, lookup = 0x2651c28, 0x149010c, 0x148a36c
            routine = arm32(start, INIT32)
            assert self.data[lookup:lookup+4] == arm32(lookup, "mov r9, r1")
            get = arm32(start + 320, collection.PRINT32 + lookup32(9, "b #0x148a370"))
            reverse = (0x1491934, 0x1491e70)
            item = 0x8dcb88
            self.add(52 + 2 * 32 + 20, 4 + 256)
        # Native translation on x86 Android can have a separate environment.
        routine += b"GOLDEN_SCAN_MAP\0/data/data/com.hasbro.dropmix/no_backup/scan.map\0"
        assert len(routine) <= 320
        code = routine.ljust(320, b"\0") + get
        # The two CardIDToCTI implementations tail-call the dictionary getter
        # for existing cards. Each swap is its own inverse, so the same live
        # table preserves ID -> CTI -> ID for virtual cards and deck lookups.
        stub = start + len(code)
        for site in reverse:
            assert self.data[site:site+4] == assemble(is64, site, f"b #{item}")
            self.replace(site, 4, assemble(is64, site, f"b #{stub}"))
        if is64:
            get_item = f"stp x29, x30, [sp, #-16]!\nbl #{item}\nldp x29, x30, [sp], #16\n"
            code += assemble(True, stub, get_item + lookup64(0, "ret"))
        else:
            get_item = f"push {{r4, lr}}\nbl #{item}\npop {{r4, lr}}\n"
            code += arm32(stub, get_item + lookup32(0, "bx lr"))
        # AddRef may finish synchronously if the board already owns the
        # texture. Set ownership inside the setter for both completion paths,
        # instead of resetting it after the callback has already returned.
        panel = start + len(code)
        if is64:
            check, reset = 0x1294270, 0x12934dc
            branch, clear = "tbz w8, #0, #0x12942b4", "strb wzr, [x20, #0xd0]"
            material = (0x12942dc, "ldr x21, [x19, #0xb0]", "mov x21, xzr")
            code += assemble(True, panel, PANEL64)
        else:
            check, reset = 0xf96e68, 0xf95ee4
            branch, clear = "beq #0xf96ec0", "strb r6, [r8, #0x68]"
            material = (0xf96ef0, "ldr r6, [r4, #0x58]", "mov r6, #0")
            code += arm32(panel, PANEL32)
        # The thumbnail path normally applies a blur material while waiting
        # for a download. Use the plain UI material for the offline preview.
        for site, before, after in ((check, branch, f"b #{panel}"), (reset, clear, "nop"), material):
            assert self.data[site:site+4] == assemble(is64, site, before)
            self.replace(site, 4, assemble(is64, site, after))

        # SplashScreen.SplashScreenComplete (method index 69376) deactivates
        # the splash object after loading. Preserve GameObject.SetActive(false)
        # and publish byte 1 only after it returns. Byte 0 is catalog readiness,
        # bytes 2-3 select the live swap bank. Both callers already saved LR.
        ready = start + len(code)
        if is64:
            site, hide = 0x190D66C, 0xBA2D5C
            code += assemble(True, ready, f"""
                bl #{hide}
                adrp x9, #0x2d92000
                ldr x9, [x9, #0x460]
                cbz x9, resume
                mov w10, #1
                strb w10, [x9, #1]
            resume:
                b #{site+4}
            """)
        else:
            site, hide = 0x175AB54, 0x7A3B84
            code += arm32(ready, f"""
                bl #{hide}
                relative r1 2824d08
                ldr r1, [r1]
                cmp r1, #0
                movne r2, #1
                strbne r2, [r1, #1]
                b #{site+4}
            """)
        assert self.data[site:site+4] == assemble(is64, site, f"bl #{hide}")
        self.replace(site, 4, assemble(is64, site, f"b #{ready}"))

        # Run just before the saved registers are restored on every normal
        # return. Replay the original stack adjustment before rejoining Unity.
        home = start + len(code)
        if is64:
            site, restore = 0x121CEE4, "sub sp, x29, #0x80"
            code += assemble(True, home, HOME64 + f"{restore}\nb #{site+4}")
        else:
            site, restore = 0xF0F3DC, "sub sp, fp, #0x30"
            code += arm32(home, HOME32 + f"{restore}\nb #{site+4}")
        assert self.data[site:site+4] == assemble(is64, site, restore)
        self.replace(site, 4, assemble(is64, site, f"b #{home}"))
        def patch(site, before, after):
            assert self.data[site:site+4] == assemble(is64, site, before), hex(site)
            self.replace(site, 4, assemble(is64, site, after))

        def hook(site, before, source, branch="b"):
            nonlocal code
            address = start + len(code)
            patch(site, before, f"{branch} #{address}")
            code += assemble(True, address, source) if is64 else arm32(address, source)

        collection.install(is64, hook, patch)

        # Swaps is a dialog over the live home screen. In the validated
        # 18-byte A3 handler, present an empty board to both passes (lifts
        # and placements). Keep the 2/3-byte header, BLE polling and the
        # independent Clone Card replies intact. Firmware.OVERLAY = 0x50088.
        # Only Clone Card owns the lights. Skip the normal color frame at
        # SendBytes, still letting BoardLightController finish its update.
        if is64:
            hook(0x16e6d6c, "ldrb w8, [x19, #0x18]", """
                adrp x8, #0x2d92000
                ldr x8, [x8, #0x460]
                cbz x8, resume
                add x8, x8, #0x50000
                ldrb w8, [x8, #0x88]
                cbz w8, resume
                ldr w8, [sp, #0x10]
                add x8, x21, x8
                stur xzr, [x8, #0x22]
                stur xzr, [x8, #0x29]
            resume:
                ldrb w8, [x19, #0x18]
                b #0x16e6d70
            """)
            hook(0x143f3f4, "bl #0x16e0634", """
                adrp x8, #0x2d92000
                ldr x8, [x8, #0x460]
                cbz x8, send
                add x8, x8, #0x50000
                ldrb w8, [x8, #0x88]
                cmp w8, #2
                b.ne send
                ret
            send:
                b #0x16e0634
            """, "bl")
        else:
            hook(0x14cbdf0, "ldrb r0, [r4, #0xc]", """
                relative r0 2824d08
                ldr r0, [r0]
                cmp r0, #0
                beq resume
                add r0, r0, #0x50000
                ldrb r0, [r0, #0x88]
                cmp r0, #0
                beq resume
                ldr r0, [fp, #-0x3c]
                ldr r0, [r0]
                ldr r1, [fp, #-0x4c]
                add r0, r0, r1
                add r0, r0, #0x12
                mov r1, #15
                mov ip, #0
            clear:
                strb ip, [r0], #1
                subs r1, r1, #1
                bne clear
            resume:
                ldrb r0, [r4, #0xc]
                b #0x14cbdf4
            """)
            hook(0x11a5b18, "bl #0x14c3ae8", """
                relative ip 2824d08
                ldr ip, [ip]
                cmp ip, #0
                beq send
                add ip, ip, #0x50000
                ldrb ip, [ip, #0x88]
                cmp ip, #2
                bxeq lr
            send:
                b #0x14c3ae8
            """, "bl")
        # Menu_CardCacheSettings.ToggleUseSDCard (method index 54133).
        # Hand off the tap before the legacy recursive mover can delete
        # individual files. Java confirms and stages a verified switch.
        # Byte 7 is the last unused byte before the collection table.
        if is64:
            hook(0x10ea694, "stp x24, x23, [sp, #-0x40]!", """
                adrp x8, #0x2d92000
                ldr x8, [x8, #0x460]
                cbz x8, done
                add x8, x8, #0x40000
                mov w9, #1
                strb w9, [x8, #7]
            done:
                ret
            """)
        else:
            hook(0xd926cc, "push {r4-r9,fp,lr}", """
                relative r1 2824d08
                ldr r1, [r1]
                cmp r1, #0
                addne r1, r1, #0x40000
                movne r2, #1
                strbne r2, [r1, #7]
                bx lr
            """)
        poll = start + len(code)
        code += firmware_menu.compile_method(is64, "firmware_menu.c", "poll_menu")
        state = start + len(code)
        code += firmware_menu.compile_method(is64, "firmware_menu.c", "menu_state")
        scan = start + len(code)
        code += firmware_menu.compile_method(is64, "firmware_menu.c", "menu_scan")
        firmware_menu.install(is64, hook, poll, state, scan)

        # FirmwareImage.IsLatestFirmwareVersionNewer delegates the two strings
        # here after checking the asset. Keep the original manual prompts.
        site, before = ((0x1a55f64, "stp x20,x19,[sp,#-0x20]!") if is64 else
                        (0x18dbe24, "push {r4,r5,r6,sl,fp,lr}"))
        patch(site, before, f"b #{start + len(code)}")
        code += firmware_menu.compile_method(is64, "firmware_versions.c", "firmware_newer")
        assert start + len(code) <= (0x29f2070 if is64 else 0x2660000)
        assert not any(self.data[start:start + len(code)])
        for offset in ((96, 104) if is64 else (100, 104)):  # RX filesz, memsz
            self.add(offset, len(code) + (4 if is64 else 0), 8 if is64 else 4)
        self.replace(start, len(code), code)
        self.replace(call, 4, assemble(is64, call, f"bl #{start}"))
        self.replace(lookup, 4, assemble(is64, lookup, f"b #{start + 320}"))

        # Golden installs a fixed catalog before Unity starts. Use DropMix's
        # own offline branches just for the automatic card metadata refresh
        # and the status-2 (local but update available) playback decision.
        # A missing entry is still rejected. Keep caching enabled so music
        # paths continue to resolve in CardAssets, including expansion cards.
        calls = ((0x17a1300, 0xb97960), (0x1e53ca8, 0x17a2754)) if is64 else (
                 (0x15ab25c, 0x796a84), (0x1da43fc, 0x15aca68))
        for site, target in calls:
            assert self.data[site:site+4] == assemble(is64, site, f"bl #{target}")
            self.replace(site, 4, assemble(is64, site, "mov w0, #0" if is64 else "mov r0, #0"))

    def application(self):
        # Append strings so existing binary XML references remain stable.
        pool, count, styles, flags, base = struct.unpack_from("<5I", self.data, 12)
        assert (pool, count, styles, flags, base) == (7096, 134, 0, 0, 564)
        names = ("com.hasbro.dropmix.preservation.Golden",
                 "android.permission.REQUEST_INSTALL_PACKAGES",
                 "com.hasbro.dropmix.preservation.Updater$InstallStatus",
                 "com.hasbro.dropmix.preservation.Backups")
        strings, offsets = bytearray(), bytearray()
        for name in names:
            offsets += struct.pack("<I", pool - base + len(strings))
            strings += struct.pack("<H", len(name)) + name.encode("utf-16le") + b"\0\0"
        strings += bytes(-len(strings) % 4)
        app = 8488
        assert struct.unpack_from("<HHI", self.data, app) == (258, 16, 216)
        ns = struct.unpack_from("<I", self.data, app + 36)[0]

        # Copy the INTERNET declaration and a receiver start/end pair. The
        # install callback has no intent filters and is explicitly private.
        permission = self.data[8248:8328]
        receiver = self.data[10944:11020] + self.data[12380:12404]
        for node, tag, index in ((permission, 132, count+1), (receiver, 119, count+2)):
            assert struct.unpack_from("<I", node, 20)[0] == tag
            assert struct.unpack_from("<I", node, len(node)-4)[0] == tag
            struct.pack_into("<IIIHBBI", node, 36, ns, 3, index, 8, 0, 3, index)
        assert struct.unpack_from("<I", receiver, 60)[0] == 6  # android:exported
        struct.pack_into("<I", receiver, 72, 0)
        # Copy Prepare's landscape and config flags without its launcher
        # intent filter. Only the running game can open the backup screen.
        activity = self.data[8704:8840] + self.data[9140:9164]
        assert struct.unpack_from("<I", activity, 20)[0] == 57
        assert struct.unpack_from("<I", activity, len(activity)-4)[0] == 57
        struct.pack_into("<IIIHBBI", activity, 36, ns, 3, count+3, 8, 0, 3, count+3)
        assert struct.unpack_from("<I", activity, 60)[0] == 6
        struct.pack_into("<IIIHBBI", activity, 56, ns, 6, 0xffffffff, 8, 0, 18, 0)
        self.replace(app + 216, 0, receiver + activity)
        self.add(app + 4, 20)
        self.add(app + 28, 1, 2)
        self.replace(app + 36 + 3 * 20, 0, struct.pack("<IIIHBBI", ns, 3, count, 8, 0, 3, count))
        self.replace(app, 0, permission)
        self.replace(8 + pool, 0, strings)
        self.replace(8 + base, 0, offsets)
        self.add(28, len(offsets))
        self.add(16, len(names))
        self.add(12, len(offsets) + len(strings))
        self.add(4, len(offsets) + len(strings) + 20 + len(permission) + len(receiver) + len(activity))


def export():
    lines = ["# Entry and final SHA-256, then offset, old bytes, new bytes (+N inserts N zeros)."]
    with TemporaryDirectory() as tmp, ZipFile(APK) as base, ZipFile(BUILD / "patch.zip") as patch:
        from make_patch import NATIVE
        for path in NATIVE:
            base.extract(path, tmp)
        patch_native(Path(tmp) / "lib")
        metadata = "assets/bin/Data/Managed/Metadata/global-metadata.dat"
        for name in ["AndroidManifest.xml", metadata, *[p for p in NATIVE if p.endswith("libil2cpp.so")]]:
            if name == "AndroidManifest.xml":
                edits = Edits(patch.read(name))
                edits.application()
            elif name == metadata:
                edits = Edits(base.read(name))
                collection.instructions(edits)
            else:
                edits = Edits((Path(tmp) / name).read_bytes())
                edits.native("arm64" in name)
            lines += [name + "\t" + sha256(edits.data).hexdigest(), *edits.rows]
    (BUILD / "board.tsv").write_text("\n".join(lines) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    export()
