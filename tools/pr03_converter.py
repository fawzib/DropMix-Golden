"""Offline CSR SDK converter adapter from the verified PR03 stock comparison.

Only the pinned SDK binary can run here. Its two XUV files, stdio and
output exist in the guest. No host PE execution or hardware access.
"""

import io
import re
from hashlib import sha256
from struct import pack, unpack_from

from unicorn import (
    UC_ARCH_X86,
    UC_HOOK_CODE,
    UC_MODE_32,
    UC_PROT_EXEC,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
)
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EFLAGS, UC_X86_REG_ESP

SDK_SHA256 = "b65f697dc9286e9ef695a237001f2df679db4f37b338eb6e1db14d25c7657819"
options = [
    s.encode("ascii")
    for s in [
        "gennvsimage.exe",
        "-e",
        "-s",
        "0x0f16",
        "-i",
        "app.xuv",
        "-n",
        "app.fwnvs.xuv",
        "-N",
        "-o",
        "stock.img",
    ]
]


def convert(executable, directory):
    if not __debug__:
        raise RuntimeError("The SDK checks require Python assertions")
    data = executable.read_bytes()
    if sha256(data).hexdigest() != SDK_SHA256:
        raise ValueError("Unrecognized SDK converter")
    argv = options
    p32 = lambda x: pack("<I", x & 0xFFFFFFFF)
    r16 = lambda x: unpack_from("<H", data, x)[0]
    r32 = lambda x: unpack_from("<I", data, x)[0]
    pe = r32(60)
    opt = pe + 24
    base = r32(opt + 28)
    entry = base + r32(opt + 16)
    image = {
        "app.xuv": (directory / "app.xuv").read_bytes(),
        "app.fwnvs.xuv": (directory / "app.fwnvs.xuv").read_bytes(),
    }
    m = Uc(UC_ARCH_X86, UC_MODE_32)
    m.mem_map(base, 0xC0000, UC_PROT_READ | UC_PROT_WRITE)
    m.mem_write(base, data[:1024])
    for i in range(r16(pe + 6)):
        o = opt + r16(pe + 20) + i * 40
        r, off, size = r32(o + 12), r32(o + 20), r32(o + 16)
        if size:
            m.mem_write(base + r, data[off : off + size])
    m.mem_protect(base + 4096, 0x3B000, UC_PROT_READ | UC_PROT_EXEC)
    H = 0x1000000
    m.mem_map(H, 0x4000000, UC_PROT_READ | UC_PROT_WRITE)
    m.mem_map(0x9000000, 0x200000, UC_PROT_READ | UC_PROT_WRITE)
    traps = 0xA000000
    m.mem_map(traps, 0x10000, UC_PROT_READ | UC_PROT_EXEC)
    rd = lambda a: unpack_from("<I", m.mem_read(a, 4))[0]
    write = lambda a, v: m.mem_write(a, p32(v))

    def string(a):
        b = bytearray()
        while 1:
            assert len(b) < 2048
            s = m.mem_read(a, min(96, 4096 - (a & 4095)))
            k = s.find(b"\0")
            if k >= 0:
                return bytes(b + s[:k])
            b += s
            a += len(s)

    def alloc(n, buf=None):
        nonlocal H
        a = H
        H += (max(16, n) + 15) & ~15
        assert H < 0x5000000
        lengths[a] = n
        if buf:
            m.mem_write(a, bytes(buf))
        return a

    lengths = {}
    cstring = lambda s: alloc(len(s) + 1, s + b"\0")
    env = alloc(16)
    args = alloc(4 * (1 + len(argv)), b"".join(p32(cstring(s)) for s in argv))
    pargv = alloc(4, p32(args))
    tenv = alloc(4, p32(env))
    iob = alloc(32 * 8)
    variables = {b"_iob": iob, b"__mb_cur_max": alloc(4, p32(1))}

    def charflags(c):
        f = 0
        if 65 <= c <= 90:
            f |= 0x101
        if 97 <= c <= 122:
            f |= 0x102
        if 48 <= c <= 57:
            f |= 4
        if c == 32 or 9 <= c <= 13:
            f |= 8
        if c < 32 or c == 127:
            f |= 32
        if c == 32:
            f |= 64
        if 65 <= c <= 70 or 97 <= c <= 102 or 48 <= c <= 57:
            f |= 128
        if c > 32 and c < 127 and not (f & 0x107):
            f |= 16
        return f

    tab = alloc(514, b"\0\0" + b"".join(pack("<H", charflags(c)) for c in range(256)))
    variables[b"_pctype"] = alloc(4, p32(tab + 2))
    variables[b"_ctype"] = tab
    loc = cstring(b"C")
    empty = cstring(b"")
    localec = alloc(64, p32(cstring(b".")) + p32(empty) * 9 + b"\x7f" * 8)
    import_map = {}
    d = base + r32(opt + 104)
    while rd(d + 12):
        s = base + rd(d)
        t = base + rd(d + 16)
        while rd(s):
            key = string(base + rd(s) + 2)
            addr = traps + len(import_map) * 16
            import_map[addr] = key.decode("ascii")
            write(t, variables.get(key, addr))
            m.mem_write(addr, b"\xc3")
            s += 4
            t += 4
        d += 20
    m.reg_write(UC_X86_REG_ESP, 0x91FFF00)
    m.reg_write(UC_X86_REG_EFLAGS, 0x202)
    files = {}
    handles = {}
    atoms = {}
    tls = {}
    console = bytearray()
    stopped = []

    def host(cpu, address, size, user):
        name = import_map[address]
        sp = cpu.reg_read(UC_X86_REG_ESP)
        a, b, c, d, _e = [rd(sp + 4 * i) for i in range(1, 6)]
        val = 0
        count = 0
        if name in (
            "__set_app_type",
            "_cexit",
            "atexit",
            "fflush",
            "_setmode",
            "setvbuf",
            "signal",
        ):
            pass
        elif name == "__p__fmode":
            val = env + 8
        elif name == "__p___argv":
            val = pargv
        elif name == "__p__environ":
            val = tenv
        elif name == "_errno":
            val = env + 12
        elif name == "_fileno":
            val = (a - iob) // 32
        elif name == "__getmainargs":
            write(a, len(argv))
            write(b, args)
            write(c, env)
        elif name == "_onexit":
            val = a
        elif name == "SetUnhandledExceptionFilter":
            count = 1
        elif name == "GetLastError":
            pass
        elif name == "SetLastError":
            count = 1
        elif name == "TlsAlloc":
            val = len(tls)
            tls[val] = 0
        elif name == "TlsSetValue":
            tls[a] = b
            val = 1
            count = 2
        elif name == "TlsGetValue":
            val = tls.get(a, 0)
            count = 1
        elif name == "TlsFree":
            count = 1
            val = 1
        elif name == "CreateMutexA":
            count = 3
            val = 77
        elif name == "WaitForSingleObject":
            count = 2
        elif name == "ReleaseMutex":
            count = 1
            val = 1
        elif name == "InterlockedIncrement":
            count = 1
            val = rd(a) + 1
            write(a, val)
        elif name == "FindAtomA":
            count = 1
            val = atoms.get(string(a), 0)
        elif name == "AddAtomA":
            count = 1
            val = atoms.setdefault(string(a), 0xC000 + len(atoms))
        elif name == "GetAtomNameA":
            count = 3
            key = next(k for k, v in atoms.items() if v == a)
            val = len(key)
            assert val < c
            m.mem_write(b, key + b"\0")
        elif name == "malloc":
            val = alloc(a)
        elif name == "free":
            pass
        elif name == "realloc":
            val = alloc(b)
            if a:
                m.mem_write(val, bytes(m.mem_read(a, min(b, lengths[a]))))
        elif name in ("memcpy", "memmove"):
            assert c <= 0x200000
            if c:
                m.mem_write(a, bytes(m.mem_read(b, c)))
            val = a
        elif name == "memset":
            assert c <= 0x200000
            if c:
                m.mem_write(a, bytes([b & 255]) * c)
            val = a
        elif name == "memchr":
            assert c <= 0x200000
            k = m.mem_read(a, c).find(bytes([b & 255]))
            val = a + k if k >= 0 else 0
        elif name in ("strcmp", "strncmp", "strcoll"):
            left, right = string(a), string(b)
            if name == "strncmp":
                left, right = left[:c], right[:c]
            val = int(left > right) - int(left < right)
        elif name in ("strchr",):
            k = (string(a) + b"\0").find(bytes([b & 255]))
            val = a + k if k >= 0 else 0
        elif name == "strcpy":
            m.mem_write(a, string(b) + b"\0")
            val = a
        elif name == "strcat":
            m.mem_write(a + len(string(a)), string(b) + b"\0")
            val = a
        elif name == "strlen":
            val = len(string(a))
        elif name == "getenv":
            val = 0
        elif name in ("strtoul", "strtol", "atoi"):
            arg = string(a)
            radix = c if name != "atoi" else 10
            if not radix:
                radix = 16 if arg.lower().lstrip().startswith(b"0x") else 10
            pattern = {10: rb"\s*[+-]?[0-9]+", 16: rb"\s*[+-]?(?:0[xX])?[0-9a-fA-F]+"}[
                radix
            ]
            match = re.match(pattern, arg)
            val = int(match[0], radix) if match else 0
            if b and name != "atoi":
                write(b, a + (len(match[0]) if match else 0))
        elif name == "fopen":
            path, mode = string(a).decode("ascii"), string(b)
            assert path in ("app.xuv", "app.fwnvs.xuv", "stock.img") and mode in (
                b"r",
                b"w",
                b"rb",
                b"wb",
                b"wt",
                b"rt",
            )
            assert (mode[:1] == b"w") == (path == "stock.img")
            val = alloc(128)
            files[val] = io.BytesIO(image.get(path, b""))
            handles[val] = path
        elif name == "fclose":
            if handles[a] == "stock.img":
                image["stock.img"] = files[a].getvalue()
        elif name == "ftell":
            val = files[a].tell()
        elif name == "fseek":
            files[a].seek(b if b < 0x80000000 else b - 0x100000000, c)
        elif name == "fread":
            assert b * c < 0x200000
            part = files[d].read(b * c)
            if part:
                m.mem_write(a, part)
            val = len(part) // b
        elif name == "getc":
            one = files[a].read(1)
            val = one[0] if one else -1
        elif name == "ungetc":
            files[b].seek(-1, 1)
            val = a
        elif name == "fputc":
            if b in files:
                files[b].write(bytes([a & 255]))
            else:
                assert b in (iob + 32, iob + 64)
                console.append(a & 255)
            val = a
        elif name == "fwrite":
            assert b * c < 0x200000
            if d in files:
                assert handles[d] == "stock.img" and files[d].tell() < 0x100000
                files[d].write(m.mem_read(a, b * c))
            else:
                assert d in (iob + 32, iob + 64)
                if len(console) < 0x200000:
                    console.extend(m.mem_read(a, b * c))
            val = c
        elif name == "sscanf":
            fmt = string(b)
            assert fmt == b"@%6x   %4x", repr(fmt)
            match = re.match(rb"@([0-9a-fA-F]{1,6})\s+([0-9a-fA-F]{1,4})", string(a))
            if match:
                write(c, int(match[1], 16))
                write(d, int(match[2], 16))
                val = 2
        elif name == "setlocale":
            val = loc
        elif name == "localeconv":
            val = localec
        elif name == "_isctype":
            val = charflags(a) & b
        elif name in ("_vsnprintf", "fprintf", "printf", "vfprintf"):
            fmt, arg = (
                (string(c), d)
                if name == "_vsnprintf"
                else (string(a), sp + 8)
                if name == "printf"
                else (string(b), c if name == "vfprintf" else sp + 12)
            )
            assert len(fmt) < 512
            tokens = []

            def token(k):
                nonlocal arg
                if k[0] == b"%%":
                    return k[0]
                width = k[1]
                num = rd(arg)
                arg += 4
                if width == b"*":
                    assert num <= 512
                    width = str(num).encode()
                    num = rd(arg)
                    arg += 4
                typ = k[2]
                if typ == b"s":
                    num = string(num)
                elif typ in (b"d", b"i") and num > 0x7FFFFFFF:
                    num -= 1 << 32
                tokens.append(num)
                return b"%" + width + typ

            fmt2 = re.sub(rb"%(\*|[-0-9]{0,3})(?:l|h)?([Xxuscdio%])", token, fmt)
            out = fmt2 % tuple(tokens)
            val = len(out)
            if name == "_vsnprintf":
                assert 0 < b <= 0x100000
                m.mem_write(a, (out + b"\0")[:b])
                if len(out) > b:
                    val = -1
            elif name != "printf" and a in handles:
                assert handles[a] == "stock.img" and files[a].tell() < 0x100000
                files[a].write(out)
            else:
                assert name == "printf" or a in (iob + 32, iob + 64)
                console.extend(out)
        elif name == "ExitProcess":
            stopped.append(a)
            cpu.emu_stop()
            return
        else:
            raise ValueError(("unsupported", name))
        if count:
            write(sp + 4 * count, rd(sp))
            cpu.reg_write(UC_X86_REG_ESP, sp + 4 * count)
        cpu.reg_write(UC_X86_REG_EAX, val & 0xFFFFFFFF)

    m.hook_add(UC_HOOK_CODE, host, begin=traps, end=traps + 0xFFFF)
    m.emu_start(entry, 0, timeout=215000000, count=400000000)
    if stopped != [0] or "stock.img" not in image:
        raise ValueError("SDK conversion failed")
    return image["stock.img"]
