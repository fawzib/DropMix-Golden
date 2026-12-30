"""Optional scratch-register allocation for XAP2+ small-mode C.

Apply only to functions using ordinary C objects for the stack slots
and the loaded pointer. In particular the pointer must not reference
a memory-mapped processor register, including AH itself. Neither the
ordinary compiler path nor arbitrary assembly should opt in.

GCC's xap.md models *movqi as setting NZ, addqi3 as setting CSNZ,
and AH and X as interchangeable 16-bit CHIP_REGS for these operations.
A temporary in X is immediately followed by a full reload of X and a
load into AH. Allocate that temporary to AH instead. The first three
operations see identical values, including address and addend, and
therefore set identical flags. The fourth fully defines X before its
only implicit use as the address register in the fifth. The fifth
overwrites AH without consuming it. The final register state and each
memory access are identical under the ordinary-object precondition.
No interrupt may rely on a scratch register in the middle of C code.

This pass accepts only compiler assembly and knows no stock positions
or instruction bytes. It cannot alter opcodes, immediates or addresses.
"""
import re

_SLOT = r"(0x[0-9a-fA-F]{1,4}|0|[1-9][0-9]{0,4})"
_WINDOW = (
    re.compile(r"\s*ld\s+X,@\(" + _SLOT + r",Y\)\s*"),
    re.compile(r"\s*add\s+X,#" + _SLOT + r"\s*"),
    re.compile(r"\s*st\s+X,@\(" + _SLOT + r",Y\)\s*"),
    re.compile(r"\s*ld\s+X,@\(" + _SLOT + r",Y\)\s*"),
    re.compile(r"\s*ld\s+AH,@\(" + _SLOT + r",X\)\s*"),
)
_ENTER = re.compile(r"\s*enter\s+#" + _SLOT + r"\s*")


def allocate(assembly, *, ordinary_objects=False):
    if not ordinary_objects:
        raise ValueError("requires ordinary stack and packet objects")
    lines = assembly.splitlines(keepends=True)
    if not any(line.strip() == ".small" for line in lines) or not any(
            re.fullmatch(r"\s*\.variant\s+xap2\+\s*", line) for line in lines):
        raise ValueError("requires XAP2+ small mode")
    frame = 0
    for i, line in enumerate(lines):
        entry = _ENTER.fullmatch(line)
        if entry:
            frame = int(entry[1], 0)
        elif line.lstrip().startswith((".size", ".section", ".type")):
            frame = 0
        if not 2 <= frame <= 127 or i + len(_WINDOW) > len(lines):
            continue
        window = [pattern.fullmatch(lines[i+j]) for j, pattern in enumerate(_WINDOW)]
        if not all(window):
            continue
        src, step, dst, reload, offset = (int(match[1], 0) for match in window)
        if not (src == reload and src != dst and max(src, dst) < frame-1 and
                0 < step == offset <= 127):
            continue
        for j in range(3):
            lines[i+j] = lines[i+j].replace("X,", "AH,", 1)
    return "".join(lines)
