"""Reassemble PR03's two embedded MCS-51 programs and compare in memory.

The source is a reconstruction, with labels assigned by observation. The
912-byte program polls flag bits. Its peripherals are unidentified. XAP
startup at 13E2 references the second length word, followed by the 534-byte
I/O program. The ordinary register interrupt has an independent bounded
simulation in pr03_bus. No physical access, output image or installer.
"""
from pathlib import Path
import re
import struct

SOURCE = Path(__file__).resolve().parents[1] / "firmware/probe/pr03_io_control.asm"
START, IO_HEADER, END = 0x10, 0x1d9, 0x2e5  # XAP program words, END exclusive

# Instruction forms used by these sources. The opcode selects the addressing
# mode. Direct bytes and immediate bytes are emitted in source order.
OP = {
    "nop": 0x00, "rr a": 0x03, "ret": 0x22, "rl a": 0x23, "reti": 0x32,
    "rlc a": 0x33, "orl a,@r1": 0x47, "inc dptr": 0xa3, "clr c": 0xc3,
    "movx a,@dptr": 0xe0, "clr a": 0xe4, "mov a,@r0": 0xe6, "mov a,@r1": 0xe7,
    "movx @dptr,a": 0xf0, "cpl a": 0xf4, "mov @r0,a": 0xf6, "mov @r1,a": 0xf7,
    "add a,#n": 0x24, "orl a,#n": 0x44, "anl a,#n": 0x54, "mov a,#n": 0x74,
    "mov n,#n": 0x75, "mov @r1,#n": 0x77, "mov dptr,#n": 0x90,
    "mov n,c": 0x92, "mov c,n": 0xa2, "clr n": 0xc2, "setb n": 0xd2,
    "mov a,n": 0xe5, "mov n,a": 0xf5,
    "ajmp dest": 0x01, "ljmp dest": 0x02, "lcall dest": 0x12,
    "jb n,dest": 0x20, "jnb n,dest": 0x30, "jc dest": 0x40,
    "jz dest": 0x60, "jnz dest": 0x70, "sjmp dest": 0x80,
    "cjne a,#n,dest": 0xb4, "cjne a,n,dest": 0xb5,
}
for form, base in (
    ("inc r{}", 0x08), ("add a,r{}", 0x28), ("addc a,r{}", 0x38),
    ("orl a,r{}", 0x48), ("mov r{},#n", 0x78), ("mov n,r{}", 0x88),
    ("subb a,r{}", 0x98), ("cjne r{},#n,dest", 0xb8),
    ("djnz r{},dest", 0xd8), ("mov a,r{}", 0xe8), ("mov r{},a", 0xf8),
):
    for register in range(8):
        OP[form.format(register)] = base + register

BRANCHES = {"ajmp", "ljmp", "lcall", "jb", "jnb", "jc", "jz", "jnz", "sjmp", "cjne", "djnz"}


def instruction(line):
    mnemonic, _, tail = line.partition(" ")
    operands = [s.strip() for s in tail.split(",")] if tail else []
    dest = None
    if mnemonic in BRANCHES:
        if not operands or not operands[-1].isidentifier():
            raise ValueError("branch requires a label")
        dest = operands[-1]
        operands[-1] = "dest"
    data = bytearray()
    for i, operand in enumerate(operands):
        if re.fullmatch("#?0x[0-9a-f]+", operand):
            value = int(operand.lstrip("#"), 16)
            size = 2 if operands[0] == "dptr" else 1
            data.extend(value.to_bytes(size, "big"))
            operands[i] = "#n" if operand.startswith("#") else "n"
        elif operand in ("dest", "n", "#n") and not (dest and i==len(operands)-1):
            raise ValueError("missing operand")
    form = mnemonic + (" " + ",".join(operands) if operands else "")
    if form not in OP:
        raise ValueError(f"unsupported instruction {line}")
    return OP[form], data, dest


def assemble(section):
    """Two passes over a fixed-origin section. No raw data directives."""
    labels, fixups = {}, []
    code = bytearray()
    active = False
    for number, raw in enumerate(SOURCE.read_text(encoding="ascii").splitlines(), 1):
        line = raw.partition(";")[0].strip().lower()
        if line.startswith(".section "):
            active = line == ".section " + section
            continue
        if not line or not active:
            continue
        if line.endswith(":"):
            name = line[:-1]
            if not name.isidentifier() or name in labels:
                raise ValueError(f"invalid or duplicate label at {number}")
            labels[name] = len(code)
            continue
        try:
            op, data, dest = instruction(line)
        except (ValueError, OverflowError) as error:
            raise ValueError(f"{SOURCE.name}:{number}: {error}") from error
        code.append(op)
        code.extend(data)
        if dest:
            fixups.append((len(code), op, dest))
            code.extend(bytes(2 if op in (0x02, 0x12) else 1))
    if not code:
        raise ValueError(f"missing section {section}")
    for at, op, name in fixups:
        if name not in labels or labels[name] >= len(code):
            raise ValueError(f"unresolved destination {name}")
        target = labels[name]
        if op in (0x02, 0x12):  # LJMP and LCALL
            struct.pack_into(">H", code, at, target)
        elif op == 0x01:  # AJMP within the same 2 KiB page as the next PC
            if (at+1) >> 11 != target >> 11:
                raise ValueError(f"jump crosses page to {name}")
            code[at-1] |= (target >> 8 & 7) << 5
            code[at] = target & 255
        else:
            delta = target - (at+1)
            if not -128 <= delta <= 127:
                raise ValueError(f"relative jump too far to {name}")
            code[at] = delta & 255
    return bytes(code)


def rebuild_aux():
    """The earlier 912 bytes in MCS-51 instruction order."""
    return assemble("aux")


def rebuild_io():
    """The 534 bytes in I/O processor instruction order."""
    return assemble("io")


def rebuild():
    """XAP [0x0010, 0x02e5), including both length words, as stored in PR03."""
    packed = bytearray()
    for code, words in ((rebuild_aux(), IO_HEADER-START), (rebuild_io(), END-IO_HEADER)):
        if len(code) != 2*(words-1):
            raise ValueError("peripheral program changed length")
        packed.extend(struct.pack(">H", len(code)))
        # The first MCS-51 byte sits in the low half of each big-endian XAP word.
        for lo, hi in zip(code[::2], code[1::2]):
            packed.extend((hi, lo))
    return bytes(packed)


def verify(apk):
    from pr03_bus import PeripheralReplay, ReaderIO
    from pr03_play import check_pr03

    expected = rebuild()

    def compare(region, data):
        offset = 2*(0x2000 + START - region.start)
        if offset < 0 or bytes(data[offset:offset+len(expected)]) != expected:
            raise ValueError("reconstruction differs from the verified PR03 program")

    check_pr03.verify(apk, observe=compare)
    program = rebuild_io()
    if PeripheralReplay(apk).aux != program:
        raise ValueError("independent unpack of I/O program differs")
    for value in range(256):
        device = ReaderIO(program, 0x5a00 | value)
        if device.start((value << 8) | 0x55) != (value << 8) | 0x5a:
            raise ValueError("register response order changed")
        device.acknowledge(0)
    print(f"{Path(apk).name}: 725 XAP words match, 912 + 534 instruction bytes, 256 modeled register transfers.")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("apk", nargs="+", type=Path)
    for path in parser.parse_args().apk:
        verify(path)
