"""Offline PR03 timer, slot and antenna replay with synthetic peripheral I/O.

The stock code makes the scheduling, selection and frame-setup decisions.
No RF discovery or Bluetooth is performed. Only the verified Settings build
and test records are accepted. No output images or live memory access.
"""
from pathlib import Path
import struct
import sys

from pr03_bus import (PeripheralReplay, REG_WRITE, REG_READ, SELECT, INIT,
                      PIN_SET, START, STACK, AL, AH, Y, instructions, require, check_pr03)
from pr03_play import COPY, SLOTS, SUMMARY, WORDS, Replay

# XAP program words in the pinned PR03 asset. The ROM labels correspond to
# the same A05 interfaces checked by xap_scope.py. Model calls in Python.
BOOT, PINS, IO_SETUP = 0x1cb4, 0x1c46, 0x1ba2
DELAY, PREPARE, FIELD, WAIT_PIN = 0x1bdc, 0x1a0a, 0x1a71, 0x1bc1
INCOMING, PARSE, SCHEDULE, CALLBACK = 0x2068, 0x629, 0xcd6, 0xcf8
DISPATCH, SCAN, NOTIFY = 0x1d27, 0x1643, 0x803
PIO_MODE, PIO_DIR, PIO_PULL, PIO_GET = 0x3dae, 0xf774, 0xf60c, 0xf5ee
TIMER_CREATE, TIMER_DELETE = 0xe0fb, 0xe03f
CONTEXT, BUFFER = 0x65d4, 0x65e1
MESSAGE, PAYLOAD = 0x400, 0x420
SCAN_TIMER = 84  # Distinct from the link and writer timers in pr03_start.
EXTRA = ((0x56d,0x576), (0x5aa,0x5ec), (0x1164,0x1175), (0x117d,0x1187),
         (0x137e,0x138e), (PARSE, 0x6ab), (NOTIFY, 0x836), (SCHEDULE, 0xcff), (SLOTS, SCAN),
         (SCAN, 0x16be), (COPY, 0x172f), (0x1776, 0x1784), (0x1906,INIT),
         (0x1b51,REG_WRITE), (0x1c21,0x1c33), (PINS, 0x1d76),
         (0x1dbe, 0x1e11), (INCOMING, 0x2076), (SUMMARY, 0x2631), (PIO_MODE, 0x3db9))
SETUP = [(0,0), (0x0c,0x80), (0x2e,14), (0x33,1), (0x2d,0xfb)]
DRIVE = 0x28
CONFIG = [(0,31),(0,0),(3,0xf5),(12,0x80),(DRIVE,0x8f),(0x29,16),(0x2a,1),
          (0x2c,16),(0x2d,0x90),(0x2e,14),(0x2f,0),(0x32,0x18),(0x33,1),
          (0x36,0x8e),(0x37,0x36),(0x3c,0),(2,16),(5,7),(5,7),(0,13),
          (8,4),(9,0x40),(7,0x7f),(6,0x7f),(7,0x7f),(6,0x7f),(DRIVE,0x87)]


class AntennaReplay(PeripheralReplay):
    scan_base = BUFFER

    def __init__(self, apk):
        super().__init__(apk)

        def program(region, data):
            self.ops.update(instructions(data, region.start-0x2000, EXTRA))

        def tables(region, data):
            # A4/A5 both need their native five-word tables from startup.
            for addr, count in ((0x64d1,6), (0x64e6,5), (0x64eb,6), (0x650b,10), (0x651a,5)):
                self.mem[addr:addr+count] = struct.unpack_from(
                    f">{count}H", data, (addr-region.start)*2)

        check_pr03.verify(apk, observe=program, constants=tables)
        self.actions = []
        self.stall = self.transfers = 0
        self.active = set()
        self.timer = None
        self.irq = 0
        self.polls = 0
        self.scanned = []
        self.reports = []
        self.cards = [[] for _ in self.pins]
        self.silent = False
        self.power_sample = 0x32a
        self.selected_profile = None
        self.registration = None
        self.errors = []

    def call(self, target):
        m = self.mem
        a, b, sp = m[AL], m[AH], m[Y]
        if target in (BOOT, PINS, INIT, IO_SETUP, DELAY, WAIT_PIN, 0x1906, 0x1c21, 0x1b51,
                      0x19d0, 0x19d9, 0x56d, 0x117d, 0x1164, 0x137e, 0x1cd5, PARSE, SCHEDULE,
                      0x1e08, DISPATCH, 0x1d5e, 0x1dd0, 0x1de1, 0x1df2,
                      0x1d70, NOTIFY, SLOTS, SELECT, PREPARE, SUMMARY, 0x25cd):
            if target == DELAY:
                self.actions.append(("delay",a))
            self.run(target)
        elif target in (0x26e7, 0xbdf, 0x27d0, 0x10a5, 0x2a89):
            # Assume the unrelated subsystem checks succeed.
            m[AL] = 1 if target == 0x26e7 else 0
        elif target == 0x3d49:
            m[AL] = self.power_sample
        elif target == 0xef64:
            # Only observe the error logging request. No backing store.
            require(b == 2 and m[sp] == 0x4b, "unexpected logging request")
            self.errors.append(m[a+1])
            m[AL] = 0
        elif target == 0xb0de:
            self.registration = (a,b)
        elif target == PIO_MODE:
            # The A05 wrapper translates modes 8/9. User mode passes through.
            self.run(PIO_MODE, 0x3db6)
            require(m[AL] == a and m[AH] == b == 0 and self.ops[0x3db6][4] == 0xf64d,
                    "unexpected mode translation")
            self.actions.append(("mode",a,b))
        elif target == PIO_PULL:
            self.actions.append(("pull",b*65536+a,m[sp]))
        elif target == PIO_DIR:
            self.actions.append(("direction",a,b))
        elif target == PIN_SET:
            require(a in self.pins and b in (0,1), "unexpected selector pin")
            self.actions.append(("line",a,b))
            if b:
                require(not self.active, "two selected antennas")
                self.active.add(a)
            else:
                self.active.discard(a)
            super().call(target)
        elif target == PIO_GET:
            require(a == 18, "unexpected polling input")
            self.polls += 1
            m[AL] = int(self.irq != 0 and self.polls >= self.irq)
        elif target == START:
            self.transfers += 1
            self.complete = self.transfers != self.stall
            addr = m[self.tx] & 255
            self.actions.append(("read",addr//2) if addr&1 else
                                ("write",addr//2,m[self.tx] >> 8))
            super().call(target)
        elif target == 0x2a0d:
            m[AL] = 0x1200  # opaque report state, never dereferenced here
        elif target == 0x8d0d:
            require(a in range(BUFFER+10,BUFFER+WORDS,350) and b == 0 and m[sp] == 350,
                    "unexpected startup clear")
            m[a:a+350] = [0]*350
        elif target == TIMER_CREATE:
            require((m[sp],m[sp+1]) == (1,CALLBACK), "unexpected timer callback")
            self.timer = (b*65536+a, m[sp+1])
            self.actions.append(("schedule",*self.timer))
            m[AL] = SCAN_TIMER
        elif target == TIMER_DELETE:
            self.actions.append(("delete",a))
            self.timer = None
        elif target == SCAN:
            # Stop at tag recognition. Exercise the real accepted-list copy
            # and count publication with synthetic records, never tag secrets.
            require(len(self.active)==1 and self.registers[DRIVE]&8, "antenna inactive")
            self.antenna = self.pins.index(next(iter(self.active)))
            self.selected_profile = {r:v for r,v in self.registers.items() if 0x28 <= r <= 0x39}
            self.scanned.append(self.antenna)
            self.actions.append(("scan",self.antenna))
            require(m[sp+1:sp+3] == [0,0], "unexpected scan options")
            if self.silent:
                require(not self.irq and not self.cards[self.antenna], "nonempty silent model")
                self.run(SCAN)
            else:
                self.accept(b, m[sp])
        elif target == 0x8d05:
            require(m[sp] == 10 and b == 0x6cfa and BUFFER+10 <= a <= BUFFER+WORDS-10,
                    "unexpected record copy")
            m[a:a+10] = m[b:b+10]
        elif target == 0x211e:
            require(a == 1 and m[0x6e1e:0x6e22] == [18,0x81,16,0xa3], "report framing")
            self.reports.append(bytes(v & 255 for v in m[0x6e22:0x6e31]))
        elif target == 0x2076:
            require(a == CONTEXT+2 and b == CONTEXT and not m[sp], "unexpected report end")
        else:
            super().call(target)

    def boot(self, version=0x18):
        m = self.mem
        self.initializing = True  # route the register bus through the synthetic reader
        self.registers = {0x7f:version}
        m[AL] = CONTEXT
        m[CONTEXT+3] = BUFFER
        m[BUFFER:BUFFER+WORDS] = [0xcafe]*WORDS
        m[BUFFER+WORDS] = 0xbabe
        self.run(BOOT)
        require(m[Y] == STACK and m[BUFFER+WORDS] == 0xbabe, "startup bounds")
        setup = ([("mode",p,0) for p in self.pins] + [("direction",p,1) for p in self.pins] +
                 [("line",p,0) for p in self.pins] +
                 [("mode",18,0),("pull",1<<18,3),("direction",18,0),
                  ("mode",20,0),("direction",20,1),("delay",2500),("read",0x7f)])
        require(self.actions[:len(setup)] == setup, "unexpected reader initialization")
        if version != 0x18:
            require(m[AL] == 0 and not self.events and self.actions == setup, "version failure")
            return
        require(m[AL] == 1 and self.events == CONFIG and not self.active, "startup profile")
        require(m[BUFFER:BUFFER+5] == [0]*5 and not any(m[BUFFER+10:BUFFER+WORDS]),
                "initial scan data")
        require(m[CONTEXT] == 0xa2 and m[CONTEXT+1] == 0, "startup request")

    def start_services(self, version, reader_off=False):
        # Continue from the stock startup call site to the application's GATT
        # registration request. Simulate the surrounding application state.
        m = self.mem
        m[Y] = STACK-9
        self.registers = {0x7f:version}
        self.initializing = True
        m[0x6d87] = 0
        self.run(0x5aa, 0x5ec)
        require(m[Y] == STACK-9 and self.registration == (281,0x6e63),
                "missing stock GATT database request")
        require(self.errors == ([0xe109] if version!=0x18 or reader_off else []), "startup error log")
        m[Y] = STACK

    def request(self, command, mask):
        m = self.mem
        self.actions.clear()
        self.scanned.clear()
        self.reports.clear()
        self.timer = None
        self.transfers = 0
        m[MESSAGE+5] = 8
        m[MESSAGE+6] = PAYLOAD
        m[PAYLOAD:PAYLOAD+8] = [command,mask]+[0]*6
        m[AL] = MESSAGE
        self.run(INCOMING)
        require(self.timer == (5000,CALLBACK) and m[CONTEXT+10] == SCAN_TIMER and
                m[CONTEXT:CONTEXT+2] == [command,mask] and m[CONTEXT+3] == BUFFER and
                m[Y] == STACK, "reader task registration")

    def expire(self, connected=True):
        m = self.mem
        m[AL] = SCAN_TIMER
        m[0x6de0] = 4 if connected else 0  # synthetic application state
        # The following word is the application's pending update flag.
        # Keep its initial value when sharing RAM with the updater test.
        boundary = m[BUFFER+WORDS]
        _, callback = self.timer
        self.timer = None
        self.run(callback)
        require(m[Y] == STACK and m[BUFFER+WORDS]==boundary, "callback bounds")

    def check_mask(self, mask, connected=True):
        self.request(0xa3, mask)
        self.expire(connected)
        want = [4-i for i in range(5) if mask & (1<<i)]
        clear = [("line",p,0) for p in self.pins]
        expected = [("schedule",5000,CALLBACK)]
        for slot in want:
            expected.extend(clear + [("line",self.pins[slot],1)])
            expected.extend(("write",addr,value) for addr,value in SETUP)
            expected.extend([("read",DRIVE),("write",DRIVE,0x8f),("delay",1500),
                             ("scan",slot),("read",DRIVE),("write",DRIVE,0x87)] + clear)
        require(self.actions == expected and self.scanned == want and not self.active and
                self.registers[DRIVE] == 0x87 and self.timer is None,
                "selection, radio gate or ordering changed")
        if not connected:
            require(not self.reports, "published after disconnection")
            return
        require(len(self.reports)==1, "missing summary")
        data = self.reports[0]
        for wire in range(5):
            if not mask & (1<<wire):
                # The corresponding two data octets can still hold the last ID.
                require(data[wire]==255, "unselected count")
                continue
            stack = self.cards[4-wire]
            start = BUFFER+10+wire*350
            require(data[wire]==len(stack) and
                    bytes(self.mem[start:start+len(stack)*10]) == b"".join(stack),
                    "record order changed")
            combined = 0
            for card in stack:
                combined ^= int.from_bytes(card[2:4],"big")
            require(data[5+2*wire:7+2*wire]==combined.to_bytes(2,"big"), "wrong card summary")

    def check_poll(self):
        for arrival, expected in ((0,0),(1,1),(6,1),(7,0),(8,0)):
            self.polls = 0
            self.irq = arrival
            self.mem[0x6cf1] = 0
            self.mem[AL] = 7
            self.run(WAIT_PIN)
            require(self.polls == min(arrival or 7,7) and self.mem[AL] == expected
                    and self.mem[Y] == STACK, "unrecognized IRQ timeout")


def check_profile(selected, cycle):
    """Compare PR03's eleven known pre-scan settings to the C driver's input.

    The remaining registers are synthetic. Register readback and tag replies
    are tested by the separate ordered replay in pr03_bus.py.
    """
    require(len(selected)==11, "unexpected number of known settings")
    require(0 < cycle.stat().st_size <= 65536 and cycle.stat().st_size%2 == 0,
            "unexpected profile trace length")
    state = {}
    handoffs = 0
    for addr,value in struct.iter_unpack("BB",cycle.read_bytes()):
        if addr & 1 and addr//2 in selected:
            state[addr//2] = value
        elif addr == 0 and value == 13:
            if not handoffs % 2:
                require(state == selected, "native scan and modeled Mode 3 settings differ")
            state.clear()
            handoffs += 1
    require(handoffs==34 and state==selected, "missing native mode readback")
    print("All eleven observed pre-scan settings matched 17 modeled Mode 3 handoffs.")


def check_antenna(apk, cycle=None):
    from copy import deepcopy
    test = AntennaReplay(apk)
    deepcopy(test).boot(0x1a)
    for version in (0x18,0x1a):
        deepcopy(test).start_services(version)
    for point in range(1,31):
        fault = deepcopy(test)
        fault.stall = point
        try:
            fault.start_services(0x18)
        except ValueError as exc:
            require(str(exc) == "game path exceeded its execution budget" and
                    fault.transfers == point and fault.registration is None and
                    fault.mem[0x6e12] == 1 and 0x151b in fault.visited,
                    "unexpected startup failure")
        else:
            raise ValueError("missing startup completion did not block registration")
    print("The GATT request was reached after both version replies, but none of 30 startup stalls.")
    test.boot()
    test.check_poll()
    test.irq = test.polls = 0
    silent = deepcopy(test)
    silent.silent = True
    silent.request(0xa3,4)
    silent.expire()
    require(silent.polls == 200 and silent.transfers == 22 and silent.scanned == [2]
            and not silent.active and silent.registers[DRIVE]==0x87 and
            silent.mem[BUFFER+7] == 0xa003 and silent.reports[0][:5]==bytes([255,255,0,255,255]),
            "unexpected no-response path")
    print("No simulated tag reply: 200 input polls, empty count, field and selectors released.")
    if cycle is not None:
        check_profile(silent.selected_profile, cycle)
    print("PR03 startup matched five selector outputs, input polling and 27 modeled register writes.")
    test.cards = [[bytes([i,k,0x52+k,i+1,1,2,3,4,5,k]) for k in range(i%3)] for i in range(5)]
    for mask in range(32):
        test.check_mask(mask)
    test.check_mask(31, connected=False)
    test.request(0xa1,4)
    test.expire()
    require(test.timer == (500,CALLBACK) and test.scanned == [2] and not test.reports,
            "repeat scan did not reschedule")
    test.expire()
    require(test.timer == (500,CALLBACK) and test.scanned == [2,2] and not test.active,
            "repeat scan left an antenna active")
    print("PR03 callback passed all 32 masks, 80 slot visits, disconnect and two repeat scans.")
    for point in range(1,23):
        failed = deepcopy(test)
        failed.silent = True
        failed.cards = [[] for _ in failed.pins]
        failed.request(0xa3,4)
        failed.stall = point
        try:
            failed.expire()
        except ValueError as exc:
            require(str(exc) == "game path exceeded its execution budget" and
                    failed.transfers == point and not failed.reports and
                    failed.active == {23} and failed.mem[0x6e12] == 1 and
                    not failed.mem[failed.done] and 0x151b in failed.visited,
                    "unexpected stop during selected-antenna replay")
        else:
            raise ValueError("missing peripheral completion did not block the scan")
    print("All 22 missing completions reached the stock wait limit with the center line still selected.")


class TargetMailbox(Replay):
    """Run three functions of our temporary XAP link, with no hardware access.

    Share synthetic RAM with PR03's nonblocking submission helper. Keep the
    two executables in different interpreters. The periphery model holds a
    completion until the requested poll. No boot or image editing.
    """
    DESCRIPTOR, VALUE = 0x500, 0x600
    SUBMIT, BUSY, LENGTH = 0x1507, 0x6e12, 0xe820

    def __init__(self, elf, run, apk):
        self.radio = PeripheralReplay(apk)
        self.mem = self.radio.mem
        self.visited = set()
        self.functions = {}
        self.variables = {}
        needed = {"stage_word","finish_word","transfer_word","slrc610_bus_lost"}
        for line in run("nm","-S","--defined-only",elf.name).splitlines():
            row = line.split()
            if len(row)!=4:
                continue
            start,size,kind,name = row
            if kind in ("T","t") and name in needed:
                self.functions[name] = (int(start,16),int(size,16))
            if kind in ("B","b") and name in ("box","submit_word","receive_word"):
                self.variables[name] = int(start,16)
        require(set(self.functions)==needed and len(self.variables)==3, "incomplete linked reader")
        ranges = [(start,start+size) for name,(start,size) in self.functions.items()
                  if name!="slrc610_bus_lost"]
        for line in run("objdump","-h",elf.name).splitlines():
            fields = line.split()
            if len(fields)>=6 and fields[1]==".text":
                size,base,offset = (int(fields[i],16) for i in (2,3,5))
                self.ops=instructions(elf.read_bytes()[offset:offset+2*size],base,ranges)
                break
        self.entry,self.stage,self.finish,self.lost = [self.functions[name][0] for name in
            ("transfer_word","stage_word","finish_word","slrc610_bus_lost")]
        m = self.mem
        m[self.variables["box"]] = self.DESCRIPTOR
        m[self.variables["submit_word"]] = self.stage
        m[self.variables["receive_word"]] = self.finish
        r = self.radio
        m[self.DESCRIPTOR:self.DESCRIPTOR+8] = [
            self.BUSY,r.done,r.tx,self.LENGTH,r.tx+11,r.rx,self.SUBMIT,0]
        require(len({self.entry,self.stage,self.finish,self.lost,self.SUBMIT})==5,
                "ambiguous call target")

    def indirect(self, target):
        r,m = self.radio,self.mem
        if target == self.SUBMIT:
            require(not r.packed and not m[self.BUSY] and not m[r.done], "unexpected submit")
            # The synthetic platform already granted ownership of this bus.
            r.run(self.SUBMIT)
            require(m[AL]==1 and m[self.BUSY]==1, "native start failed")
            if self.delay:
                self.pending = m[r.done]
                m[r.done] = 0
        elif target == self.stage:
            self.run(target)
        elif target == self.finish:
            self.polls += 1
            if self.delay and self.polls==self.delay:
                m[r.done] = self.pending
            self.run(target)
        else:
            raise ValueError("unexpected reader callback")

    def call(self, target):
        require(target==self.lost, "unexpected reader import")
        self.faulted = True  # observed call, no native service transition

    def exchange(self, address, write, value, delay=0, unavailable=False, occupied=0):
        r,m = self.radio,self.mem
        self.faulted = False
        r.packed.clear()
        r.complete = not unavailable
        r.response = value if not write else 255
        self.delay,self.polls,self.pending = delay,0,0
        m[self.BUSY],m[r.done] = int(occupied==1),int(occupied==2)
        m[r.tx],m[self.LENGTH],m[r.tx+11] = 0xa55a,0xffff,0xffff
        m[Y],m[AL],m[AH],m[STACK] = STACK,address,int(write),self.VALUE
        m[self.VALUE-1:self.VALUE+2] = [0xcccc,value if write else 0xdead,0xdddd]
        self.run(self.entry)
        require(m[Y]==STACK and m[self.VALUE-1]==0xcccc and m[self.VALUE+1]==0xdddd,
                "linked transfer bounds")
        if occupied:
            require(not r.packed and not m[AL] and self.faulted and not self.polls and
                    m[r.tx]==0xa55a and m[self.LENGTH]==m[r.tx+11]==0xffff and
                    m[self.BUSY]==int(occupied==1) and m[r.done]==int(occupied==2),
                    "changed existing ownership")
            return
        request = address*2 + int(not write) + ((value if write else 255)<<8)
        require(r.packed == [request], "linked request differed")
        if unavailable:
            require(not m[AL] and self.faulted and self.polls==1024 and m[self.BUSY]==1 and
                    not m[r.done] and m[self.VALUE]==(value if write else 0xdead),
                    "linked timeout failed")
            return
        require(m[AL]==1 and m[self.VALUE]==value and not self.faulted and
                self.polls==max(1,delay) and not m[self.BUSY] and not m[r.done],
                "linked reply or acknowledgement differed")
        r.io.acknowledge(m[r.done])


    def transfer(self, address, write, value):
        self.exchange(address, write, value)


class DiscoveryReplay(AntennaReplay):
    """Insert one preclassified synthetic tag while the native slot is active.

    Execute the compiled transfer and decoder in their own reference links.
    The test supplies discovery timing, classification and record prefix.
    No assumptions about a physical stack or a shared binary layout.
    """

    def accept(self, count, buffer):
        if self.antenna==self.selected:
            trace,memory,profile = self.discovery
            require(self.active=={self.pins[self.selected]} and
                    len(self.selected_profile)==11 and
                    all(profile.get(k)==v for k,v in self.selected_profile.items()),
                    "antenna or starting reader settings changed")
            # The final, read-only window has already been validated by
            # replay_cycle. Derive the record from its replies, not game.bin.
            replies = []
            frame = bytearray()
            for addr,value in struct.iter_unpack("BB",trace):
                reg,read = divmod(addr,2)
                self.driver.transfer(reg,not read,value)
                if read and reg==5:
                    frame.append(value)
                elif (addr,value)==(0,0):
                    require(frame and not frame[0], "no discovery reply")
                    replies.append(bytes(frame[2:]))
                    frame.clear()
            require(not frame and len(replies)==16 and replies[0]==replies[-1] and
                    replies[1][:8]==replies[0] and b"".join(replies[2:-1])==memory and
                    memory[4:6]==bytes([3,45]) and memory[-1]==0xfe,
                    "inconsistent inventory or Type 5 memory")
            # Model the native caller's two prefix words separately. A bad
            # record must never reach PR03's accepted-list copy.
            data = memory[6:-1]
            if self.damaged:
                data = data[:-1]+bytes([data[-1]^1])
            record = self.decoder.decode(7,data,[0xaa,0],len(data),not self.damaged,replies[0])
            if record is not None:
                self.cards[self.selected].append(record)
            self.windows += 1
        super().accept(count,buffer)

    def check(self, discovery, driver, decoder, reference):
        self.discovery,self.driver,self.decoder = discovery,driver,decoder
        self.windows = 0
        self.boot()
        for self.selected in range(5):
            for self.damaged in (False,True):
                self.cards = [[] for _ in self.pins]
                self.check_mask(31)
                offset = 2+self.selected*4*39
                expected = reference[offset:offset+39]
                stack = self.cards[self.selected]
                require(stack==([] if self.damaged else [expected[19:29]]) and
                        self.reports==[bytes(15) if self.damaged else expected[:15]],
                        "wrong slot, stale report or identity")
        require(self.windows==10, "wrong number of selected-slot callbacks")
        print("Native A3 callback, linked mailbox and decoder passed all five slots,")
        print("including a damaged record after each valid one. No field or selector left active.")


def check_target_mailbox(elf, run, stock, fixtures=None, decoder=None, timeout_check=None):
    driver = TargetMailbox(elf, run, stock)
    if fixtures and (fixtures/"reader-cycle.bin").is_file():
        from pr03_bus import replay_cycle
        discovery = replay_cycle(driver, fixtures/"reader-cycle.bin")
        require(decoder is not None, "missing linked decoder")
        DiscoveryReplay(stock).check(discovery,driver,decoder,(fixtures/"game.bin").read_bytes())
        print("Linked XAP2+ mailbox completed the ordered writer and discovery replay.")
    for write in (False,True):
        for addr in (0,2,4,5,6,7,10,0x28,0x33,0x48,0x5f,0x7f):
            for value in (0,1,0x55,0x80,0xff):
                driver.exchange(addr,write,value)
        for delay in (2,1024):
            driver.exchange(5,write,0x88,delay=delay)
        for existing in (1,2):
            driver.exchange(5,write,0x88,occupied=existing)
        driver.exchange(5,write,0x88,unavailable=True)
        if timeout_check:
            timeout_check(driver)
            # A timed-out transaction is still outstanding. Start a fresh
            # independent fixture rather than reusing the affected bus.
            if not write:
                require(0x151b not in driver.radio.visited, "unexpected synchronous wait")
                driver = TargetMailbox(elf, run, stock)
    require(0x151b not in driver.radio.visited, "unexpected synchronous wait")
    print("XAP2+ mailbox passed 120 register vectors, four delayed replies, four ownership checks "
          "and two 1024-poll timeouts with PR03 submission.")


if __name__ == "__main__":
    if len(sys.argv) not in (2,3):
        sys.exit("Supply the verified local Golden APK for an offline reader replay")
    check_antenna(*map(Path,sys.argv[1:]))
