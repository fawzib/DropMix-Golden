"""Re-enter PR03 with RAM from the compiled sticker writer at the instant of a bus request.

Runs exclusively on the local instruction simulator. The new CPU context is
supplied. The selector and tag are modeled. No loader or hardware is contacted.
"""
import argparse
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

import pr03_start
from pr03_bus import ReaderIO, START
from pr03_play import AH, AL, Y, instructions, require
from pr03_radio import CAPABILITY, RegisterModel, RadioPath, bind_radio, mailbox
from pr03_reboot import Machine, RestartSelection, clone, reboot
from pr03_start import EXCLUSIVE, NATIVE, Shutdown
from pr03_writer import INVENTORY, TimerModel, sticker
from xap_objects import measure


class PendingReply(Exception):
    """Stop the negative control at a submission with an old completion."""


class AuxiliaryBoot(ReaderIO):
    """Use the actual PR03 auxiliary startup on a copy of shared RAM."""

    def __init__(self,program,mem):
        self.seed = b"".join(word.to_bytes(2,"little") for word in mem[0xe820:0xe840])
        super().__init__(program,0)
        expected = bytearray(self.seed)
        expected[0:2] = expected[6:8] = bytes(2)
        require(self.data[0x40:0x80]==expected,"unexpected shared RAM initialization")
        mem[0xe820:0xe840] = struct.unpack('<32H',self.data[0x40:0x80])

    def run(self,until):
        require(until==0x4c and self.pc==0,"auxiliary startup only")
        self.data[0x40:0x80] = self.seed
        super().run(until)


class ControlMachine(Machine):
    # The scheduler and ROM startup timing are unknown. Compare the
    # ordinary negative controls with and without auxiliary startup
    # completing by the time of the first request. Quiet starts must
    # never call this routine, in either schedule.
    delayed = False

    preparing_bus = False

    def load_bus(self):
        spans = [(0x138e,0x13f2),(0x3c37,0x3c43),(0x3c95,0x3cd3)]
        self.ops.update(instructions(self.raw,self.base,spans))
        self.leaf_returns.add(0x3c42)
        pos = (0x1d9-self.base)*2
        self.mem[0x21d9:0x22e5] = struct.unpack_from(">268H",self.raw,pos)
        require(self.mem[0x21d9]==534,"unexpected auxiliary size")

    def copy_struct(self,src,dst,count):
        if not self.preparing_bus:
            return super().copy_struct(src,dst,count)
        require((src,dst,count)==(0x21da,0xe000,267) and not self.loaded,
                "unexpected auxiliary transfer")
        self.mem[dst:dst+count] = self.mem[src:src+count]
        self.loaded = True

    def call(self,target):
        if target==NATIVE["bus_init"]:
            m = self.mem
            self.auxiliary.append(target)
            self.preparing_bus,self.loaded = True,False
            self.rom_setup = []
            self.run(target)
            self.preparing_bus = False
            program = struct.pack("<267H",*m[0xe000:0xe10b])
            require(self.loaded and program==self.aux and m[AL]==1 and m[0xf67f]==1 and
                    m[0xe820]==0 and m[0xe824]==2 and self.rom_setup==[
                    (0xf60c,256,0,3),(0xf60c,0,8,3),(0xf60c,0,1,3),
                    (0xf667,416,9,16),(0xe4be,6,1,0x3c43)],"unexpected bus setup")
            if not self.delayed:
                AuxiliaryBoot(program,m)
            return
        if self.preparing_bus:
            if target in (NATIVE["io_low"],NATIVE["io_high"],0x138e,0x3c37,0x3c95):
                self.run(target)
                return
            require(target in (0xf60c,0xf667,0xe4be),"unknown bus setup call")
            m = self.mem
            self.rom_setup.append((target,m[AL],m[AH],m[m[Y]]))
            m[AL] = 0
            return
        if target==START and self.mem[self.done]:
            require(self.mem[self.done]==1 and self.mem[0x6e12]==1 and self.stall==1
                    and self.delayed and not self.transfers and not self.status_sent and self.registration is None,
                    "new request while an old completion was outstanding")
            # The unmodified stock routine reached the auxiliary processor
            # with an old reply. No evidence identifies the physical outcome.
            raise PendingReply
        super().call(target)


class Checkpoints(RegisterModel):
    def __init__(self,pin,write_count):
        super().__init__()
        self.write_count = write_count
        self.pin = pin
        self.cuts = {}

    def save(self,app,name,done):
        require(name not in self.cuts and app.firing and app.present and
                app.mem[app.symbol["in_tick"]] and app.mem[app.symbol["writer"]] and
                mailbox(app)[:2]==(1,done),"wrong checkpoint "+name)
        # Each snapshot is independent. Nothing from later transactions,
        # including the successful control, may repair a stopped branch.
        require(self.lines==(set() if name=="opening" else {self.pin}),"unexpected retained slot")
        self.cuts[name] = SimpleNamespace(mem=app.mem.copy(),active=self.lines.copy(),
                                         storage=app.storage.copy(),writes=app.writes.copy())

    def start(self,app):
        word = app.mem[app.symbol["pr03_tx"]]
        write = word==0x0700 and self.mode==0 and self.fifo[:2]==[0x22,0x21]
        verify = (app.phase()==5 and word==0x0700 and self.mode==0 and
                  self.fifo[:2]==[0x62,0x20] and "verify" not in self.cuts)
        before = app.block_reads
        if not self.starts:
            self.save(app,"opening",0)
        if self.configuring and self.mode==0 and "tuning" not in self.cuts:
            self.save(app,"tuning",0)
        if self.mode==0 and word==0xff91 and app.phase()==4 and "modem" not in self.cuts:
            self.save(app,"modem",0)
        if write:
            index = len(app.writes)+1
            self.save(app,f"before {index}",0)
        super().start(app)
        if write:
            self.save(app,f"after {index}",1)
        if self.configuring and self.mode==7 and len(app.writes)==self.write_count and "return" not in self.cuts:
            self.save(app,"return",1)
        if verify:
            require(app.block_reads==before+1 and len(app.writes)==self.write_count,
                    "verification checkpoint preceded the first verification response")
            self.save(app,"verify",1)


class Writer(RadioPath,TimerModel,Shutdown):
    pass


def writer_checkpoints(stock,game,overwrite=False):
    """Snapshot the active application, using its own registered routes."""
    previous,card,slot = (22,189,2) if overwrite else (0,22,2)
    blocks = [1,11,12,1] if overwrite else [1,*range(2,13),1]
    writer = Writer(stock,game)
    device = writer.device = Checkpoints(game.pins[slot],len(blocks))
    writer.aux = game.aux
    writer.begin(game,card,slot)
    initial = sticker(previous)[4:] if overwrite else [3,0,0xfe]+[0]*45
    writer.storage = CAPABILITY+initial
    writer.present = True
    require(writer.tick()==2 and writer.block_reads==13 and not writer.writes,
            "missing initial tag snapshot")
    writer.command([1,3,0,0,0,1,previous>>8,previous&255,2 if overwrite else 1])
    require(writer.tick()==3 and writer.tick(True)==3 and writer.tick(False,60)==4 and
            not writer.writes,"missing confirmation")
    for _ in range(13):
        if writer.tick()==5:
            break
    require(writer.phase()==5 and writer.tick()==6 and writer.tick(delta=1200)==0 and
            writer.writes==blocks and writer.storage==CAPABILITY+sticker(card)[4:],
            "uninterrupted control failed")
    cuts = device.cuts
    require(len(cuts)==5+2*len(blocks) and all(n in cuts for n in ("opening","tuning","modem","return","verify")),
            f"missing checkpoint {list(cuts)}")
    for i,block in enumerate(blocks):
        before,after = cuts[f"before {i+1}"],cuts[f"after {i+1}"]
        require(before.writes==blocks[:i] and after.writes==blocks[:i+1] and
                before.storage[:4*block]==after.storage[:4*block] and
                before.storage[4*block+4:]==after.storage[4*block+4:],
                "write crossed block boundary")
    return cuts


def packed_checkpoints(stock,game):
    """Carry only the interrupted tag bytes into a separate game scan."""
    from pr03_reboot import clone
    points = {}
    for overwrite in (False,True):
        cuts = writer_checkpoints(stock,game,overwrite)
        previous,card,blocks = (22,189,4) if overwrite else (0,22,13)
        for label,snapshot in cuts.items():
            count = len(snapshot.writes)
            # Publication is the last write. During an overwrite the old
            # card remains playable only up to the first invalidation.
            expected = card if count==blocks else (previous if not count else 0)
            scan = clone(game)
            scan.device = RegisterModel(game=True)
            scan.scan_sticker(snapshot.storage,2,expected)
            require(scan.device.releases==[1], "interrupted sticker kept the antenna")
            points[(overwrite,label)] = snapshot
    require(len(points)==44, "missing blank or overwrite checkpoint")
    print("44 independent scans recognized only the old or fully published card.")
    return points


def check(stock,elf,run,symbols,fixtures=None):
    source = ControlMachine(stock,elf,run,symbols)
    source.setup_lamps(stock)
    source.load_bus()
    source.mem[source.platform+2],source.mem[source.platform+6] = INVENTORY,EXCLUSIVE
    bind_radio(source)
    # The writer normally sets only the low byte of the completion word.
    # Independently check the full word with nonzero sentinels on both sides.
    pattern = [0xa500+i for i in range(32)]
    for reply in (0,1,0x100,0xffff):
        ram = source.mem.copy()
        ram[0xe820:0xe840] = pattern
        ram[source.done] = reply
        AuxiliaryBoot(source.aux,ram)
        require(ram[0xe820:0xe840]==[0,*pattern[1:3],0,*pattern[4:]],
                "auxiliary boot changed a neighboring word")
    updater = RestartSelection(stock,source)
    game = clone(source)
    game.start(0,False,False)
    game.advertise()
    game.open_att()
    game.open_link()
    game.pair()
    require(game.live_owner(),"missing game link")
    cuts = writer_checkpoints(stock,game)
    count = automatic = stalled = delayed = pending = 0
    for old in cuts.values():
        # Exercise immediate, late and missing completion for outstanding
        # requests. A completion already present must remain untouched.
        for reason in (0,1,4):
            for late in ((0,) if old.mem[source.done] else (0,1,2)):
                reboot(source,updater,old,reason,late)
                count += 1
        # Retry without a button only when the reference diagnostics say
        # a fault was retained. A clean ordinary restart is the control.
        for fault in (((0,1),(0,0)),((0,0),(0,1))):
            reboot(source,updater,old,4,0,held=False,diagnostic=fault)
            automatic += 1
        reboot(source,updater,old,4,0,held=False)
        stalled += 1
        source.delayed = True
        try:
            reboot(source,updater,old,4,0,held=False)
        except PendingReply:
            require(old.mem[source.done]==1,"unexpected completion")
            pending += 1
        else:
            require(not old.mem[source.done],"missed old completion")
            delayed += 1
        finally:
            source.delayed = False
    require((count,automatic,stalled,delayed,pending)==(189,62,31,16,15),"unexpected restart count")
    print("31 compiled writer checkpoints including both sides of all 13 block writes.")
    print(count,"held restarts,",automatic,"diagnostic restarts.")
    print("Unheld with startup completed:",stalled,"stalls with first response withheld.")
    print("Unheld with startup delayed:",delayed,"stalls and",pending,"attempts with a pending reply.")
    print((count+automatic)*3,"display requests and",(count+automatic)*4,"stock selection outcomes.")
    print("Fresh CPU supplied. Simulated bus, selector, BLE and storage. No loader or hardware.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder, patch.object(pr03_start,"check_start",check):
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
