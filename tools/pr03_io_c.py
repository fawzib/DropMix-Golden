"""Compile the PR03 I/O controller from a small, fixed-allocation C99 subset.

The target ABI lives in io.h. Functions have no stack frame. Inline byte
arguments are constants or the accumulator. The supported control structures
are braced branches, counter loops, polling loops and interrupt vectors.
Only the instruction encoder is shared with the mnemonic assembler. The C
compiler never opens a firmware image, listing or assembly source.
"""
from dataclasses import dataclass
from pathlib import Path
import re

from pr03_io_control import instruction

SOURCE = Path(__file__).resolve().parents[1] / "firmware/probe/stock_8051"


def require(ok, message):
    if not ok:
        raise ValueError(message)


@dataclass(frozen=True)
class Location:
    kind: str
    address: int = 0
    count: int = 1
    pointer: bool = False

    def operand(self):
        if self.kind == "reg":
            return f"r{self.address}"
        if self.kind in ("data", "sfr", "bit"):
            return hex(self.address)
        if self.kind == "accumulator":
            return "a"
        raise ValueError(f"not a byte operand: {self}")


def declarations(header):
    """Read typed names and their memory spaces, including bit-addressed I/O."""
    objects, prototypes = {}, {}
    typedef = "typedef unsigned char byte;"
    require(header.count(typedef) == 1, "expected an unsigned byte type")
    text = header.replace(typedef, "")
    enum = re.search(r"enum\s*\{([^}]+)\};", text)
    require(enum, "missing constants")
    for field in enum[1].split(","):
        key, value = (s.strip() for s in field.split("="))
        require(key.isidentifier() and key not in objects, "invalid constant")
        objects[key] = int(value, 0)
    text = text.replace(enum[0], "")
    for line in re.sub(r"(?ms)^/\*.*?\*/", "", text).splitlines():
        if not line.strip():
            continue
        decl = re.fullmatch(
            r"extern (volatile )?(byte|_Bool|unsigned short) (\*?)(\w+)(?:\[(\d+)\])?;"
            r"\s*/\* (\w+)(?: (0x[\da-f]+|\d+))? \*/", line)
        if decl:
            volatile, ctype, ptr, name, count, kind, addr = decl.groups()
            size, number = int(count or 1), int(addr or "0", 0)
            require(name not in objects and kind in (
                "sfr", "data", "bit", "idata", "reg", "accumulator", "shifter"), line)
            require(bool(addr) == (kind not in ("accumulator", "shifter")), line)
            require(bool(count) == (kind == "idata") and 0 < size <= 256-number, line)
            require(kind != "reg" or number <= 7, line)
            require(not ptr or kind == "reg", line)
            require(kind == "reg" or kind in ("accumulator", "shifter") or volatile, line)
            require(ctype == {"bit": "_Bool", "shifter": "unsigned short"}.get(kind, "byte"), line)
            objects[name] = Location(kind, number, size, bool(ptr))
            continue
        func = re.fullmatch(r"void (\w+)\(void\);(?:\s*/\* (interrupt|vector \d+ [23]) \*/)?", line)
        if func:
            require(func[1] not in prototypes, "duplicate prototype")
            prototypes[func[1]] = func[2] or "normal"
        else:
            require(line == "void wait_cycles(byte cycles);", "unsupported declaration " + line)
    return objects, prototypes


class Parser:
    """Recursive descent, with C precedence and no evaluation of source text."""
    precedence = {"|": 1, "&": 2, "==": 3, "!=": 3, "<<": 4, ">>": 4, "+": 5}

    def __init__(self, source):
        text = re.sub(r"/\*.*?\*/", "", source, flags=re.S).strip()
        include = '#include "io.h"'
        require(text.startswith(include), "missing io.h")
        self.tokens = re.findall(r"\w+|--|\+\+|<<|>>|==|!=|\S", text[len(include):])
        self.tokens.append("<end>")
        self.pos = 0

    def peek(self):
        return self.tokens[self.pos]

    def accept(self, token):
        if self.peek() != token:
            return False
        self.pos += 1
        return True

    def take(self, expected=None):
        token = self.peek()
        require(token != "<end>" and (expected is None or token == expected),
                f"expected {expected}, found {token}")
        self.pos += 1
        return token

    def expr(self, minimum=1):
        token = self.take()
        if token == "(":
            left = self.expr()
            self.take(")")
        elif token in ("*", "&", "--"):
            left = (token, self.expr(6))
        elif token[0].isdigit():
            left = int(token, 0)
        else:
            require(token.isidentifier(), "invalid operand " + token)
            left = token
            if self.accept("["):
                left = ("index", token, self.expr())
                self.take("]")
        while self.precedence.get(self.peek(), 0) >= minimum:
            op = self.take()
            left = (op, left, self.expr(self.precedence[op]+1))
        return left

    def block(self):
        self.take("{")
        body = []
        while not self.accept("}"):
            if self.accept("if"):
                self.take("(")
                test = self.expr()
                self.take(")")
                yes = self.block()
                no = self.block() if self.accept("else") else []
                body.append(("if", test, yes, no))
                continue
            if self.accept("for"):
                for token in ("(", ";", ";", ")", "{", "}"):
                    self.take(token)
                body.append(("idle",))
                continue
            if self.accept("do"):
                inner = self.block()
                self.take("while")
                self.take("(")
                body.append(("loop", inner, self.expr()))
                self.take(")")
            elif self.accept("while"):
                self.take("(")
                test = self.expr()
                self.take(")")
                require(not self.block(), "only empty polling loops")
                body.append(("poll", test))
                continue
            elif self.accept("++"):
                body.append(("inc", self.expr()))
            else:
                left = self.expr()
                if self.accept("("):
                    args = []
                    if not self.accept(")"):
                        args.append(self.expr())
                        while self.accept(","):
                            args.append(self.expr())
                        self.take(")")
                    body.append(("call", left, args))
                else:
                    self.take("=")
                    body.append(("store", left, self.expr()))
            self.take(";")
        return body

    def functions(self):
        functions = {}
        while self.peek() != "<end>":
            inline = self.accept("static")
            if inline:
                self.take("inline")
            self.take("void")
            name = self.take()
            require(name.isidentifier() and name not in functions, "bad function " + name)
            self.take("(")
            params = []
            if not self.accept("void"):
                while True:
                    self.take("byte")
                    param = self.take()
                    require(param.isidentifier() and param not in params, "bad parameter")
                    params.append(param)
                    if not self.accept(","):
                        break
            self.take(")")
            require(inline or not params, "non-inline parameters")
            functions[name] = (inline, params, self.block())
        return functions


class Code:
    """Local labels, absolute calls and range-checked PC-relative branches."""
    def __init__(self):
        self.data = bytearray()
        self.labels = {}
        self.fixups = []
        self.serial = 0

    def label(self):
        self.serial += 1
        return f"_branch_{self.serial}"

    def mark(self, name):
        require(name not in self.labels, "duplicate label " + name)
        self.labels[name] = len(self.data)

    def emit(self, text):
        op, data, target = instruction(text)
        self.data.append(op)
        self.data.extend(data)
        if target:
            wide = text.split()[0] in ("lcall", "ljmp")
            self.fixups.append((len(self.data), wide, target))
            self.data.extend(bytes(2 if wide else 1))

    def link(self):
        for pos, wide, target in self.fixups:
            require(target in self.labels, "missing target " + target)
            dest = self.labels[target]
            require(dest < len(self.data), "jump past program")
            if wide:
                self.data[pos:pos+2] = dest.to_bytes(2, "big")
            else:
                rel = dest-pos-1
                require(-128 <= rel <= 127, "short jump out of range")
                self.data[pos] = rel & 255
        return bytes(self.data)


def isop(node, op):
    return isinstance(node, tuple) and node[0] == op


def immediate(n):
    require(isinstance(n, int) and 0 <= n <= 255, f"expected byte, got {n}")
    return "#" + hex(n)


class Compiler(Code):
    def __init__(self, header, source):
        super().__init__()
        self.objects, self.abi = declarations(header)
        self.functions = Parser(source).functions()
        require(set(self.abi) == {k for k, v in self.functions.items() if not v[0]},
                "functions differ from declarations")

    def resolve(self, expr, env):
        if isinstance(expr, str):
            require(expr in env, "undeclared variable " + expr)
            return env[expr]
        if not isinstance(expr, tuple):
            return expr
        op = expr[0]
        args = [self.resolve(e, env) for e in expr[1:]]
        if op == "&" and len(args) == 1 and isop(args[0], "index"):
            _, array, index = args[0]
            require(isinstance(array, Location) and array.kind == "idata" and
                    isinstance(index, int) and 0 <= index < array.count, "invalid array index")
            return array.address + index
        if len(args) == 2 and all(isinstance(v, int) for v in args):
            left, right = args
            if op == "|":
                return left | right
            if op == "+":
                return left + right
            if op == "&":
                return left & right
        return (op, *args)

    def byte_operand(self, src):
        if isop(src, "*"):
            ptr = src[1]
            require(isinstance(ptr, Location) and ptr.pointer and ptr.address < 2,
                    "indirect accesses require R0 or R1")
            return "@" + ptr.operand()
        require(isinstance(src, Location), f"unsupported byte expression {src}")
        return src.operand()

    def load(self, expr):
        """Evaluate byte expressions into A, including truncated shifts."""
        if isinstance(expr, int):
            self.emit("mov a," + immediate(expr))
        elif isop(expr, "<<") or isop(expr, ">>"):
            op, src, amount = expr
            require(isinstance(amount, int) and 0 < amount < 8, "invalid shift")
            self.load(src)
            for _ in range(amount):
                self.emit("rl a" if op == "<<" else "rr a")
            mask = (255 << amount) & 255 if op == "<<" else 255 >> amount
            self.emit("anl a," + immediate(mask))
        elif isop(expr, "|") or isop(expr, "&"):
            op, left, right = expr
            self.load(left)
            arg = immediate(right) if isinstance(right, int) else self.byte_operand(right)
            self.emit(("orl a," if op == "|" else "anl a,") + arg)
        elif isop(expr, "+"):
            self.load(expr[1])
            self.emit("add a," + immediate(expr[2]))
        elif isinstance(expr, Location) and expr.kind == "idata":
            self.emit("mov a," + immediate(expr.address))
        else:
            arg = self.byte_operand(expr)
            if arg != "a":
                self.emit("mov a," + arg)

    def store(self, dst, src):
        if isinstance(dst, Location) and dst.kind == "bit":
            if isinstance(src, int):
                require(src in (0, 1), "invalid bit")
                self.emit(("setb " if src else "clr ") + dst.operand())
            else:
                require(isop(src, "&") and src[2] == 1 and isop(src[1], ">>") and
                        src[1][2] == 8 and src[1][1].kind == "shifter", "expected bit 8")
                self.emit("mov " + dst.operand() + ",c")
            return
        if isinstance(dst, Location) and dst.kind == "shifter":
            # The 9 live bits of the shift expression occupy C:A. The
            # initial low bit dies before the low byte is read, after eight
            # samples. Each subsequent shift inserts the sampled bit.
            if isop(src, "<<") and src[2] == 1:
                self.load(src[1])
            elif isop(src, "|") and src[1] == ("<<", dst, 1) and src[2].kind == "bit":
                self.emit("mov c," + src[2].operand())
            else:
                raise ValueError("unsupported shifter expression")
            self.emit("rlc a")
            return
        out = self.byte_operand(dst)
        if isinstance(src, Location) and src.kind == "idata":
            src = src.address
        if isinstance(src, int):
            self.emit("mov " + out + "," + immediate(src))
        else:
            if not (isinstance(src, Location) and src.kind == "shifter"):
                self.load(src)
            if out != "a":
                self.emit("mov " + out + ",a")

    def counter(self, expr, dest):
        require(isop(expr, "--") and expr[1].kind == "reg", "expected register countdown")
        self.emit("djnz " + expr[1].operand() + "," + dest)

    def block(self, body, env, calls):
        for op, *args in body:
            if op == "call":
                name, values = args
                actual = [self.resolve(v, env) for v in values]
                if name == "wait_cycles":
                    require(len(actual) == 1 and isinstance(actual[0], int) and
                            0 < actual[0] <= 255, "invalid cycle delay")
                    for _ in range(actual[0]):
                        self.emit("nop")
                    continue
                require(name in self.functions and name not in calls, "invalid call " + name)
                inline, params, inner = self.functions[name]
                require(len(params) == len(actual), "argument count " + name)
                if inline:
                    require(all(isinstance(a, int) or isinstance(a, Location) and
                                a.kind == "accumulator" for a in actual), "unsupported argument")
                    self.block(inner, self.objects | dict(zip(params, actual)), calls + [name])
                else:
                    require(self.abi[name] == "normal", "invalid call target")
                    self.emit("lcall " + name)
            elif op == "store":
                self.store(self.resolve(args[0], env), self.resolve(args[1], env))
            elif op == "inc":
                target = self.resolve(args[0], env)
                require(target.kind == "reg", "increment requires register")
                self.emit("inc " + target.operand())
            elif op == "if":
                test, yes, no = args
                cond = self.resolve(test, env)
                require(isop(cond, "==") or isop(cond, "!="), "unsupported condition")
                compare, left, right = cond
                other, end = self.label(), self.label()
                if isop(left, "--") and compare == "==" and right == 0:
                    self.counter(left, other)
                else:
                    self.load(left)
                    if compare == "==":
                        self.emit("cjne a," + immediate(right) + "," + other)
                    else:
                        require(right == 0, "expected zero test")
                        self.emit("jz " + other)
                self.block(yes, env, calls)
                if no:
                    # Use a full-width exit for indirect-memory dispatch.
                    self.emit(("ljmp " if isop(left, "*") else "sjmp ") + end)
                self.mark(other)
                self.block(no, env, calls)
                self.mark(end)
            elif op == "loop":
                repeat = self.label()
                self.mark(repeat)
                self.block(args[0], env, calls)
                self.counter(self.resolve(args[1], env), repeat)
            elif op == "idle":
                repeat = self.label()
                self.mark(repeat)
                self.emit("sjmp " + repeat)
            elif op == "poll":
                test = self.resolve(args[0], env)
                require(isop(test, "!=") and test[2] == 0 and
                        test[1].kind in ("sfr", "data"), "expected direct zero poll")
                self.emit("clr a")
                repeat = self.label()
                self.mark(repeat)
                self.emit("cjne a," + test[1].operand() + "," + repeat)
            else:
                raise ValueError("unsupported statement " + op)

    def generate(self):
        starts = []
        for name, (inline, params, body) in self.functions.items():
            if inline:
                continue
            self.mark(name)
            starts.append((name, len(self.data)))
            abi = self.abi[name]
            if abi.startswith("vector "):
                _, address, width = abi.split()
                require(len(self.data) == int(address), "wrong vector origin")
                require(len(body) == 1 and body[0][0] == "call" and not body[0][2],
                        "vector must forward to one function")
                self.emit(("sjmp " if width == "2" else "ljmp ") + body[0][1])
            else:
                self.block(body, self.objects, [name])
                if not body or body[-1][0] != "idle":
                    self.emit("reti" if abi == "interrupt" else "ret")
        program = self.link()
        stops = [at for _, at in starts[1:]] + [len(program)]
        return [(name, program[start:stop]) for (name, start), stop in zip(starts, stops)]


def compile_io(folder=SOURCE):
    """Return the ordered functions, with all jumps and calls resolved."""
    header = (folder / "io.h").read_text(encoding="ascii")
    source = (folder / "io.c").read_text(encoding="ascii")
    return Compiler(header, source).generate()
