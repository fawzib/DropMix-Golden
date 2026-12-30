"""Check reusing PR03's ten former timer slots in an optional volatile test.

The normal layout is unchanged. No firmware file, installer or device I/O.
Check direct references and observe loads and stores in the executed code.
Unobserved branches, hardware, ROM and SDK internals remain unknown.
"""
import argparse
from pathlib import Path
import struct
import tempfile
from unittest.mock import patch

import pr03_start as boot
from pr03_play import AH, AL, X, Y, Replay, instructions, require
from pr03_reboot import check_restart
from pr03_start import TIMER_BASE, CONTEXT, FIRST, OLD_WORDS
from xap_objects import measure


def inspect_references(app):
    # A two-word relative call happens to have the same operand as the
    # timer address. Prove that it targets the library clear routine.
    hits = []
    for offset in range(0,len(app.raw)-2,2):
        high,prefix,low = struct.unpack_from(">bBb",app.raw,offset)
        if not prefix and TIMER_BASE<=((high*256+low)&0xffff)<CONTEXT:
            pc = app.base+offset//2
            hits.append((pc,instructions(app.raw,app.base,[(pc,pc+2)])[pc]))
    # The separate uncompressed test uses 7,392 loaded words, 337
    # runtime words and a one-word alignment gap in 7,981 available.
    require([pc for pc,_ in hits]==[0x583,0x2774] and
            hits[0][1][1:4]==(0x10,AH,TIMER_BASE) and
            hits[1][1][1]==0x9c and hits[1][1][4]==0x8d0d and
            app.ops[0x583][3]==app.pool and app.ops[0x582][3]==11 and
            app.margin==7981-7392-337-1, "old timer allocation is still referenced or layout changed")


class Accesses:
    """Observe effective addresses before execution, including X/Y indexing."""

    def __init__(self,app,observed):
        self.app,self.observed,self.trace = app,observed,app.visited

    def __contains__(self,pc):
        return pc in self.trace

    def add(self,pc):
        self.trace.add(pc)
        _,op,_,offset,_,high = self.app.ops[pc]
        mem = self.app.mem
        if op==9 and high==-3:
            self.check(pc,mem[X],mem[AL])
            self.check(pc,mem[AH],mem[AL])
        elif op&3 and op not in (9,0xb,0xf,0xe2,0xe3):
            mode = op&3
            base = mem[X] if mode==2 else mem[Y] if mode==3 else 0
            self.check(pc,(base+offset)&0xffff,1)

    def check(self,pc,address,size):
        if size and address<CONTEXT and address+size>TIMER_BASE:
            require(pc>=FIRST-0x2000, f"native instruction {pc:#x} touched the former timer pool")
            self.observed.add("previous" if address<TIMER_BASE+18 else "game")


def check(stock,elf,run,symbols,fixtures=None):
    require(not fixtures,"use the short replay for workspace diagnostics")
    observed = set()
    execute,bind = Replay.run,boot.Combined.bind

    def audit(app,pc,until=None,*,budget=None):
        if isinstance(app.visited,Accesses):
            return execute(app,pc,until,budget=budget)
        saved = app.visited
        app.visited = Accesses(app,observed)
        try:
            return execute(app,pc,until,budget=budget)
        finally:
            app.visited = saved

    def inspect(app,folder,link_tool):
        bind(app,folder,link_tool)
        inspect_references(app)
        # A computed native read at either edge must fail the audit.
        for offset in (0,CONTEXT-TIMER_BASE-1):
            class Probe:
                visited = set()
                mem = {X:TIMER_BASE}
                ops = {10:(11,0x16,AL,offset,0,0)}
            try:
                Accesses(Probe(),observed).add(10)
            except ValueError as exc:
                require("former timer pool" in str(exc),"unexpected audit failure")
            else:
                raise ValueError("indexed access was not detected")

    with patch.object(Replay,"run",audit),patch.object(boot.Combined,"bind",inspect):
        original_check(stock,elf,run,symbols)
        require(observed=={"previous","game"},"workspace areas were not exercised")
        check_restart(stock,elf,run,symbols)
    print("Reused 18 antenna and 18 scan words in the separate test link.")
    print("No observed stock instruction accessed either buffer. Opaque services remain untested.")


original_check = boot.check_start


def experiment():
    # Only the simulated layout is changed. The application zeroes this
    # entire low region before calling the reset handler on both paths.
    section = " .workspace 0x6598 (NOLOAD) : { *(.bss.previous) *(.bss.game) }\n"
    marker = " .catalog 0x6e63"
    require(boot.SCRIPT.count(marker)==1,"unexpected reference layout")
    return patch.multiple(boot,SCRIPT=boot.SCRIPT.replace(marker,section+marker),
                          BSS_WORDS=boot.BSS_WORDS-OLD_WORDS,check_start=check)


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder,experiment():
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
