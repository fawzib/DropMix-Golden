"""Offline PR03 event delivery through a pinned CSR101x A05 reference ROM.

The test supplies normal interrupt scheduling, a clock and private data RAM.
No device, radio, loader or firmware image output. The reference ROM is an
independent local input. It is not known to match a given board revision.
"""
import argparse
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import tempfile
from unittest.mock import patch

import pr03_start

from pr03_bus import PeripheralReplay, START
from pr03_button import SYSTEM
from pr03_play import AH, AL, STACK, Y, check_pr03, instructions, require
from pr03_interrupt import ControlMachine, Writer
from pr03_radio import CAPABILITY, RegisterModel, bind_radio
from pr03_reboot import RestartSelection, clone, window
from pr03_start import EXCLUSIVE
from pr03_writer import INVENTORY, sticker
from xap_link import A05, INPUTS
from xap_objects import measure

COUNT, SYSTEM_PTR, VECTOR = 0x94e5,0x94e8,0x9413+6
ENABLE, MASK, PRIORITY = 0x3b,0x51,0x43
SETUP, CALLBACK, SEND = 0x3cb1,0x3c43,0x1507
TRIGGER, BUSY, DONE = 0xf679,0x6e12,0xe823
BLOCK, UNBLOCK = 0xe4a7,0xe4b0
TIME, POST = 0x8d2a,0xf594


def reference(folder):
    image = A05+"rom_img.elf"
    data = (folder/image).read_bytes()
    require(sha256(data).hexdigest()==INPUTS[image],"unexpected reference ROM")
    # Big-endian XAP2 ELF. Only simulate the registration, event call
    # and the two short routines surrounding the peripheral trigger.
    code = data[0x10f6c:0x10f6c+2*0x781f]
    return instructions(code,0x8389,[(0xd413,0xd42e),(BLOCK,0xe4e8),
                                    (0xe78f,0xe792),(POST,0xf598)])


class Trace(list):
    def __init__(self,ram):
        super().__init__(ram)
        self.effects = []

    def __setitem__(self,k,v):
        if k in (TRIGGER,COUNT,ENABLE,MASK,PRIORITY,VECTOR,SYSTEM_PTR,0x6d93):
            self.effects.append((k,v))
        super().__setitem__(k,v)


class Bridge(PeripheralReplay):
    def __init__(self,apk,rom):
        super().__init__(apk)

        def app(region,data):
            self.ops.update(instructions(data,region.start-0x2000,[
                (SYSTEM,0x06e2),(0x726,0x727),(0x3c09,0x3c0e),
                (CALLBACK,0x3c95),(SETUP,0x3cb9)]))

        check_pr03.verify(apk,observe=app)
        self.ops.update(rom)
        self.leaf_returns = {0xe4af,0xe4bd,0xe791}
        self.mem = Trace(self.mem)
        self.events = []
        self.now = 0
        self.run(0x3c09,0x3c0e)
        require(self.mem[SYSTEM_PTR]==SYSTEM and self.mem[Y]==STACK,
                "unexpected application system handler")

    def attach(self,ram):
        self.mem = ram
        self.run(0x3c09,0x3c0e)
        require(ram[SYSTEM_PTR]==SYSTEM,"system handler registration")

    def interrupt(self):
        # Inject the event at a request boundary. The CPU saves and
        # restores the interrupted register set in this model. Do not
        # assume the external interrupt necessarily has this timing.
        m = self.mem
        saved = m[0xffe0:]
        port = m[0xe820:0xe840]
        busy = m[BUSY]
        require(m[ENABLE]&2 and not m[COUNT] and m[MASK]&64 and m[0xfa8e]&8
                and m[VECTOR]==CALLBACK and m[SYSTEM_PTR]==SYSTEM and busy in (0,1),
                "interrupt not registered or still masked")
        n = len(self.events)
        self.run(m[VECTOR])
        require(m[Y]==saved[Y-0xffe0] and len(self.events)==n+1 and
                m[0xe820:0xe840]==port and m[BUSY]==busy and not m[0x6d93],
                "interrupt disturbed request or stack")
        m[0xffe0:] = saved

    def indirect(self,target):
        require(target==SYSTEM and (self.mem[AL],self.mem[AH])==(3,0xe820),
                "unexpected system event")
        self.events.append((self.mem[AL],self.mem[AH]))
        self.run(target)

    def call(self,target):
        if target==TIME:
            m = self.mem
            require(m[AL]==m[Y],"TimeGet48 high word pointer")
            m[m[AL]],low = divmod(self.now,1<<32)
            m[AH],m[AL] = divmod(low,65536)
        else:
            require(target in (0xe78f,0xe4be,BLOCK,UNBLOCK,0xd413,POST,START),
                    f"unexpected event call {target:x}")
            self.run(target)

    def install(self,depth):
        m = self.mem
        old = 0x5242 if not depth else 0x5240
        m[ENABLE],m[COUNT],m[MASK],m[PRIORITY] = old,depth,0x9491,0xfab5
        m.effects.clear()
        m[Y] -= 2
        self.run(SETUP,0x3cb9)
        m[Y] += 2
        require(m[VECTOR]==CALLBACK and m[COUNT]==depth and m[ENABLE]==old and
                m[MASK]==0x94d1 and m[PRIORITY]==0xf1b5 and m[Y]==STACK,
                f"unexpected vector registration {m.effects}")

    def pulse(self,depth,busy,size):
        m = self.mem
        old = 0x5242 if not depth else 0x5240
        m[BUSY],m[0xe820],m[0xe83f] = int(busy),size,0 if size==2 else 0x1111
        m[0xe834] = 0xff51 if size==2 else 0x1480
        m[DONE] = 0
        before = m[0xe820:0xe840]
        m.effects.clear()
        self.run(SEND)
        expected = [(ENABLE,old&~2),(COUNT,depth+1),(TRIGGER,1),(TRIGGER,0),(COUNT,depth)]
        if not depth:
            expected.append((ENABLE,old))
        require(m.effects==([] if busy else expected) and m[AL]==int(not busy) and
                m[COUNT]==depth and m[ENABLE]==old and m[Y]==STACK and
                m[BUSY]==1 and m[0xe820:0xe840]==before,"unexpected trigger path")

    def deliver(self,completed,mode=8):
        m = self.mem
        m[DONE] = completed
        m[0xfa8e] = mode
        m[0x6d93] = 1
        m.effects.clear()
        before = m[0xe820:0xe840]
        count = len(self.events)
        self.run(m[VECTOR])
        require(m[Y]==STACK and m[BUSY]==1 and m[0xe820:0xe840]==before,
                "event took ownership of reader completion")
        require(m.effects in ([],[(0x6d93,0)]) and
                len(self.events)-count==1-m[0x6d93],"unexpected application event effect")
        return len(self.events)>count


def check(apk,folder):
    boot = Bridge(apk,reference(folder))
    for depth in (0,1,3):
        boot.install(depth)
        for size in (2,22):
            for busy in (False,True):
                boot.pulse(depth,busy,size)
            for game in range(10):
                boot.mem[0x6de0] = game
                for done in (0,1):
                    require(boot.deliver(done),"active callback suppressed")
    require(len(boot.events)==120,"missing event")
    print("Three nesting levels, 12 submissions or busy refusals, 120 events across ten game states.")
    print("The ordinary event did not consume the peripheral completion or software busy word.")
    for start in (0,750):
        for micros in (0,1,187,188,189,1000):
            boot.mem[0x6d68:0x6d6b] = [0,0,start]
            boot.now = start+micros
            require(boot.deliver(1,mode=0)==(micros>=188),"alternate event timing")
    print("Twelve alternate timing cases. No inference about physical delivery order.")


class Startup(ControlMachine):
    def call(self,target):
        if self.preparing_bus and target==0xe4be:
            m = self.mem
            self.rom_setup.append((target,m[AL],m[AH],m[m[Y]]))
            self.bridge.run(target)
            return
        return super().call(target)


class Transfers(Writer):
    def call(self,target):
        if target!=START:
            return super().call(target)
        m = self.mem
        require(self.bridge.mem is m and m[BUSY]==1 and not m[DONE]
                and m[0xe820] in (2,22),"unexpected peripheral trigger")
        port = m[0xe820:0xe840]
        m.effects.clear()
        self.bridge.run(START)
        require(m.effects==[(ENABLE,0),(COUNT,1),(TRIGGER,1),(TRIGGER,0),(COUNT,0),(ENABLE,2)]
                and m[0xe820:0xe840]==port and m[BUSY],"unbalanced submit")
        self.bridge.now = self.now*1000
        early = len(self.bridge.events)%2==0
        if early:
            self.bridge.interrupt()
        super().call(target)
        if not early:
            self.bridge.interrupt()


def integrated(stock,elf,run,symbols,rom):
    def launch(held):
        source = Startup(stock,elf,run,symbols)
        source.setup_lamps(stock)
        source.load_bus()
        source.bridge = Bridge(stock,rom)
        source.bridge.attach(source.mem)
        source.mem[ENABLE] = 2
        source.mem[source.platform+2],source.mem[source.platform+6] = INVENTORY,EXCLUSIVE
        bind_radio(source)
        source.start(0,held,held)
        source.down = False
        source.advertise()
        source.open_att()
        source.open_link()
        source.pair()
        m = source.mem
        require(source.live_owner()!=held and m[SYSTEM_PTR]==SYSTEM and m[ENABLE]==2
                and not m[COUNT] and m[VECTOR]==(0 if held else CALLBACK)
                and (m[MASK]&64)==(0 if held else 64) and (m[PRIORITY]&0xf00)==(0 if held else 0x100),
                "unexpected registration on startup")
        return source

    quiet = launch(True)
    require(not quiet.transfers and not quiet.status_sent,"quiet boot used the port")
    source = launch(False)
    w = Transfers(stock,source)
    w.device = RegisterModel()
    w.aux = source.aux
    w.begin(source,22,2)
    w.mem = Trace(w.mem)
    w.bridge = Bridge(stock,rom)
    w.bridge.mem = w.mem
    w.storage = CAPABILITY+[3,0,0xfe]+[0]*45
    w.present = True
    require(w.tick()==2 and w.block_reads==13 and not w.writes,"missing preview")
    w.command([1,3,0,0,0,1,0,0,1])
    require(w.tick()==3 and w.tick(True)==3 and w.tick(False,60)==4
            and not w.writes,"missing physical confirmation")
    # Withhold the completion of the first write. A later event can
    # arrive even after the local timer has marked the result unverified.
    failed = deepcopy(w)
    failed.device.failure = "write"
    require(failed.tick()==6 and failed.writes==[1] and failed.mem[BUSY] and not failed.mem[DONE]
            and failed.mem[symbols["reader_fault"]] and not failed.device.lines,
            "unresolved write did not isolate the port")
    failed.mem[DONE] = 1
    failed.bridge.interrupt()
    pending = window(failed)
    attempts = len(failed.bridge.events)
    require(failed.tick(delta=1200)==0 and failed.writes==[1] and window(failed)==pending
            and len(failed.bridge.events)==attempts,"late event retried the command")

    # A separate stress input assumes a prior vector and waiting reply can
    # survive until after a quiet reconnect. The new application itself
    # neither installs the vector nor starts the auxiliary processor.
    for k in (VECTOR,PRIORITY,MASK,0xfa8e,0xf67f):
        quiet.mem[k] = failed.mem[k]
    quiet.mem[0xe820:0xe840] = failed.mem[0xe820:0xe840]
    require(not quiet.mem[BUSY] and quiet.bridge.mem is quiet.mem,"unexpected quiet startup")
    quiet.bridge.interrupt()
    require(window(quiet)==pending and not quiet.transfers and not quiet.status_sent,
            "quiet application consumed the old reply")
    updater = RestartSelection(stock,source)
    for case in (failed,quiet):
        for variant in (0,1):
            for accepted in (False,True):
                attempt = clone(case)
                updater.attempt(attempt,variant,accepted,busy=case is failed)
                require(window(attempt)==pending and attempt.mem[BUSY]==case.mem[BUSY],
                        "late event or shutdown changed outstanding request")
    print("Eight simulated update outcomes with a late event in a failed writer or quiet boot.")
    for _ in range(13):
        if w.tick()==5:
            break
    require(w.phase()==5 and w.tick()==6 and w.mem[symbols["state"]+1]==4 and
            w.tick(delta=1200)==0 and w.writes==[1,*range(2,13),1]
            and w.storage==CAPABILITY+sticker(22)[4:],"event interrupted writer")
    requests = w.device.starts+len(w.light_packets)
    require(requests==len(w.bridge.events) and not w.mem[COUNT] and w.mem[ENABLE]==2
            and not w.mem[BUSY] and not w.mem[DONE] and not w.device.lines,
            "lost completion, mask or selector")
    print(requests,"reference trigger pairs and injected events including",
          len(w.light_packets),"light requests. Writer verified and released the field.")
    print("Quiet startup skipped peripheral registration. No board access or physical interrupts.")


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("compiler",type=Path)
    for key in ("binutils","reference","stock-apk"):
        parser.add_argument("--"+key,type=Path,required=True)
    args = parser.parse_args()
    check(args.stock_apk,args.reference)
    rom = reference(args.reference)
    def linked(stock,elf,run,symbols,fixtures=None):
        integrated(stock,elf,run,symbols,rom)
    with tempfile.TemporaryDirectory() as folder, patch.object(pr03_start,"check_start",linked):
        measure(Path(folder),args.compiler.resolve(strict=True),args.binutils,None,
                args.reference,args.stock_apk,mapped_only=True)
