"""Compile the register-allocated, freestanding C subset in stock_8051/auxiliary.c.

Input to code generation is a C AST and its storage declarations. No firmware,
reference listing, precomputed instruction streams or per-function templates.
Handlers have one call site each. That lets the compiler replace the return
stack with static continuations. Short constant loops are unrolled.
"""
from pathlib import Path
import re

from pycparser import c_ast as ast, c_parser

from pr03_io_control import instruction

SOURCE = Path(__file__).resolve().parents[1] / "firmware/probe/stock_8051/auxiliary.c"


def need(test, message):
    if not test:
        raise ValueError(message)


def num(n):
    return f"0x{n:02x}"


def kind(node, op):
    return isinstance(node, (ast.UnaryOp, ast.BinaryOp)) and node.op == op


class Object:
    """Assemble the generated operations. Resolve labels in the second pass."""

    def __init__(self):
        self.code = bytearray()
        self.labels = {}
        self.fixups = []
        self.ops = []
        self.functions = []

    def label(self, name):
        need(name not in self.labels, f"duplicate label {name}")
        self.labels[name] = len(self.code)

    def emit(self, line):
        self.ops.append((len(self.code), line))
        op, data, dest = instruction(line)
        self.code.append(op)
        self.code.extend(data)
        if dest:
            self.fixups.append((len(self.code), op, dest))
            self.code.append(0)

    def link(self):
        for pos, op, dest in self.fixups:
            need(dest in self.labels, f"undefined label {dest}")
            target = self.labels[dest]
            need(target < len(self.code), "branch past end of program")
            if op == 1:
                need(target >> 11 == (pos + 1) >> 11, "AJMP crosses page")
                self.code[pos-1] |= ((target >> 8) & 7) << 5
                self.code[pos] = target & 255
            else:
                offset = target - pos - 1
                need(-128 <= offset < 128, f"branch to {dest} out of range")
                self.code[pos] = offset & 255
        ends = [pc for pc, _ in self.functions[1:]] + [len(self.code)]
        return [(name, bytes(self.code[pc:end]))
                for (pc, name), end in zip(self.functions, ends)]


class Compiler:
    def __init__(self, text):
        self.out = Object()
        self.constants = {}
        self.locations = {}
        self.counts = {}
        self.funcs = []
        self.returns = {}
        self.serial = 0
        self.reset()
        lines = text.splitlines()
        tree = c_parser.CParser().parse(re.sub(
            r"/\*.*?\*/", lambda m: "\n" * m[0].count("\n"), text, flags=re.S))
        for d in tree.ext:
            if isinstance(d, ast.FuncDef):
                self.funcs.append(d)
            elif isinstance(d, ast.Typedef) or isinstance(d.type, ast.FuncDecl):
                continue
            elif isinstance(d.type, ast.Enum):
                for item in d.type.values.enumerators:
                    self.constants[item.name] = self.const(item.value)
            else:
                need(isinstance(d, ast.Decl) and d.init is None, "unsupported global")
                bind = re.search(r"/\* (xdata|r[0-7]|direct|bit)(?: (0x[0-9a-f]+))? \*/",
                                 lines[d.coord.line-1])
                need(bind, f"missing storage for {d.name}")
                where, addr = bind.groups()
                self.locations[d.name] = (where, int(addr, 16) if addr else None)
                if isinstance(d.type, ast.ArrayDecl):
                    self.counts[d.name] = self.const(d.type.dim)

    def reset(self):
        self.ptr = self.acc = self.carry = None

    def new(self):
        self.serial += 1
        return f"label_{self.serial}"

    def mark(self, name, *, join=False):
        self.out.label(name)
        # A label can have multiple incoming paths. Do not assume that
        # they all left the same temporary in the accumulator or CY.
        self.acc = self.carry = None
        if join:
            self.ptr = None

    def emit(self, line):
        # These instructions in the supported subset overwrite PSW.CY.
        if (line.startswith(("add ", "addc ", "subb ", "cjne ", "mov 0xd0,")) or
                line in ("clr c", "clr 0xd7", "setb 0xd7")):
            self.carry = None
        self.out.emit(line)

    def const(self, expr):
        if isinstance(expr, ast.Constant):
            return int(expr.value, 0)
        if isinstance(expr, ast.ID) and expr.name in self.constants:
            return self.constants[expr.name]
        if isinstance(expr, ast.TernaryOp):
            return self.const(expr.iftrue if self.const(expr.cond) else expr.iffalse)
        if isinstance(expr, ast.BinaryOp):
            a, b = self.const(expr.left), self.const(expr.right)
            if expr.op == "+": return a + b
            if expr.op == "<": return int(a < b)
            if expr.op == "<<": return a << b
        raise ValueError("expected compile-time expression")

    def location(self, e):
        if isinstance(e, ast.Cast):
            need(e.to_type.type.type.names == ["u8"], "only narrowing to u8 is supported")
            return self.location(e.expr)
        if isinstance(e, ast.ID):
            if e.name in self.constants:
                return "#" + num(self.const(e))
            if e.name in self.locals:
                return "a"
            mode, address = self.locations[e.name]
            if mode == "direct": return num(address)
            if mode == "bit": return "bit" + num(address)
            return mode
        if isinstance(e, ast.ArrayRef):
            name = e.name.name
            base, _ = self.locations[name]
            if base == "xdata":
                return "@dptr"
            i = self.const(e.subscript)
            need(0 <= i < self.counts[name], "array index out of bounds")
            reg = int(base[1]) + i
            need(reg < 8, "register array overflow")
            return f"r{reg}"
        if isinstance(e, ast.Constant):
            return "#" + num(self.const(e))
        return None

    def address(self, expr):
        """Use DPTR increments for adjacent bytes, including one skipped byte."""
        offset = expr.subscript
        try:
            addr = self.const(offset)
        except ValueError:
            need(kind(offset, "+") and not self.const(offset.left) & 255, "indexed page")
            low = self.location(offset.right)
            if self.acc == low:
                low = "a"
            addr = (self.const(offset.left), low)
            if addr != self.ptr:
                self.emit(f"mov 0x82,{low}")
                self.emit("mov 0x83,#" + num(addr[0] >> 8))
            self.ptr = addr
            return
        if isinstance(self.ptr, int) and 0 <= addr - self.ptr <= 2:
            for _ in range(addr - self.ptr):
                self.emit("inc dptr")
        else:
            self.emit("mov dptr,#" + num(addr))
        self.ptr = addr

    def load(self, e, zero=False):
        if isinstance(e, ast.Cast):
            need(e.to_type.type.type.names == ["u8"], "cast")
            self.load(e.expr)
            return
        src = self.location(e)
        if src == "@dptr":
            self.address(e)
            self.emit("movx a,@dptr")
            self.acc = None
        elif src:
            if src == "a" or self.acc == src:
                return
            self.emit("clr a" if zero and src == "#0x00" else "mov a," + src)
            self.acc = src
        elif kind(e, "~"):
            self.load(e.expr)
            self.emit("cpl a")
            self.acc = None
        elif isinstance(e, ast.BinaryOp):
            self.binary(e)
        elif isinstance(e, ast.TernaryOp):
            no, end = self.new(), self.new()
            self.branch(e.cond, no, False)
            self.load(e.iftrue)
            self.emit("ajmp " + end)
            self.mark(no)
            self.load(e.iffalse)
            self.mark(end)
        else:
            raise ValueError(f"unsupported value at {e.coord}")

    def binary(self, e):
        # Select a circular left shift for (v << n) | (v >> (8-n)).
        if e.op == "|" and kind(e.left, "<<") and kind(e.right, ">>"):
            n = self.const(e.left.right)
            need(0 < n < 8 and self.const(e.right.right) == 8-n and
                 isinstance(e.left.left, ast.ID) and isinstance(e.right.left, ast.ID) and
                 e.left.left.name == e.right.left.name, "invalid rotate")
            self.load(e.left.left)
            for _ in range(n):
                self.emit("rl a")
        elif e.op in ("+", "-"):
            carry = kind(e.right, ">>")
            base = e.left if carry else e
            need(isinstance(base, ast.BinaryOp) and base.op == e.op, "invalid carry expression")
            self.load(base.left)
            if carry:
                # Check *after* loading the left operand, which can itself
                # overwrite CY. An addition produces bit 8, a subtraction
                # bit 15. An explicit zero seeds either kind of chain.
                source = e.right.left
                need(isinstance(source, ast.ID) and self.carry and
                     self.carry[0] == source.name, f"unavailable carry source at {e.coord}")
                bit = self.carry[1] or (8 if e.op == "+" else 15)
                need(self.const(e.right.right) == bit, f"expected carry bit {bit} at {e.coord}")
            if e.op == "-" and not carry:
                self.emit("clr c")
            mnemonic = "subb" if e.op == "-" else "addc" if carry else "add"
            self.emit(f"{mnemonic} a,{self.location(base.right)}")
        elif e.op in ("&", "|"):
            self.load(e.left)
            self.logic(e.op, e.right)
        else:
            raise ValueError(f"unsupported operator at {e.coord}")
        self.acc = None

    def logic(self, op, rhs):
        if op == "&" and kind(rhs, "~") and kind(rhs.expr, "<<"):
            mask, instruction_name = self.const(rhs.expr), "clr"
        elif op == "|" and kind(rhs, "<<"):
            mask, instruction_name = self.const(rhs), "setb"
        else:
            self.emit(("anl" if op == "&" else "orl") + " a," + self.location(rhs))
            return
        need(0 < mask <= 128 and not (mask & (mask-1)), "not a single bit")
        self.emit(instruction_name + " " + num(0xe0 + mask.bit_length()-1))

    def assign(self, e):
        dst, src = self.location(e.lvalue), self.location(e.rvalue)
        if isinstance(e.lvalue, ast.ID) and self.locals.get(e.lvalue.name) == "u16":
            # Wide temporaries occupy A and CY. The zero initializer
            # seeds a carry chain only, without loading the accumulator.
            need(e.op == "=", "unsupported wide assignment")
            if src == "#0x00":
                self.emit("clr c")
                bit = None
            else:
                need(isinstance(e.rvalue, ast.BinaryOp) and e.rvalue.op in ("+", "-"),
                     "expected byte addition or subtraction for wide temporary")
                self.binary(e.rvalue)
                bit = 8 if e.rvalue.op == "+" else 15
            self.carry = (e.lvalue.name, bit)
            return
        if dst.startswith("bit"):
            need(e.op == "=" and self.const(e.rvalue) in (0, 1), "bit assignment")
            self.emit(("setb " if self.const(e.rvalue) else "clr ") + dst[3:])
            return
        if e.op in ("|=", "&="):
            self.load(e.lvalue)
            self.logic(e.op[0], e.rvalue)
            self.acc = None
        elif e.op != "=":
            self.binary(ast.BinaryOp(e.op[:-1], e.lvalue, e.rvalue))
        elif dst == "@dptr":
            if src and src != "@dptr":
                self.address(e.lvalue)
                self.load(e.rvalue, zero=True)
            else:
                self.load(e.rvalue)
                self.address(e.lvalue)
            self.emit("movx @dptr,a")
            return
        elif dst != "a" and src and src.startswith("#"):
            self.emit(f"mov {dst},{src}")
            if self.acc == dst:
                self.acc = None
            return
        else:
            self.load(e.rvalue)
        if dst == "@dptr":
            self.emit("movx @dptr,a")
        elif dst != "a":
            self.emit(f"mov {dst},a")
            self.acc = dst

    def branch(self, e, target, sense):
        """Branch to target when the boolean expression has the given sense."""
        if kind(e, "!"):
            self.branch(e.expr, target, not sense)
            return
        if kind(e, "||"):
            if sense:
                self.branch(e.left, target, True)
                self.branch(e.right, target, True)
            else:
                passed = self.new()
                self.branch(e.left, passed, True)
                self.branch(e.right, target, False)
                self.mark(passed)
            return
        if kind(e, "==") or kind(e, "!="):
            equal = (e.op == "==") == sense
            n = self.const(e.right)
            if not n:
                self.branch(e.left, target, not equal)
                return
            loc = self.location(e.left)
            if not loc or not loc.startswith("r"):
                self.load(e.left)
                loc = "a"
            miss = self.new() if equal else target
            self.emit(f"cjne {loc},#{num(n)},{miss}")
            if equal:
                self.emit("sjmp " + target)
                self.mark(miss)
            return
        if kind(e, ">") or kind(e, "<"):
            need((e.op == "<") == sense, "unsupported unsigned comparison")
            if self.acc != self.location(e.left):
                self.emit("clr c")
                self.load(e.left)
            else:
                self.emit("clr c")
            self.emit("subb a," + self.location(e.right))
            self.acc = None
            self.emit("jc " + target)
            if e.op == ">":
                self.emit("jz " + target)
            return
        loc = self.location(e)
        if loc and loc.startswith("bit"):
            bit = loc[3:]
        elif kind(e, "&") and self.const(e.right).bit_count() == 1:
            index = self.const(e.right).bit_length()-1
            need(0 <= index < 8, "bit test exceeds one byte")
            left = self.location(e.left)
            if left and left.startswith("0x") and 0x20 <= int(left, 16) < 0x30:
                bit = num(8*(int(left, 16)-0x20) + index)
            else:
                self.load(e.left)
                bit = num(0xe0 + index)
        else:
            self.load(e)
            self.emit(("jnz " if sense else "jz ") + target)
            return
        self.emit(("jb " if sense else "jnb ") + bit + "," + target)

    def unroll(self, loop):
        index, = loop.init.decls
        name = index.name
        need(name not in self.constants and kind(loop.cond, "<") and
             loop.cond.left.name == name and kind(loop.next, "p++") and
             loop.next.expr.name == name, "expected ascending loop")
        lo, hi = self.const(index.init), self.const(loop.cond.right)
        need(0 <= lo < hi <= 256, "invalid loop bounds")
        for value in range(lo, hi):
            self.constants[name] = value
            self.stmt(loop.stmt)
        del self.constants[name]

    def conditional(self, stmt, after=None):
        if isinstance(stmt.iftrue, (ast.Goto, ast.Return)) and not stmt.iffalse:
            label = self.end if isinstance(stmt.iftrue, ast.Return) else self.local(stmt.iftrue.name)
            self.branch(stmt.cond, label, True)
            return
        other = after or self.new()
        self.branch(stmt.cond, other, False)
        before = self.ptr
        self.stmt(stmt.iftrue)
        if after:
            need(not stmt.iffalse, "loop tail must have a single arm")
            return
        if stmt.iffalse:
            end = self.new()
            self.emit("sjmp " + end)
            yes = self.ptr
            self.mark(other)
            self.ptr = before
            self.stmt(stmt.iffalse)
            self.mark(end, join=yes != self.ptr)
        else:
            self.mark(other, join=before != self.ptr)

    def local(self, name):
        return self.fn + "__" + name

    def stmt(self, s):
        if isinstance(s, ast.Compound):
            for child in s.block_items or []:
                self.stmt(child)
        elif isinstance(s, ast.Decl):
            tag, = s.type.type.names
            need(tag in ("u8", "u16") and not s.init, "invalid temporary")
            self.locals[s.name] = tag
        elif isinstance(s, ast.Assignment):
            self.assign(s)
        elif isinstance(s, ast.For) and s.init:
            self.unroll(s)
        elif isinstance(s, ast.For):
            need(not s.cond and not s.next, "not an unconditional loop")
            start = self.new()
            self.mark(start, join=True)
            *body, tail = s.stmt.block_items
            for item in body:
                self.stmt(item)
            self.conditional(tail, after=start)
            self.emit("sjmp " + start)
        elif isinstance(s, ast.If):
            self.conditional(s)
        elif isinstance(s, ast.FuncCall):
            name = s.name.name
            need(name not in self.returns and not s.args, "expected one static caller")
            self.emit("ajmp " + name)
            self.returns[name] = self.new()
            self.mark(self.returns[name], join=True)
        elif isinstance(s, ast.Goto):
            self.emit("sjmp " + self.local(s.name))
        elif isinstance(s, ast.Label):
            self.mark(self.local(s.name), join=True)
            self.stmt(s.stmt)
        elif isinstance(s, ast.Return):
            need(not s.expr, "expected a void handler")
            # A separate early exit can be outside relative branch range.
            self.emit("ajmp " + (self.returns[self.fn] if self.shared_exit else self.end))
        else:
            raise ValueError(f"unsupported statement at {s.coord}")

    def compile(self):
        for index, function in enumerate(self.funcs):
            self.fn = function.decl.name
            self.out.functions.append((len(self.out.code), self.fn))
            self.mark(self.fn, join=True)
            self.locals = {}
            self.end = self.new()
            body = function.body.block_items
            # If the last path rejoins an earlier return, put the actual
            # continuation there instead of emitting an unreachable epilogue.
            self.shared_exit = isinstance(body[-1], ast.Goto)
            if self.shared_exit:
                exits = [s for s in body if isinstance(s, ast.Label)
                         and isinstance(s.stmt, ast.Return)]
                need(len(exits) == 1 and body[-1].name == exits[0].name,
                     "trailing jump must rejoin a return")
                self.end = self.local(body[-1].name)
            for item in body:
                self.stmt(item)
            if not self.shared_exit:
                self.mark(self.end)
            if index:
                need(self.fn in self.returns, "handler without a continuation")
                if not self.shared_exit:
                    self.emit("ajmp " + self.returns[self.fn])
            else:
                need(isinstance(body[-1], ast.For), "expected polling loop")
        return self.out.link()


def compile_aux(path=SOURCE):
    return Compiler(path.read_text(encoding="ascii")).compile()
