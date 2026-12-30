"""Re-enter the compiled application after a stalled PR03 transaction.

Simulation only. Supply a new CPU context and loaded program. Retain the
modeled peripheral window from each actual stall. This deliberately says
nothing about entering a bootloader or recovering a board that cannot boot.
"""
import argparse
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest.mock import patch

import pr03_start
from pr03_button import handoff
from pr03_lights import DISPLAY, LightRoute
from pr03_play import require, Y, STACK
from pr03_start import Combined, Shutdown, RadioPath, ScanModel
from pr03_selection import Choices
from xap_objects import measure


class RestartSelection(Shutdown,Choices):
    """Use the linked callbacks and the two native selection decisions."""
    def attempt(self,test,variant,accepted,*,busy=False):
        self.variant,self.fail,self.ops_seen = variant,None if accepted else "commit",[]
        handoff(test,self,accepted=accepted,busy=busy)
        require(self.ops_seen in (["setup","locate","format","current","setup","format","commit"],
                                  ["setup","format","current","setup","format","commit"])
                and self.mem[0x6d58]==int(accepted),
                "reset path skipped a current read or a selection decision")


class Machine(LightRoute,RadioPath,ScanModel,Combined):
    pass


def clone(machine):
    # Instruction tuples are immutable. Preserve independent RAM and
    # coverage for every restart, including the two update outcomes.
    return deepcopy(machine,{id(machine.ops):machine.ops.copy(),
                             id(machine.mem):machine.mem.copy()})


def stall(test, channel, index, action):
    test.visited.clear()
    test.stall = test.transfers+index if channel=="reader" else 0
    test.status_stall = test.status_sent+index if channel=="status" else 0
    try:
        action()
    except ValueError as error:
        require(str(error)=="game path exceeded its execution budget" and
                0x151b in test.visited and test.mem[0x6e12]==1 and not test.mem[test.done] and
                ((channel=="reader" and test.stall==test.transfers) or
                 (channel=="status" and test.status_stall==test.status_sent)),
                f"unexpected failure on {channel} operation {index}")
    else:
        raise ValueError(f"missing stall on {channel} operation {index}")


def window(test):
    return tuple(test.mem[0xe820:0xe840])+ (test.mem[0xf67f],)


def reboot(source,updater,old,reason,late,held=True,diagnostic=None):
    # The normal startup hook has run at construction. Reapply its
    # native BSS clear to a dirty copy of the actual interrupted state.
    test = clone(source)
    m,s = test.mem,test.symbol
    m[0x658c:0x6e63] = old.mem[0x658c:0x6e63]
    m[test.bss:test.bss+pr03_start.BSS_WORDS] = old.mem[test.bss:test.bss+pr03_start.BSS_WORDS]
    m[0xe820:0xe840] = old.mem[0xe820:0xe840]
    m[0xf67f] = old.mem[0xf67f]
    require(window(test)==window(old) and m[0x6e12]==1,"missing interrupted request")
    # Deliberately carry the last observed selector level across re-entry.
    # This is a stress input, not a prediction about the physical pins.
    test.active = old.active.copy()
    if late==1:
        m[test.done] = 1
    expected = window(test)
    test.clears.clear()
    test.entries.clear()
    test.run(0x3bf6,0x3c0e)
    test.run(0x3c22,0x3c26)
    require(m[Y]==STACK-2 and not m[0x6e12] and window(test)==expected,
            "unexpected early initialization")
    m[Y] = STACK
    if not diagnostic and not (held and reason in (0,1,4)):
        stall(test,"reader",1,lambda: test.start(reason,held,held))
        require(test.registration is None, "normal control unexpectedly registered")
        return
    test.stall = test.status_stall = 1
    if diagnostic:
        test.diagnostic = diagnostic
    test.start(reason,held,held)
    require(test.registration==(281,test.services) and m[s["reader_fault"]] and
            m[s["recovery"]]==int(diagnostic is None) and
            test.reads==([0,1] if diagnostic else []) and not test.edges and
            not m[s["extended"]],"quiet boot failed")
    require(window(test)==expected and test.active==old.active,"boot disturbed bus")
    if late==2:
        m[test.done] = 1
        expected = window(test)
    test.down = False
    test.advertise()
    test.open_att()
    test.open_link()
    test.pair()
    require(not test.live_owner() and not test.auxiliary and not test.errors and
            not test.status_calls and not test.transfers and not test.seen and
            test.active==old.active and window(test)==expected and not m[0x6e12], "peripheral disturbed on reconnect")
    # A phone can send its current light state immediately on reconnect.
    # Require an ATT acknowledgment for all three forms, then continue
    # straight to Settings with the interrupted request still intact.
    for i,handle in enumerate(DISPLAY):
        test.display(handle,bytes([0x10,0x0f])*10)
        require(test.lamp_replies[-1]==(handle,i) and test.status_calls==i+1 and
                not test.status_sent and not test.transfers and test.active==old.active and
                not m[0x6e12] and window(test)==expected,"display disturbed recovery")
    test.check_bounds()
    for variant in (0,1):
        for accepted in (False,True):
            attempt = clone(test)
            updater.attempt(attempt,variant,accepted)
            require(window(attempt)==expected and not attempt.mem[0x6e12],
                    "shutdown changed peripheral")


def check_restart(stock,elf,run,symbols,fixtures=None):
    source = Machine(stock,elf,run,symbols)
    source.setup_lamps(stock)
    updater = RestartSelection(stock,source)
    link = clone(source)
    link.start(0,False,False)
    link.advertise()
    link.open_att()
    play = clone(link)
    play.open_link()
    play.pair()
    play.silent = True
    count = controls = 0

    def exercise(old,first):
        nonlocal count,controls
        for reason in (0,1,4):  # A05 cold/warm power-up and warm reset
            for late in range(3):
                reboot(source,updater,old,reason,late)
                count += 1
        for fault in (((0,1),(0,0)),((0,0),(0,1))):
            reboot(source,updater,old,4,1,held=False,diagnostic=fault)
            count += 1
        if first:
            reboot(source,updater,old,0,0,held=False)
            reboot(source,updater,old,4,0,held=False)
            controls += 2

    for base,reader,status in ((source,30,3),(link,30,2)):
        for channel,n in (("reader",reader),("status",status)):
            for index in range(1,n+1):
                old = clone(base)
                start = old.open_link if base is link else lambda: old.start(0,False,False)
                stall(old,channel,index,start)
                exercise(old,index==1)
    for slot,pin in enumerate(play.pins):
        for index in range(1,23):
            old = clone(play)
            old.request(0xa3,1<<(4-slot))
            stall(old,"reader",index,old.expire)
            require(old.active=={pin} and not old.reports,"wrong stalled antenna")
            exercise(old,index==1)
    for handle,header in DISPLAY.items():
        old = clone(play)
        stall(old,"status",1,lambda: old.display(handle,bytes([0x10,0x0f])*10))
        require(old.mem[old.tx]==header and old.lamp_replies[-1][0]==handle,
                "expected accepted display before a missing completion")
        exercise(old,True)
    require((count,controls)==(1958,24),"incomplete restart coverage")
    print("178 stalled requests, 1602 manual and 356 diagnostic restarts, 24 controls.")
    print("5874 app light requests acknowledged after reconnect with the pending port intact.")
    print("7832 current reads and selection decisions. Both storage branches and outcomes per restart.")
    print("Storage results simulated. No loader ran.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, patch.object(pr03_start,"check_start",check_restart):
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
