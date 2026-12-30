"""Replay the stock PR03 status-buffer mapping, without board or radio access.

The only inputs are a verified Settings asset and synthetic accepted lists.
Observe what reaches the submission routine. Light output and channel order
are not modeled.
"""
from copy import deepcopy
from pathlib import Path
import struct
import sys

from pr03_button import ButtonReplay
from pr03_update import ROUTE, EVENT, REPLY, CID, ACCESS, WRITE
from pr03_play import check_pr03
from pr03_play import instructions, AH, AL, Y, STACK, require
from pr03_antenna import BUFFER, WORDS, START

STATUS, WALK, STEP, COUNT = 0x2714, 0x2c1d, 0x2c2d, 0x2f4b
BUSY, HEADER, LENGTH = 0x6e12, 0x1480, 0xe820
DISPLAY = {42:HEADER,44:0x1481,46:0x1487}


def paired(mask, word):
    row = tuple(word if mask>>i & 1 else 0 for i in range(5))
    return (HEADER,) + row*2


class StatusRequest:
    """Check the compiled writer output as it crosses the native port."""
    def __init__(self,app):
        m,s = app.mem,app.symbol
        slot,color,level = m[AL],m[AH],m[m[Y]]
        require(slot==app.slot and 0<=color<6 and level<=255 and
                m[m[Y]+1]==level//2 and app.firing and not m[s["reader_fault"]],
                "wrong slot, level or writer state")
        self.cue = color,level
        self.failure = app.lamp_fault
        self.steps = []
        # Candidate RGB order. Compare to native packing, without modeling optics.
        n = level//16
        rgb = (0,n,n*256+(n//2)*16,n*257,n*16,n*256)[color]
        self.expected = paired(1<<slot,((rgb&255)<<8)|(rgb>>8))
        if self.failure in ("busy","stale"):
            m[BUSY if self.failure=="busy" else s["pr03_done"]] = 1
        self.before = self.mailbox(app)

    @staticmethod
    def mailbox(app):
        m = app.mem
        return (m[BUSY],*m[0xe820:0xe840])

    @staticmethod
    def port(app):
        # The preparation pair deliberately changes the control word.
        # Outside a new transaction it must stay untouched too.
        return (*StatusRequest.mailbox(app),app.mem[0xf67f])

    def owns(self,app):
        self.steps.append("lease")
        n = self.steps.count("lease")
        allowed = self.failure!=f"loss{n}"
        if "port_state" in app.symbol:
            if not allowed:
                app.mem[app.symbol["port_state"]] = 2
            app.run(app.symbol["golden_pr03_owns"])
            require(app.mem[AL]==int(allowed), "wrong lamp ownership")
        else:
            app.mem[AL] = int(allowed)

    def call(self,app,target):
        m,s = app.mem,app.symbol
        if target in (s["pr03_io_low"],s["pr03_io_high"]):
            high = target==s["pr03_io_high"]
            require(self.steps==(["lease","low"] if high else ["lease"]) and
                    self.mailbox(app)==self.before and not m[BUSY] and not m[s["pr03_done"]],
                    "light prepared on an occupied port")
            app.run(target)
            require(m[0xf67f]==int(high) and self.mailbox(app)==self.before,"control changed payload")
            self.steps.append("high" if high else "low")
            if high and self.failure=="late":
                m[s["pr03_done"]] = 1
                self.before = self.mailbox(app)
        elif target in (s["shared_io"],s["pr03_submit"]):
            app.run(target)
        elif target==START:
            p = s["pr03_tx"]
            require(self.steps==["lease","low","high","lease"] and m[BUSY]==1 and
                    not m[s["pr03_done"]] and m[LENGTH]==22 and m[p+11]==0x1111 and
                    tuple(m[p:p+11])==self.expected,"unexpected packed lamp request")
            self.steps.append("submit")
            app.light_packets.append(self.expected)
            m[s["pr03_done"]] = {"timeout":0,"malformed":2}.get(self.failure,1)
            self.before = self.mailbox(app)
        else:
            return False
        return True

    def finish(self,app):
        m,s = app.mem,app.symbol
        if self.failure:
            require(m[s["reader_fault"]] and not m[s["owner_bound"]] and
                    self.before==self.mailbox(app),"fault did not isolate shared bus")
        else:
            require(self.steps==["lease","low","high","lease","submit","lease"] and
                    not m[BUSY] and not m[s["pr03_done"]],"lamp completion missing")
            app.lights.append(self.cue)


class LightRoute:
    """Run the three original display writes through the game GATT dispatcher."""

    def setup_lamps(self,stock):
        regions=((0x836,0x898),(0xe98,0xea3),(0xf96,0xfa4),(0x1e64,0x1e67),
                 (0x1f3f,0x2038),(0x6ab,0x6d7))
        self.ops.update(instructions(self.raw,self.base,regions))
        self.leaf_returns.add(0x1e66)
        self.lamp_replies = []
        def table(r,data):
            self.mem[0x64fb:0x650b] = struct.unpack_from(">16H",data,2*(0x64fb-r.start))
        check_pr03.verify(stock,constants=table)

    def call(self,target):
        m = self.mem
        if target in (ROUTE,0xe98,0xf96,0x1f3f,0x1e64,0x6ab):
            self.run(target)
        elif target==REPLY and m[AH] in (42,44,46):
            require(m[AL]==CID and m[m[Y]:m[Y]+3]==[0,0,0],"unexpected light reply")
            self.lamp_replies.append((m[AH],self.status_calls))
            m[AL] = 0
        else:
            super().call(target)

    def display(self,handle,data):
        require(len(data)==20,"unexpected display test length")
        self.mem[EVENT+16:EVENT+36] = data
        self.status_header = DISPLAY[handle]
        try:
            self.deliver(ACCESS,CID,handle,WRITE,0,len(data),EVENT+16)
        finally:
            self.status_header = HEADER


def check_display(template,blocked,negative=False):
    packet = bytes([0x10,0x0f])*10
    for handle,header in DISPLAY.items():
        case = deepcopy(template)
        replied,called,sent = len(case.lamp_replies),case.status_calls,case.status_sent
        case.visited.clear()
        if blocked:
            case.status_stall = sent+1
            # Direct writes must leave even an occupied port alone.
            if handle==44:
                case.mem[BUSY] = 1
            if handle==46:
                case.mem[case.done] = 1
        before = StatusRequest.port(case)
        case.display(handle,packet)
        require(case.lamp_replies[replied:]==[(handle,called)] and
                case.status_calls==called+1 and case.status_sent==sent+int(not blocked) and
                case.symbol["golden_pr03_status_send"] in case.visited,
                "native display did not reach the correct guard after replying")
        if blocked:
            require(StatusRequest.port(case)==before and 0x13f2 not in case.visited,
                    "suppressed display touched the port")
        else:
            require(case.status[-1]==(header,)+(0x0f10,)*10 and
                    0x13f2 in case.visited,"game light payload changed")
        case.check_bounds()
    if negative:
        hang = deepcopy(template)
        hang.ops.update(instructions(hang.raw,hang.base,[(0x26e4,0x26e6)]))
        hang.status_stall = hang.status_sent+1
        hang.visited.clear()
        try:
            hang.display(42,packet)
        except ValueError as exc:
            require("execution budget" in str(exc) and hang.mem[BUSY]==1 and
                    0x151b in hang.visited and hang.lamp_replies[-1][0]==42,
                    "unexpected direct display failure")
        else:
            raise ValueError("unprotected display returned without completion")


def check(apk):
    base = ButtonReplay(apk)
    base.ops.update(instructions(base.raw,base.base,[(COUNT,0x2ff5)]))
    base.power_on(0,False,False)
    trial = deepcopy(base)
    trial.mem[BUFFER+WORDS] = 0xabba
    for threshold in (1,2):
        for mask in range(32):
            trial.scanned.clear()
            trial.cards = [[bytes([0xaa,0,0,22,i,j,3,4,5,6])
                            for j in range(threshold-1+(mask>>i & 1))] for i in range(5)]
            trial.mem[AL],trial.mem[AH],trial.mem[0x40a] = 0x400,threshold,BUFFER
            before = trial.status_sent
            trial.run(COUNT)
            require(trial.scanned==[4,3,2,1,0] and not trial.active and
                    trial.mem[Y]==STACK and trial.mem[BUFFER+WORDS]==0xabba,
                    "unexpected scan order, selector or buffer bounds")
            require(trial.status_sent==before+2 and
                    trial.status[-2:]==[paired(0,0),paired(mask,0xf000)] and
                    not trial.mem[BUSY] and not trial.mem[trial.done],
                    f"status mismatch for count {threshold} mask {mask}")
    print("All 32 slot masks matched paired outputs at both count thresholds.")
    trial = deepcopy(base)
    for index in range(5):
        trial.run(STEP if index else WALK)
        require(trial.status[-1]==paired(1<<index,0xff0f),"unexpected light step")
    for index in range(1,11):
        for value in (0,0xf,0xf0,0xf00,0xabc,0xfff):
            trial.mem[AL],trial.mem[AH] = index,value
            sent = trial.status_sent
            trial.run(STATUS)
            expected = list(paired(0,0))
            expected[index] = ((value&255)<<8) | (value>>8)
            require(trial.status_sent==sent+1 and trial.status[-1]==tuple(expected)
                    and trial.mem[Y]==STACK and not trial.mem[BUSY] and not trial.mem[trial.done],
                    "single channel mapping changed")
    print("Five steps and 60 single-output packing cases matched native submissions.")
    for busy in (True,False):
        trial = deepcopy(base)
        trial.mem[BUSY] = int(busy)
        trial.status_stall = trial.status_sent+1
        trial.visited.clear()
        trial.mem[AL],trial.mem[AH] = 2,0xabc
        try:
            trial.run(STATUS)
        except ValueError as e:
            require(not busy and str(e)=="game path exceeded its execution budget" and
                    0x151b in trial.visited and trial.mem[BUSY]==1 and not trial.mem[trial.done]
                    and trial.status_sent==trial.status_stall,"unexpected light failure")
        else:
            require(busy and trial.status_sent==base.status_sent and trial.mem[BUSY]==1 and
                    trial.mem[LENGTH]==base.mem[LENGTH] and
                    trial.mem[trial.tx:trial.tx+12]==base.mem[base.tx:base.tx+12],
                    "busy request disturbed")
    print("Busy submission preserved. Missing completion stalled PR03 at the shared wait.")


if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("usage: pr03_lights.py path/to/DropMix-Golden.apk")
    check(Path(sys.argv[1]))
