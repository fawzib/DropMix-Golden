"""Cross-check the combined XAP register driver with a simulated SLRC610.

The driver and PR03 submission run against one RAM. The auxiliary processor
runs on an isolated two-byte request. Its input comes from the register
model below, never from the expected trace. This is not a hardware transport.
"""
from copy import deepcopy

from pr03_antenna import DELAY, DRIVE, PIN_SET, SELECT
from pr03_bus import ReaderIO, START
from pr03_play import AL, AH, STACK, Y, require
from pr03_update import ACCESS, READ, WRITE, CURRENT, COMPLETE

OWNS, RELEASE = (0x7110,0x7112)
# Independent device replies from SLRC610 Rev 5.1, tables 201 and 208.
# The reserved position at 49h can never be read.
NFCV = bytes.fromhex("00 00 83 04 40 00 00 00 00 84 02 00 37 00 00 00 00 1d 00 01 00 24 60 f0")
EPC = bytes.fromhex("80 00 c5 00 05 68 41 01 a1 00 00 8e 00 00 00 00 08 0b 00 01 04 0c 80 f0")
PROTOCOL = tuple(reg for reg in range(0x48,0x60) if reg!=0x49)
# Simulator only. NXP SLRC610 Rev 5.1 Table 219 with the same enabled
# DrvMode as the independent C fixture, instead of the example's 0x89.
TYPE5 = [0x8f,0x10,9,10,0x7b,0x7b,8,0,0,0x88,0xa9,15,0,2,0x9c,0x74,0x12,7]
# Holes at 29h..2Bh. The survey never writes these transmitter registers.
SURVEY_PROFILE = [TYPE5[0],0,0,0,*TYPE5[4:]]
# Synthetic values outside the eleven observed Mode 3 settings.
PROFILE = [0x8f,0x10,1,0xa2,0x10,0xfb,14,0,0xb9,0xb8,0x18,1,0xbd,0xbc,0x8e,0x36,0xb1,0xb0]
OFF = [0x87,*PROFILE[1:]]
CAPABILITY = [0xe1,0x40,31,1]
IDENTITY = [1,2,3,4,5,6,2,0xe0]


def bind_radio(app):
    radio = (OWNS,app.symbol["configure"],RELEASE)
    if app.vector_sites:
        radio = (app.symbol["golden_pr03_owns"],app.symbol["configure"],app.symbol["golden_pr03_release"])
        require(app.mem[app.radio_profile:app.radio_profile+3]==list(radio),
                "missing compiled ownership handlers")
    else:
        app.mem[app.radio_profile:app.radio_profile+3] = radio
    app.mem[app.type5:app.type5+18] = TYPE5
    return radio


class RegisterModel:
    identity = IDENTITY
    blocks = 64

    def __init__(self,game=False):
        self.home = PROFILE if game else OFF
        self.lines = set()
        self.routes = []
        self.settled = self.routing = False
        self.mode = self.tuned = 7
        self.fifo = []
        self.irq = 0x20
        self.trace = bytearray()
        self.antenna = self.home.copy()
        self.modem = bytearray(EPC)
        self.protocol_trace = bytearray()
        self.checks = []
        self.loads = 0
        self.drift = None
        self.tuning_trace = bytearray()
        self.configuring = False
        self.injection = None
        self.releases = []
        self.starts = self.frames = self.prepared = 0
        self.preparing = False
        self.in_register = False
        self.auxiliary = None
        self.failure = self.us = self.preserved = None
        self.low = STACK

    def type5(self,app):
        if "golden_pr03_approve_v" in app.symbol:
            return [TYPE5[0],*self.home[1:4],*TYPE5[4:]]
        return TYPE5

    def exchange(self,app):
        require(self.antenna==self.type5(app), "frame with wrong transmitter settings")
        cmd,self.fifo = self.fifo,[]
        require(self.mode==self.tuned==0 and app.present, "bad field during transceive")
        require(self.checks==list(PROTOCOL) and self.modem==NFCV,
                "frame without a complete ISO 15693 modem check")
        self.checks.clear()
        self.frames += 1
        if app.playing:
            app.frames.append(app.antenna)
        else:
            require(self.lines=={app.pins[app.slot]} and
                    self.settled and not self.routing,"frame on wrong or unsettled writer antenna")
        return self.respond(app,cmd)

    def respond(self,app,cmd):
        if cmd==[0x26,1,0]:
            return [0,49,*self.identity]
        if cmd==[0x22,0x2b,*self.identity]:
            return [0,15,*self.identity,49,0,self.blocks-1,3,1]
        require(len(cmd)>=11 and cmd[2:10]==self.identity and cmd[10]<13, "unexpected addressed command")
        block = cmd[10]
        index = 4*block
        if cmd[:2]==[0x62,0x20]:
            require(len(cmd)==11, "unexpected read length")
            app.block_reads += 1
            return [0,int(block==0),*app.storage[index:index+4]]
        require(cmd[:2]==[0x22,0x21] and len(cmd)==15 and block and not app.playing and
                app.firing and app.phase()==4 and not app.button, "unapproved block write")
        app.writes.append(block)
        app.storage[index:index+4] = cmd[11:15]
        return [0]

    def read(self,reg):
        if reg==4:
            return len(self.fifo)
        if reg==5:
            require(self.fifo, "empty FIFO read")
            return self.fifo.pop(0)
        if reg==6:
            return self.irq
        if 0x28<=reg<=0x39:
            return self.antenna[reg-0x28]
        if reg in PROTOCOL:
            if self.drift and (self.loads,self.frames)==self.drift[:2]:
                # Keep LoadProtocol completion and the antenna layer intact.
                # Simulate only one half of the modem retaining the other preset.
                part = self.drift[2]
                self.modem[part] = (EPC if self.mode==0 else NFCV)[part]
                self.drift = None
            if self.mode==0:
                self.checks.append(reg)
            return self.modem[reg-0x48]
        require(reg in (0,2,7,10,11,12,14,15,20,25,30,35),f"unmodeled register {reg:x}")
        return 0x84 if reg==2 else 0

    def write(self,app,reg,value):
        if 0x28<=reg<=0x39:
            require(self.configuring,"unexpected antenna register write")
            if "golden_pr03_approve_v" in app.symbol:
                require(reg not in (0x29,0x2a,0x2b),"survey wrote native transmitter settings")
            self.antenna[reg-0x28] = value
        elif reg==5:
            require(len(self.fifo)<15, "FIFO input overflow")
            self.fifo.append(value)
        elif reg==0 and value==13:
            require(self.fifo==[7-self.mode]*2, "unexpected mode transition")
            self.mode = self.fifo[0]
            self.loads += 1
            self.modem[:] = EPC if self.mode else NFCV
            self.checks.clear()
            self.fifo.clear()
            self.irq |= 16
        elif reg==0 and value==7:
            self.fifo = self.exchange(app)
            self.irq |= 0x1c
        elif reg==6 and value in (16,95):
            self.irq &= ~value
        elif reg==2 and value==0x94:
            self.fifo.clear()
        else:
            require(reg==value==0, "unexpected register modification")

    def start(self,app):
        m,s = app.mem,app.symbol
        self.starts += 1
        require(self.starts==self.prepared and not self.preparing and m[0xf67f]==1,
                "missing native request preparation")
        require(self.in_register and m[s["pr03_busy"]]==1 and not m[s["pr03_done"]] and
                m[s["pr03_length"]]==2 and not m[s["pr03_options"]],"unstaged submission")
        word = m[s["pr03_tx"]]
        addr,data = word&255,word>>8
        reg,read = divmod(addr,2)
        if read:
            require(data==255,"read without filler")
            data = self.read(reg)
        else:
            self.write(app,reg,data)
        inject = self.configuring and self.injection==(self.mode,reg,"read" if read else "write")
        if inject and read:
            data ^= 1
        if self.mode==0 and reg in PROTOCOL:
            require(read,"unexpected protocol write")
            self.protocol_trace.extend((addr,data))
        else:
            (self.tuning_trace if self.configuring else self.trace).extend((addr,data))
        self.auxiliary = ReaderIO(app.aux,0x5a00 | (data if read else 255))
        m[s["pr03_rx"]] = self.auxiliary.start(word)
        m[s["pr03_done"]] = self.auxiliary.data[0x46]
        if (inject and not read) or self.failure in ("timeout","malformed","lease") or (
                self.failure=="write" and reg==0 and data==7 and app.writes) or (
                self.failure=="restore" and not self.configuring and len(self.trace)==2*1117):
            m[s["pr03_done"]] = {"malformed":2,"lease":1}.get(self.failure,0)
            self.preserved = mailbox(app)

    def indirect(self,app,target):
        m,sp,s = app.mem,app.mem[Y],app.symbol
        self.low = min(self.low,sp)
        if target in (s["golden_pr03_window"],s["restore_mode"]):
            app.run(target)
        elif target==s["golden_pr03_register"]:
            require(not self.in_register, "nested register access")
            require(self.preserved is None,"retry after failure")
            if self.failure in ("busy","stale"):
                m[s["pr03_busy"]] = int(self.failure=="busy")
                m[s["pr03_done"]] = int(self.failure=="stale")
                self.preserved = mailbox(app)
            self.in_register = True
            app.run(target)
            self.in_register = False
            if not m[AL] and self.preserved and app.playing:
                app.stall = app.transfers+1
            if m[AL]:
                require(self.auxiliary and not m[s["pr03_done"]] and not m[s["pr03_busy"]],
                        "missing register acknowledgement")
                self.auxiliary.acknowledge(m[s["pr03_done"]])
                self.auxiliary = None
        elif target==(s["golden_pr03_owns"] if "port_state" in s else OWNS):
            if app.playing:
                require(app.active=={app.pins[app.antenna]} and app.registers[DRIVE]==0x8f and
                        m[s["pr03_wire"]]==4-app.antenna, "wrong native antenna")
            else:
                require(app.firing and app.present,"missing writer fixture")
                if not m[s["writer"]]:
                    # A failed write can revoke the client before the
                    # selector has been cleared. The only remaining use of
                    # this lease is to deselect. The bus stays untouched.
                    grants = [a for a in app.actions if isinstance(a,tuple) and a[0]=="exclusive"]
                    require(m[s["reader_fault"]] and not m[s["enabled"]] and self.lines and
                            grants and grants[-1]==("exclusive",1) and self.preserved==mailbox(app),
                            "writer lost slot")
            if self.failure=="early lease" and self.prepared:
                self.preserved = mailbox(app)
                lost = True
            else:
                lost = bool(self.failure=="lease" and self.starts)
            if "port_state" in s:
                if lost:
                    m[s["port_state"]] = 2
                app.run(target)
                require(m[AL]==int(not lost), "incorrect application ownership")
            else:
                m[AL] = int(not lost)
        elif target==s["configure"]:
            mode,ptr = m[AL],m[AH]
            survey="golden_pr03_approve_v" in s
            require(mode==self.mode and not self.configuring and
                    (m[ptr:ptr+18]==self.home if survey or mode else ptr==0),
                    "invalid native antenna snapshot")
            self.configuring = True
            begin = len(self.tuning_trace)
            app.run(target)
            self.configuring = False
            values = self.type5(app) if mode==0 else self.home
            expected = bytearray()
            for reg in range(0x39,0x27,-1):
                value=values[reg-0x28]
                if not survey or reg not in (0x29,0x2a,0x2b):
                    expected.extend((reg*2,value))
                expected.extend((reg*2+1,value))
            if self.injection and self.injection[0]==mode:
                _,reg,kind = self.injection
                end = 2*(expected[::2].index(reg*2+int(kind=="read"))+1)
                partial = expected[:end]
                if kind=="read":
                    partial[-1] ^= 1
                require(not m[AL] and self.tuning_trace[begin:]==partial,
                        "continued after a tuning failure")
            else:
                require(m[AL] and self.tuning_trace[begin:]==expected and self.antenna==values,
                        f"wrong antenna configuration in mode {mode}, returned {m[AL]} "
                        f"after {(len(self.tuning_trace)-begin)//2} register operations")
                self.tuned = mode
        elif target==(s["golden_pr03_release"] if "port_state" in s else RELEASE):
            require(not self.lines and not self.settled and not self.routing,
                    "writer released a selected antenna")
            self.releases.append(m[AL])
            if m[AL]:
                require(self.tuned==self.mode==7 and self.modem==EPC and not self.fifo and self.irq==0x20,
                        "incomplete return to Mode 3")
            if "port_state" in s:
                app.run(target)
                expected = int(not app.playing) if self.releases[-1] else 2
                require(m[s["port_state"]]==expected, "unexpected release state")
        else:
            return False
        return True


class RadioPath:
    device = None

    def indirect(self,target):
        if self.device and not getattr(self,"lamp",None) and self.device.indirect(self,target):
            return
        super().indirect(target)

    def call(self,target):
        if not self.device:
            return super().call(target)
        s,m = self.symbol,self.mem
        if not self.playing and target in (SELECT,PIN_SET,DELAY):
            d = self.device
            require(self.firing and self.present and not d.in_register,"writer lost exclusive control")
            if target==PIN_SET:
                pin,level = m[AL],m[AH]
                require(d.routing and pin in self.pins and level in (0,1),"unexpected selector line")
                d.routes[-1].append((pin,level))
                if level:
                    require(not d.lines and not (d.antenna[0]&8),"antenna driven during switch")
                    d.lines.add(pin)
                else:
                    d.lines.discard(pin)
                return
            if target==DELAY:
                require(target==s["pr03_settle"] and m[AL]==1500 and not d.settled and
                        d.lines=={self.pins[self.slot]} and d.antenna==d.type5(self),"wrong field settling")
                self.run(target)
                d.settled = True
                return
            choice = m[AL]
            require(target==s["pr03_select"] and not d.routing and
                    (choice==0xffff if d.lines else choice==self.slot),"wrong native selector call")
            expected = [(p,0) for p in self.pins]
            if choice!=0xffff:
                expected.append((self.pins[self.slot],1))
            d.routes.append([])
            d.routing = True
            self.run(target)
            require(d.routes[-1]==expected,"wrong native pin order")
            d.routing = d.settled = False
            return
        if target==s["golden_csr_now"]:
            self.run(target)
            return
        if target==s["TimeGet48"]:
            high = m[AL]
            require(m[Y]<=high<STACK and not m[high],"clock pointer")
            value = self.device.us
            if value is None:
                value = (9 if self.playing else self.now)*1000
            m[high],low = divmod(value,1<<32)
            m[AH],m[AL] = divmod(low,65536)
            return
        if target in (s["__udivhi3"],s["__umodhi3"]) and m[m[Y]:m[Y]+2]==[0,1000]:
            q,r = divmod(m[AH]*65536+m[AL],1000)
            m[AH],m[AL] = divmod(q if target==s["__udivhi3"] else r,65536)
            return
        if target==s["golden_pr03_register"]:
            require(self.device.indirect(self,target),"missing direct configuration transport")
            return
        if self.device.in_register:
            if target==s["shared_io"]:
                self.run(target)
                return
            if target in (s["pr03_io_low"],s["pr03_io_high"]):
                d = self.device
                high = target==s["pr03_io_high"]
                before = mailbox(self)
                require(d.preparing==high and d.prepared==d.starts and before[:2]==(0,0),
                        "unsafe control sequence")
                self.run(target)
                require(m[0xf67f]==int(high) and before==mailbox(self),"control changed request")
                d.preparing = not high
                if high:
                    d.prepared += 1
                    if d.failure in ("late busy","late done"):
                        m[s["pr03_busy" if d.failure=="late busy" else "pr03_done"]] = 1
                        d.preserved = mailbox(self)
                return
            if target==s["pr03_submit"]:
                self.run(target)
                return
            if target==START:
                self.device.start(self)
                return
        super().call(target)


def mailbox(machine):
    return tuple(machine.mem[machine.symbol["pr03_"+key]] for key in
                 ("busy","done","tx","length","options","rx"))


def check_pending(stock,source,parent,case):
    # Preserve the actual busy state, even in the stale-completion case.
    # No synthetic repair of the game link, pending command or acknowledgement.
    pending = mailbox(case)
    require(case.mem[case.symbol["reader_fault"]] and not case.mem[case.symbol["owner_bound"]]
            and case.device.preserved==pending and case.device.releases[-1]==0,
            "fault changed pending transfer or kept owner")
    for accepted in (False,True):
        app = parent(stock,source)
        memory = case.mem.copy()
        app.start(accepted=accepted,busy=bool(pending[0]),ram=memory)
        for event in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
            app.event(*event)
            require(mailbox(app)==pending, "updater consumed pending transfer")
        require(app.log[-1]==("reset request" if accepted else "ordinary"),"lost updater")


def fail_scans(stock,source,parent,storage):
    early = ("busy","stale")
    changed = ("late busy","late done","early lease")
    for failure in (*early,*changed,"timeout","malformed","lease","restore"):
        scan = deepcopy(source)
        scan.device = RegisterModel(game=True)
        scan.device.failure = failure
        scan.failure = "fault"
        scan.scan_sticker(storage,2,0)
        require(scan.device.prepared==(0 if failure in early else
                1557 if failure=="restore" else 1) and not scan.device.preparing,
                f"unsafe preparation on {failure}")
        require(scan.device.starts==(0 if failure in early+changed else
                1557 if failure=="restore" else 1), f"unexpected fault point {failure}")
        check_pending(stock,source,parent,scan)
    print("Register scan faults preserved nine mailbox states through both update outcomes.")


def fail_tuning(stock,source,parent,writer):
    # Break a write at the start, or change readback after a partial
    # configuration and after the final register. No tag data may change.
    for mode in (0,7):
        for reg,kind in ((0x39,"write"),(0x2c,"read"),(0x28,"read")):
            test = deepcopy(writer)
            device = test.device
            device.injection = (mode,reg,kind)
            require(test.tick()==(7 if kind=='read' and mode==0 else 6) and not test.writes and test.storage==writer.storage and
                    test.block_reads==(13 if mode else 0), f"unsafe tuning fault {device.injection}")
            restored = kind=="read" and mode==0
            require(device.releases==[int(restored)] and
                    bool(test.mem[test.symbol["reader_fault"]])!=restored, "wrong reader ownership")
            if restored:
                require(device.antenna==OFF and device.mode==7 and not device.frames,
                        "failed setup did not restore the original reader")
                continue
            require(test.lights==writer.lights, "status used an isolated bus")
            if kind=="read":
                require(not any(mailbox(test)[:2]), "readback left a pending command")
                device.preserved = mailbox(test)
            check_pending(stock,source,parent,test)
    print("Six interrupted or mismatched tuning sequences stopped before any tag write.")
    print("Four isolated readers kept both update outcomes available.")


def fail_modem(stock,source,parent,writer,armed=False):
    # Preview is two live target frames and 13 reads. At first write a
    # second target check follows the snapshot. Change one half of the modem
    # immediately before staging the write.
    phases = [(1,17)] if armed else [(0,0),(1,0),(2,15)]
    for loads,frames in phases:
        for part in (slice(0,16),slice(16,24)):
            test = deepcopy(writer)
            device = test.device
            before = (device.loads,device.frames)
            device.drift = (before[0]+loads,before[1]+frames,part)
            require(test.tick()==(7 if loads==1 else 6) and device.drift is None and not test.writes and
                    test.storage==writer.storage and device.frames==before[1]+frames and
                    device.loads==before[0]+(2 if loads else 0),
                    f"mixed modem state reached the tag: {loads}, {frames}, {part}")
            if loads==1:
                require(device.releases[-1]==1 and device.modem==EPC and
                        device.antenna==OFF and not test.mem[test.symbol["reader_fault"]],
                        "mismatched Type 5 modem was not restored")
                continue
            require(test.lights==writer.lights and not any(mailbox(test)[:2]),
                    "unverified native mode reused the port")
            device.preserved = mailbox(test)
            check_pending(stock,source,parent,test)


def check_register_path(stock,source,parent,fixtures):
    from pr03_writer import TimerModel, sticker

    class Writer(RadioPath,TimerModel,parent):
        pass

    writer = Writer(stock,source)
    writer.device = RegisterModel()
    writer.aux = source.aux
    # Exercise the actual microsecond conversion, including both wraps.
    for anchor in (0,1<<32,1000<<32,32768<<32,(1<<48)-1):
        for delta in (-1001,-1,0,1,999):
            t = writer.device.us = (anchor+delta) % (1<<48)
            writer.run(writer.symbol["golden_csr_now"])
            require(writer.mem[Y]==STACK and (writer.mem[AH]<<16|writer.mem[AL])==
                    (t//1000)&0xffffffff, "unexpected 48-bit clock conversion")
    writer.device.us = None
    card,slot = 0xe377,2
    writer.begin(source,card,slot)
    writer.storage = CAPABILITY+[3,0,0xfe]+[0]*45
    require(writer.tick()==1 and not writer.device.starts,"writer started without a sticker")
    writer.present = True
    fail_tuning(stock,source,parent,writer)
    fail_modem(stock,source,parent,writer)
    require(writer.tick()==2 and writer.block_reads==13 and not writer.writes,
            "register preview failed")
    writer.event(ACCESS,61,READ)
    require(writer.log[-1][2][10:15]==(card>>8,card&255,0,0,1),"register preview changed")
    writer.command([1,3,0,0,0,1,0,0,1])
    require(writer.tick()==3 and writer.tick(True)==3 and writer.tick(False,60)==4 and
            not writer.writes, "confirmation or button failed")
    fail_modem(stock,source,parent,writer,armed=True)
    print("Eight mixed TX or RX profiles blocked writes, including after a confirmed snapshot.")
    print("Four invalid native modem cases kept both update outcomes available.")
    aborted = deepcopy(writer)
    aborted.device.failure = "write"
    before = len(aborted.lights)
    require(aborted.tick()==6 and aborted.writes==[1] and aborted.storage[4:8]==[3,0,0xfe,0],
            "lost completion did not stop the writer")
    check_pending(stock,source,parent,aborted)
    require(len(aborted.lights)==before,"shared light bus used after writer timeout")
    pending = mailbox(aborted)
    require(aborted.tick(delta=1200)==0 and len(aborted.lights)==before and
            aborted.actions[-1]==("exclusive",0) and mailbox(aborted)==pending,
            "result timeout reused the failed reader")
    for _ in range(13):
        if writer.tick()==5:
            break
    require(writer.phase()==5 and writer.tick()==6 and writer.tick(delta=1200)==0 and
            writer.writes==[1,*range(2,13),1] and writer.storage==CAPABILITY+sticker(card)[4:],
            "register write or verification failed")
    require(writer.device.releases==[1]*16 and writer.device.frames==129 and
            len(writer.device.routes)==32 and writer.device.antenna==OFF,
            "writer did not return bus")
    scan = deepcopy(source)
    scan.device = RegisterModel(game=True)
    scan.scan_sticker(writer.storage,slot,card)
    require(scan.device.releases==[1] and scan.device.frames==16,"scan did not return bus")
    trace = writer.device.trace+scan.device.trace
    observed = writer.device.protocol_trace+scan.device.protocol_trace
    expected = bytes(x for reg in PROTOCOL for x in (2*reg+1,NFCV[reg-0x48]))
    require(observed==expected*145,"unexpected protocol readback")
    require(len(trace)==2*11559 and writer.device.starts+scan.device.starts==16118 and
            len(writer.device.tuning_trace)==16*144 and len(scan.device.tuning_trace)==144,
            "wrong register count")
    if fixtures is not None:
        # The portable trace borrows an already active game field. The
        # direct writer sees TxEn off on entry and after release. Check
        # all 51 original observations before changing the 32 expectations.
        baseline = bytearray((fixtures/"reader-cycle.bin").read_bytes())
        positions = [i for i in range(0,len(baseline),2) if baseline[i]==2*DRIVE+1]
        require(len(positions)==51 and all(baseline[i+1]==0x8f for i in positions),
                "unexpected reference drive transitions")
        for i in range(16):
            for offset in (0,2):
                baseline[positions[3*i+offset]+1] = 0x87
        require(trace==baseline,"independent register trace mismatch")
    fail_scans(stock,source,parent,writer.storage)
    print("Compiled PR03 register path passed one button write and native rediscovery.")
    print("Observed 16118 transfers including 1224 tuning and 3335 protocol checks, 145 frames, 17 windows and 13 writes.")
    # Carry only tag data into a new writer session at another slot.
    # Exercise replacement with the millisecond clock crossing 2^32.
    previous,card,slot = card,189,4
    storage = writer.storage.copy()
    writer.device = RegisterModel()
    writer.begin(source,card,slot,start=0xffffffb0)
    writer.storage = storage
    writer.present = True
    require(writer.tick()==2 and not writer.writes, "replacement not offered")
    writer.event(ACCESS,61,READ)
    require(writer.log[-1][2][10:15]==(0,189,previous>>8,previous&255,0),
            "wrong preview before replacement")
    writer.command([1,3,0,0,0,1,previous>>8,previous&255,2])
    require(writer.tick()==3 and writer.tick(True)==3 and writer.tick(False,60)==4 and
            not writer.writes, "replacement did not wait for the switch")
    for _ in range(13):
        if writer.tick()==5:
            break
    require(writer.phase()==5 and writer.tick()==6 and writer.lights[-1]==(4,255) and
            writer.tick(delta=1200)==0 and writer.writes==[1,11,12,1] and
            writer.storage==CAPABILITY+sticker(card)[4:] and all(writer.device.releases),
            "unexpected replacement blocks or result")
    scan.device = RegisterModel(game=True)
    scan.scan_sticker(writer.storage,slot,card)
    require(scan.device.releases==[1],"replacement did not release the antenna")
    print("Register overwrite across clock wrap changed only blocks 1, 11, 12 and 1.")
    print("Ten failed operations retained the mailbox in 20 additional updater checks.")
