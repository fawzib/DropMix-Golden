"""Offline check of the recovery button, fault reads and reconnect state.
Run from the source checkout with the same arguments as pr03_irq.py.
No hardware discovery, writes or image output.
"""
import argparse
from itertools import product
from pathlib import Path
import tempfile
from unittest.mock import patch
import pr03_start
from pr03_lights import DISPLAY
from pr03_play import STACK, Y, require
from pr03_reboot import Machine, RestartSelection, clone, window
from pr03_start import BSS_WORDS, HCI, COMPLETE
from xap_objects import measure


def check(stock,elf,run,symbols,fixtures=None):
    source = Machine(stock,elf,run,symbols)
    source.setup_lamps(stock)
    updater = RestartSelection(stock,source)
    faults = (((0,1),(0,0)),((0,0),(0,1)),((1,0),(0,0)),((0,0),(1,0)),
              ((0,None),(0,0)),((0,0),(0,None)))
    count = manual = diagnosed = 0
    cases = list(product((0,1,2,3,4,0xffff),(0,1),(0,1),faults))
    cases.extend((reason,1,1,None) for reason in (0,1,4))
    for reason,first,second,diag in cases:
        test = clone(source)
        if diag is not None:
            test.diagnostic = diag
        test.stall = test.status_stall = 1
        test.start(reason,first,second)
        held = bool(first and second and reason in (0,1,4))
        m = test.mem
        require(m[symbols["recovery"]]==int(held) and m[symbols["reader_fault"]] and
                not m[symbols["extended"]] and test.registration==(281,test.services) and
                test.reads==([] if held else [0,1]), "manual and diagnostic decision")
        manual += int(held)
        diagnosed += int(not held)
        test.advertise()
        test.open_att()
        test.open_link()
        test.pair()
        require(test.down==second and not test.live_owner() and m[0x6de0]==4,
                "input level or connection changed")
        # A lost link can coincide with a released or re-pressed button.
        # Supply the changed level without assuming a physical edge handler.
        test.deliver(COMPLETE,0,HCI,0x08,0,0,0)
        require(m[0x6de0]==2,"timeout prevented readvertising")
        # On the three clean held starts keep it held through the update.
        test.down = not second if diag is not None else True
        test.open_att()
        test.open_link()
        test.pair()
        pending = window(test)
        for handle in DISPLAY:
            test.display(handle,bytes([0x10,0x0f])*10)
        for command in (0xa1,0xa3):
            test.request(command,4)
            test.expire()
        require(not test.live_owner() and m[0x6de0]==4 and not test.edges and
                not test.errors and not test.auxiliary and len(test.lamp_replies)==3 and
                not test.status_sent and not test.transfers and not test.reports and
                not m[0x6e12] and window(test)==pending,"quiet reconnect disturbed hardware")
        test.check_bounds()
        for storage,accepted in product((0,1),(False,True)):
            attempt = clone(test)
            updater.attempt(attempt,storage,accepted)
            require(window(attempt)==pending and not attempt.mem[0x6e12],
                    "quiet shutdown touched the port")
            count += 1
    require((manual,diagnosed,count)==(21,126,588),"missing button and fault combinations")
    print(manual,"manual priority decisions,",diagnosed,"diagnostic decisions,",count,
          "selection outcomes after a simulated timeout and reconnect.")
    print("147 starts, 441 display acknowledgments and 294 game requests. No reader or lamp submissions.")
    print("Application and fresh CPU supplied. No physical edges, loader or device.")
    next_boot(source,updater,symbols)


def next_boot(source,updater,symbols):
    count = 0
    for reason in (0,1,4):
        test = clone(source)
        test.start(reason,True,True)
        test.down = False
        test.advertise()
        test.open_att()
        test.open_link()
        test.pair()
        require(test.mem[symbols["recovery"]] and not test.transfers and
                not test.status_sent and not test.live_owner(),"release exited recovery")
        for storage in (0,1):
            # Selection refusal is a normal close with no reset request.
            closed = clone(test)
            updater.attempt(closed,storage,False)
            require(closed.mem[symbols["recovery"]],"close exited recovery")
            for following in (0,1,4):
                for result in ("normal","held","saved"):
                    # Supply an independent restart with the previous RAM.
                    # The loader, processor reset and physical input are external.
                    new = clone(source)
                    m = new.mem
                    m[0x658c:0x6e63] = closed.mem[0x658c:0x6e63]
                    m[new.bss:new.bss+BSS_WORDS] = closed.mem[new.bss:new.bss+BSS_WORDS]
                    require(m[symbols["recovery"]],"missing prior latch")
                    new.clears.clear()
                    new.entries.clear()
                    new.run(0x3bf6,0x3c0e)
                    new.run(0x3c22,0x3c26)
                    require(m[Y]==STACK-2,"startup entry changed")
                    m[Y] = STACK
                    if result=="saved":
                        new.diagnostic = ((0,1),(0,0))
                    new.start(following,result=="held",result=="held")
                    norm = result=="normal"
                    require(m[symbols["recovery"]]==int(result=="held") and
                            bool(m[symbols["reader_fault"]])!=norm and
                            new.registration==((316 if norm else 281),new.services) and
                            new.transfers==30*norm and new.status_sent==3*norm,"stale latch")
                    new.down = False
                    new.advertise()
                    new.open_att()
                    new.open_link()
                    new.pair()
                    require(bool(new.transfers)==norm and bool(new.status_sent)==norm and
                            not new.live_owner() and m[0x6de0]==4 and not new.errors,"link started a write")
                    count+=1
    require(count==54,"incomplete boot matrix")
    print(count,"supplied application restarts after normal close. 18 returned to normal, 18 manual and 18 diagnostic quiet starts.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, patch.object(pr03_start,"check_start",check):
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
