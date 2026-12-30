"""Measure deadline behavior of the direct PR03 register path.

Each two-byte request advances a synthetic clock. A separate cost covers
the modeled tag exchange. These numbers are scenarios, never C3410 speed
measurements. The application, compiler and reader use the mapped build.
"""
import argparse
from copy import deepcopy
from pathlib import Path
import tempfile
from unittest.mock import patch

import pr03_start
from pr03_play import AL, require
from pr03_radio import CAPABILITY, EPC, OFF, OWNS, RadioPath, RegisterModel, bind_radio
from pr03_start import Combined, EXCLUSIVE, Shutdown
from pr03_writer import TimerModel
from xap_objects import measure


class ClockedRadio(RegisterModel):
    def __init__(self):
        super().__init__()
        self.us = 9000
        self.cost = 50
        self.tag_us = 8000
        self.pause = None
        self.sent = []
        self.late_reply = False
        self.lost = False
        self.cleanup_checks = 0

    def indirect(self,app,target):
        if self.lost and target==OWNS and not app.mem[app.symbol["writer"]]:
            # Losing the client revokes write authority. The slot must stay
            # exclusive until the borrowed reader has been returned.
            changes = [a for a in app.actions if isinstance(a,tuple) and a[0]=="exclusive"]
            require(app.firing and app.present and changes and changes[-1]==("exclusive",1)
                    and not app.mem[app.symbol["enabled"]] and not app.writes
                    and app.mem[app.symbol["pr03_game_state"]]==6,
                    "lost antenna lease before cleanup")
            self.cleanup_checks += 1
            app.mem[AL] = 1
            return True
        return super().indirect(app,target)

    def exchange(self,app):
        self.sent.append((self.us,self.fifo[1]))
        reply = super().exchange(app)
        self.us += self.tag_us + (80000 if self.late_reply and self.sent[-1][1]==0x21 else 0)
        return reply

    def start(self,app):
        super().start(app)
        self.us += self.cost
        if self.pause and self.mode==0 and len(self.checks)==self.pause[1] and self.frames==self.pause[0]:
            if self.pause[2]=="link":
                # The real connection no longer has a connected game state,
                # even if the close callback is still waiting to run.
                cell = app.symbol["pr03_game_state"]
                require(app.mem[cell]==4,"already disconnected")
                self.lost = True
                app.mem[cell] = 6
            else:
                self.us += self.pause[2]
            self.pause = None


class Writer(RadioPath,TimerModel,Shutdown):
    def tick(self,down=False,delta=20):
        # The next expiration is relative to the *end* of the previous
        # transaction. Advance the controller and microsecond clock together.
        self.now = self.device.us//1000
        self.device.us += delta*1000
        return super().tick(down,delta)


def restored(test):
    d = test.device
    require(d.releases[-1]==1 and d.modem==EPC and d.antenna==OFF and
            d.mode==7 and not d.fifo and not d.in_register and not test.mem[test.symbol["reader_fault"]],
            "missed deadline left the reader active")


def check(stock,elf,run,symbols,fixtures=None):
    source = Combined(stock,elf,run,symbols)
    source.start(0,False,False)
    source.mem[source.platform+2],source.mem[source.platform+6] = 0x7101,EXCLUSIVE
    bind_radio(source)
    source.advertise()
    source.open_att()
    source.open_link()
    source.pair()
    require(source.live_owner(), "missing game link")
    base = Writer(stock,source)
    base.device = ClockedRadio()
    base.aux = source.aux
    base.begin(source,22,2)
    base.storage = CAPABILITY+[3,0,0xfe]+[0]*45
    base.present = True
    require(base.tick()==2 and base.block_reads==13 and not base.writes,
            "clocked preview failed")
    restored(base)
    base.command([1,3,0,0,0,1,0,0,1])
    require(base.tick()==3 and base.tick(True)==3 and base.tick(False,60)==4 and
            not base.writes, "failed to enter the write step")
    restored(base)
    check_target = [1,0x2b]
    recheck = check_target+[0x20]*13+check_target
    for cost,scenario in ((50,"normal"),(50,"early"),(50,"before"),(50,"link"),
                          (50,"after"),(200,"series"),(250,"series")):
        writer = deepcopy(base)
        d = writer.device
        d.cost = cost
        start,frames,transfers = d.us+20000,d.frames,d.starts
        d.late_reply = scenario=="after"
        if scenario in ("early","before","link"):
            # Pause after the first or last modem read of the first write.
            # Both pairs of target checks and 13 snapshot reads precede this point.
            d.pause = (frames+len(recheck),23 if scenario=="before" else 1,
                       "link" if scenario=="link" else 80000)
        phase = writer.tick()
        sent = d.sent[frames:]
        restored(writer)
        require(not d.pause,"missed modem delay")
        print(scenario,cost,"us per transfer,",d.starts-transfers,
              "transfers,",len(sent),"frames,",d.us-start,"us with cleanup,",writer.writes,flush=True)
        if scenario in ("early","before","link"):
            final_reads = (len(d.protocol_trace)-len(base.device.protocol_trace))//2 - len(recheck)*23
            require(final_reads==(23 if scenario=="before" else 1),
                    f"continued checking the modem after timeout or disconnect ({final_reads} reads)")
        if scenario=="link":
            require(d.lost and d.cleanup_checks>0 and not writer.mem[writer.symbol["enabled"]]
                    and not writer.mem[writer.symbol["writer"]],"lost client retained write access")
        if scenario=="normal":
            require(phase==4 and writer.writes==[1] and
                    [op for _,op in sent]==recheck+[0x21] and
                    sent[-1][0]-start<350000, "valid first write missed its budget")
            continue
        if scenario=="after":
            require(phase==7 and writer.writes==[1] and
                    writer.mem[writer.symbol["state"]+1]==3 and
                    [op for _,op in sent]==recheck+[0x21],
                    "lost reply after staging must report unverified")
        else:
            require(phase==(6 if scenario=='link' else 7) and not writer.writes and writer.storage==base.storage,
                    "late transaction reached the tag")
            require([op for _,op in sent]==recheck[:len(sent)] and
                    len(sent)=={50:17,200:13,250:11}[cost],
                    "unexpected number of snapshot reads")
        if scenario!="link":
            require(writer.tick(delta=1200)==7 and d.frames==frames+len(sent),
                    "late frame retried or left failure mode without a command")
            writer.command([1,4,0,0,0,1,0,0,0])
        require(writer.tick(delta=1200)==0 and d.frames==frames+len(sent) and
                writer.actions[-1]==("exclusive",0),"timeout retried or retained the writer")
    print("Synthetic timing only. No hardware execution or tag access.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, patch.object(pr03_start,"check_start",check):
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
