"""Lower non-local A05 callback returns after XAP GCC's register allocation.

In XAP small mode an ordinary 'leave N' drops a frame of N words, taking
the saved link from its final word. Some A05 hooks can return straight to
a ROM caller's caller. The C contract rom_return_N() says how many extra
caller-owned words to retire. GCC supplies the local frame size via enter.
An optional descriptive suffix distinguishes exits GCC would otherwise
merge. The suffix has no effect on the generated instruction. A GCC
tail call can include the mark and stack restoration immediately before
the branch. The pass folds only the verified small-mode epilogue into
the non-local return.

This pass takes only GCC assembly. It never consults addresses, firmware,
the PR03 mnemonic listing, or a per-function table. All ordinary code and
other calls remain as emitted by GCC.
"""
import re


_TYPE = re.compile(r"\s*\.type\s+([\w.$]+),\s*@function\s*")
_SIZE = re.compile(r"\s*\.size\s+([\w.$]+),.*")
_ENTER = re.compile(r"\s*enter\s+#(0x[0-9A-Fa-f]+|[1-9][0-9]*)\s*")
_INTRINSIC = re.compile(
    r"([ \t]+)(bsr|bra)[ \t]+rom_return_([1-9][0-9]*)(?:_[a-z][a-z0-9_]*)?[ \t]*"
)
_RESERVED = re.compile(r"\brom_return_")
_RESTORE_X = re.compile(r"\s*ld\s+X,@\((0x[0-9A-Fa-f]+|[0-9]+),Y\)\s*")
_DROP_FRAME = re.compile(r"\s*add\s+Y,#(0x[0-9A-Fa-f]+|[0-9]+)\s*")


def lower(assembly: str) -> str:
    """Convert direct calls to rom_return_N into XAP small-mode stack returns."""
    if not _RESERVED.search(assembly):
        return assembly
    directives = {line.strip() for line in assembly.splitlines()}
    if ".small" not in directives or not re.search(r"(?m)^\s*\.variant\s+xap2\+\s*$", assembly):
        raise ValueError("ROM returns require XAP2+ small mode")
    result = []
    function = None
    entered = False
    frame = 0
    for index, line in enumerate(assembly.splitlines(keepends=True), 1):
        code = line.rstrip("\r\n")
        ending = line[len(code):]
        kind = _TYPE.fullmatch(code)
        end = _SIZE.fullmatch(code)
        if _RESERVED.search(code):
            call = _INTRINSIC.fullmatch(code)
            if not call or not entered:
                raise ValueError(f"invalid ROM return reference on line {index}")
            indent, op, count = call.groups()
            if op == "bsr" and not frame:
                raise ValueError(f"no saved link for ROM return in {function}")
            if op == "bra" and frame:
                restore = _RESTORE_X.fullmatch(result[-2])
                drop = _DROP_FRAME.fullmatch(result[-1])
                if not (restore and drop and int(restore[1], 0) == frame - 1
                        and int(drop[1], 0) == frame):
                    raise ValueError(f"unsupported ROM return tail call in {function}")
                del result[-2:]
            words = frame + int(count)
            if words > 0x7fff:
                raise ValueError(f"ROM return exceeds positive XAP frame range in {function}")
            result.append(f"{indent}leave\t#0x{words:04x}{ending}")
            continue
        if kind:
            if function is not None:
                raise ValueError("nested XAP function declarations")
            function = kind[1]
            frame = 0
        elif end and function is not None:
            if end[1] != function or not entered:
                raise ValueError("mismatched XAP function boundary")
            function, entered = None, False
        elif function and code.strip() == function + ":":
            if entered:
                raise ValueError("duplicate XAP function label")
            entered = True
        elif entered and re.match(r"\s*enter\w*\b", code):
            prologue = _ENTER.fullmatch(code)
            if not prologue or frame:
                raise ValueError(f"unsupported prologue in {function}")
            frame = int(prologue[1], 0)
            if frame <= 0:
                raise ValueError(f"empty prologue in {function}")
        result.append(line)
    if function is not None:
        raise ValueError("unterminated XAP function")
    return "".join(result)


def direct_frame_access(assembly):
    """Fold redundant copies of Y in unoptimized XAP GCC frame expressions.

    The direct-call form reads a word at the same frame address. A direct
    BSR defines X (the return PC) before the callee can observe it. The
    address form copies Y directly to AH only when AL is overwritten by
    an immediate. Both paths retain the last flag-producing instruction.
    This is for small-mode C with ordinary stack RAM only.
    """
    if ".small" not in assembly.split() or not re.search(r"(?m)^\s*\.variant\s+xap2\+\s*$", assembly):
        raise ValueError("expected XAP2+ small mode for direct frame access")
    lines = assembly.splitlines(keepends=True)
    result = []
    frame = 0
    i = 0
    while i < len(lines):
        line = lines[i]
        enter = _ENTER.fullmatch(line)
        if enter:
            frame = int(enter[1], 0)
        elif line.lstrip().startswith((".type", ".size", ".section")):
            frame = 0
        if 2 <= frame <= 127 and i + 3 < len(lines) and line.split() == ["ld", "AL,@$XAP_UY"]:
            move, use, after = lines[i+1:i+4]
            load = re.fullmatch(r"\s*ld\s+AL,@\((0x[0-9a-fA-F]+|[0-9]+),X\)\s*", use)
            if (move.split() == ["ld", "X,@$XAP_AL"] and load and int(load[1], 0) < frame-1
                    and re.fullmatch(r"\s*bsr\s+[a-zA-Z_][\w.$]*\s*", after)):
                result.append(use.replace(",X)", ",Y)"))
                i += 3
                continue
            add = re.fullmatch(r"\s*add\s+AH,#(0x[0-9a-fA-F]+|[0-9]+)\s*", use)
            if (move.split() == ["ld", "AH,@$XAP_AL"] and add and int(add[1], 0) < frame-1
                    and re.fullmatch(r"\s*ld\s+AL,#(?:0x[0-9a-fA-F]+|[0-9]+)\s*", after)):
                result.append(move.replace("@$XAP_AL", "@$XAP_UY"))
                i += 2
                continue
        result.append(line)
        i += 1
    return "".join(result)
