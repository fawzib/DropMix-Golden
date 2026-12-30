"""Generate the v21 Unity/Android Firmware bridge for both game builds.

Run tools/board.py with keystone-engine, pyelftools and ziglang 0.13.0.
The offline APK build consumes the reviewed edits, not this compiler.
"""
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from elftools.elf.elffile import ELFFile


def compile_method(wide, source, entry):
    with TemporaryDirectory() as tmp:
        obj = Path(tmp) / "poll.o"
        arch = ["-target", "aarch64-linux-android", "-mno-outline-atomics"] if wide else [
            "-target", "arm-linux-android", "-mcpu=cortex_a8", "-marm"]
        subprocess.run([sys.executable, "-m", "ziglang", "cc", *arch, "-Oz", "-ffreestanding",
                        "-fno-stack-protector", "-fno-jump-tables", "-fno-vectorize",
                        "-fno-slp-vectorize", "-Wall", "-Werror", "-c",
                        Path(__file__).with_name(source), "-o", obj], check=True)
        with obj.open("rb") as stream:
            elf = ELFFile(stream)
            symbol, = elf.get_section_by_name(".symtab").get_symbol_by_name(entry)
            if (symbol["st_value"] or elf.get_section_by_name(".rel.text") or
                    elf.get_section_by_name(".rela.text")):
                raise ValueError(f"{entry} must be self-contained and position independent")
            return elf.get_section_by_name(".text").data()


def install(wide, hook, poll):
    # BSS, immediately after the existing map pointer. link, revisionLink,
    # finalReply, loadingCustom. No peer information is published to Android.
    if wide:
        hook(0x16ddcdc, "stp d9,d8,[sp,#-0x40]!", f"""
            stp x0,x1,[sp,#-32]!
            stp x29,x30,[sp,#16]
            adrp x3,#0x2d92000
            add x3,x3,#0x468
            ldur x2,[x3,#-8]
            cbz x2,original
            add x2,x2,#0x50000
            add x2,x2,#8
            adrp x1,#0x29e0000
            mov x9,#0x29e0000
            sub x1,x1,x9
            bl #{poll}
        original:
            ldp x29,x30,[sp,#16]
            ldp x0,x1,[sp],#32
            stp d9,d8,[sp,#-0x40]!
            b #0x16ddce0
        """)
        # OnConnect and the actual decoded revision assignment, respectively.
        hook(0x1a80164, "stp x22,x21,[sp,#-0x30]!", """
            adrp x9,#0x2d92000
            ldr w10,[x9,#0x468]
            add w10,w10,#1
            str w10,[x9,#0x468]
            stp x22,x21,[sp,#-0x30]!
            b #0x1a80168
        """)
        hook(0x16ec758, "str x0,[x19,#0x158]", """
            str x0,[x19,#0x158]
            adrp x8,#0x2d92000
            ldr w9,[x8,#0x468]
            str w9,[x8,#0x46c]
            b #0x16ec75c
        """)
        # Final control write completion, not DisplayFinished.
        hook(0x1a7c2f8, "stp x22,x21,[sp,#-0x30]!", """
            adrp x9,#0x2d92000
            mov w10,#1
            str w10,[x9,#0x470]
            stp x22,x21,[sp,#-0x30]!
            b #0x1a7c2fc
        """)
        # ReadImageFile() normally calls TextAsset.get_text. Only during a
        # synchronous Custom load use il2cpp_string_new_len on verified bytes.
        hook(0x1a57f10, "bl #0xc45e40", """
            adrp x9,#0x2d92000
            ldr w10,[x9,#0x474]
            cbz w10,stock
            ldr x0,[x9,#0x460]
            add x0,x0,#0x50000
            add x0,x0,#0x100
            mov w1,#0xa913
            movk w1,#4,lsl #16
            b #0xed6760
        stock:
            b #0xc45e40
        """, "bl")
    else:
        hook(0x14c08a0, "push {r4,r5,r6,sl,fp,lr}", f"""
            push {{r0,r1,r4,lr}}
            relative r3 2824d0c
            ldr r2,[r3,#-4]
            cmp r2,#0
            beq original
            add r2,r2,#0x50000
            add r2,r2,#8
            relative r1 0
            bl #{poll}
        original:
            pop {{r0,r1,r4,lr}}
            push {{r4,r5,r6,sl,fp,lr}}
            b #0x14c08a4
        """)
        hook(0x190eb98, "push {r4,r5,fp,lr}", """
            relative ip 2824d0c
            ldr r3,[ip]
            add r3,r3,#1
            str r3,[ip]
            push {r4,r5,fp,lr}
            b #0x190eb9c
        """)
        hook(0x14d2d04, "str r0,[r4,#0xec]", """
            str r0,[r4,#0xec]
            push {r3,ip}
            relative ip 2824d0c
            ldr r3,[ip]
            str r3,[ip,#4]
            pop {r3,ip}
            b #0x14d2d08
        """)
        hook(0x1909f40, "push {r4,r5,r6,sl,fp,lr}", """
            relative ip 2824d0c
            mov r3,#1
            str r3,[ip,#8]
            push {r4,r5,r6,sl,fp,lr}
            b #0x1909f44
        """)
        hook(0x18de44c, "bl #0x858a9c", """
            relative ip 2824d0c
            ldr r3,[ip,#12]
            cmp r3,#0
            beq stock
            ldr r0,[ip,#-4]
            add r0,r0,#0x50000
            add r0,r0,#0x100
            movw r1,#0xa913
            movt r1,#4
            b #0xb31ba0
        stock:
            b #0x858a9c
        """, "bl")
