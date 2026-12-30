"""Exercise the writer's native PR03 slot selector and settling delay.

Only the Settings code and compiled callbacks run. PIOs, ownership,
the five-slot inventory and the reader and tag responses are simulated.
"""
import argparse
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest.mock import patch

import pr03_start
from pr03_antenna import DELAY
from pr03_play import AL, require
from pr03_radio import (CAPABILITY, OFF, OWNS, RELEASE, RadioPath, RegisterModel,
                        bind_radio, check_pending, mailbox)
from pr03_reboot import Machine
from pr03_start import EXCLUSIVE, Shutdown
from pr03_writer import INVENTORY, TimerModel, sticker
from xap_objects import measure


class Lease(RegisterModel):
    # The five-slot permission callback still reports the original field.
    # Only the independent radio reply changes at the specified checkpoint.
    probes = 0
    mismatch = None
    stopped = False

    def exchange(self,app):
        require(not self.stopped,"another frame after a mismatched target")
        op = self.fifo[1]
        reply = super().exchange(app)
        if op==1:
            self.probes += 1
        if self.mismatch and self.probes==self.mismatch[0] and op==self.mismatch[1]:
            self.stopped = True
            self.frozen = (app.storage.copy(),app.writes.copy())
            index = self.mismatch[2]
            if index is None:
                return reply[:-1]
            reply[index] ^= 1
        return reply

    def indirect(self,app,target):
        if self.failure=="loss" and self.lines:
            # After loss of physical ownership the application must leave
            # both bus and PIOs alone. Isolation is now up to the platform.
            if target==OWNS:
                if self.preserved is None:
                    self.preserved = mailbox(app)
                app.mem[AL] = 0
                return True
            if target==RELEASE:
                require(app.mem[AL]==0 and self.preserved==mailbox(app) and
                        self.lines=={app.pins[app.slot]} and self.loads==self.prior_loads,
                        "activity after selector lease loss")
                self.releases.append(0)
                return True
        return super().indirect(app,target)


class Writer(RadioPath,TimerModel,Shutdown):
    def call(self,target):
        super().call(target)
        if target==DELAY and self.device.failure=="delay":
            self.device.us = (self.now+350)*1000


def check(stock,elf,run,symbols,fixtures=None):
    source = Machine(stock,elf,run,symbols)
    source.setup_lamps(stock)
    source.start(0,False,False)
    source.mem[source.platform+2],source.mem[source.platform+6] = INVENTORY,EXCLUSIVE
    bind_radio(source)
    source.advertise()
    source.open_att()
    source.open_link()
    source.pair()
    require(source.live_owner() and source.pins==tuple(range(21,26)), "unverified selector table")

    def place(card,slot):
        w = Writer(stock,source)
        w.device = Lease()
        w.aux = source.aux
        w.begin(source,card,slot)
        w.storage = CAPABILITY+[3,0,0xfe]+[0]*45
        require(w.tick()==1 and not w.device.routes and not w.device.starts,
                "field selected before a tag was reported")
        w.present = True
        return w

    def confirm(w):
        require(w.tick()==2 and w.block_reads==13 and not w.writes,"preview failed")
        w.command([1,3,0,0,0,1,0,0,1])
        require(w.tick()==3 and w.tick(True)==3 and w.tick(False,60)==4 and
                not w.writes and not w.device.lines,"unexpected button behavior")

    def refused(test,probe,op,index,prior,reason):
        d = test.device
        before = test.writes.copy()
        d.mismatch = probe,op,index
        require(len(before)==prior and test.tick()==7 and d.stopped and
                d.frozen==(test.storage,before) and test.writes==before and
                test.mem[symbols["state"]+1]==reason and d.releases[-1]==1 and
                d.antenna==OFF and not d.lines,"live target mismatch reached the tag")
        after = d.frames
        require(test.tick(delta=1200)==7 and d.frames==after and not d.lines,
                "mismatched target returned to play or reentered the field")
        test.command([1,4,0,0,0,1,0,0,0])
        require(test.tick(delta=1200)==0 and d.frames==after and not d.lines and
                test.actions[-1]==("exclusive",0),"automatic retry or retained slot")

    # A different sticker at placement, followed by defects only after
    # confirmation. Short FIFO, changed UID, changed DSFID and geometry
    # must each prevent the next write or a successful verification.
    refused(place(22,2),1,1,2,0,2)
    prepared = place(22,2)
    confirm(prepared)
    refused(deepcopy(prepared),3,0x2b,10,0,2)
    refused(deepcopy(prepared),4,1,2,0,3)
    refused(deepcopy(prepared),4,0x2b,12,0,3)
    require(prepared.tick()==4 and prepared.writes==[1],"missing invalidation")
    refused(deepcopy(prepared),5,0x2b,None,1,3)
    for _ in range(11):
        require(prepared.tick()==4,"premature publication")
    require(prepared.writes==list(range(1,13)) and not prepared.storage[5],
            "missing body before publication")
    refused(deepcopy(prepared),18,0x2b,13,12,3)
    require(prepared.tick()==5,"missing publication")
    refused(prepared,19,0x2b,2,13,3)
    print("Seven register-level tag changes blocked access or verification with no retry.")

    for failure in ("active","loss","delay"):
        test = place(22,2)
        confirm(test)
        d = test.device
        original = test.storage.copy()
        before = len(d.routes),d.frames,len(test.light_packets)
        d.failure = failure
        if failure=="active":
            d.antenna[0] |= 8
        if failure=="loss":
            d.prior_loads = d.loads
        require(test.tick()==(7 if failure=='delay' else 6) and not test.writes and test.storage==original and d.frames==before[1],
                "unsafe selector reached tag "+failure)
        require(len(d.routes)-before[0]=={"active":0,"loss":1,"delay":2}[failure],
                "wrong selection or release "+failure)
        if failure=="delay":
            require(d.releases[-1]==1 and not d.lines and d.antenna==OFF and
                    not test.mem[symbols["reader_fault"]],"late field not safely restored")
        else:
            require(len(test.light_packets)==before[2],"indicator used isolated port")
            if failure=="active":
                d.preserved = mailbox(test)
            check_pending(stock,source,Shutdown,test)
        print(failure,"stopped before first write",flush=True)

    for slot,card in enumerate((22,189,210,315,362)):
        w = place(card,slot)
        confirm(w)
        for _ in range(13):
            if w.tick()==5:
                break
        require(w.phase()==5 and w.tick()==6 and w.mem[symbols["state"]+1]==4 and
                w.tick(delta=1200)==0 and w.actions[-1]==("exclusive",0) and
                w.writes==[1,*range(2,13),1] and w.storage==CAPABILITY+sticker(card)[4:],
                "write or verify failed")
        d = w.device
        low = [(p,0) for p in source.pins]
        high = low+[(21+slot,1)]
        require(d.releases==[1]*16 and d.routes==[high,low]*16 and d.antenna==OFF and
                not d.lines and d.frames==129 and d.probes==19 and w.light_packets,"field did not return to idle")
        # A separate game context selects the slot via the reversed wire
        # coordinate. It must retain control throughout the sticker read.
        game = deepcopy(source)
        game.device = RegisterModel(game=True)
        game.scan_sticker(w.storage,slot,card)
        require(game.device.frames==16 and not game.device.routes and
                game.device.releases==[1],"game handed its selector to the writer")
        print("slot",slot,"PIO",21+slot,"report position",4-slot,"print",card,
              "preview, button, write, verify, fresh play passed",flush=True)
    print("80 writer intervals, 65 block writes, 5 native scans. Four simulated updater outcomes.")
    print("No physical measurements or board operations.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, patch.object(pr03_start,"check_start",check):
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
