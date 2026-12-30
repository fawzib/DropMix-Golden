"""Offline writer timer test in the combined XAP2+ application replay.

The simulated platform provides the inventory, clock, pin samples and decoded
frames. No access to a physical board, radio, phone or persistent storage.
"""
from copy import deepcopy
import zlib

from pr03_antenna import DELAY, SELECT, TIMER_CREATE, PIO_GET, BUFFER, DRIVE, SCAN, CALLBACK
from pr03_button import BUTTON_GET
from pr03_lights import StatusRequest
from pr03_play import AH, AL, Y, STACK, DESC, REQ, PRINTS, DETAILS, Replay, instructions, require
from pr03_update import ACCESS, READ, WRITE, CURRENT, COMPLETE, REMOTE, PIN_SET

TIMED_BODIES = set("""
board_game_open board_game_discover_v board_game_end game_clock fresh_game
poll_v geometry_v same_target_v replacement_identity expired golden_expired golden_tick golden_light release_frames fresh current_owner inventory
mapped_eligible snapshot read_v read_mapped read_block read_many permitted_v exchange
target_block target_matches staged_matches write_v write_block golden_read_ndef golden_mapped_id
golden_read_compact payload golden_slix2
""".split())

# Synthetic inputs for a single authorized mapped Type 5 sticker.
UID = [1,2,3,4,5,6,2,0xe0]
HEADER = [0xe1,0x40,6,0]
BLANK = HEADER+[3,0,0xfe]+[0]*45
INVENTORY = 0x7101


def sticker(card):
    payload = b"DMXG\x01\x00"+card.to_bytes(2,"big")
    data = b"\xd2\x1e\x0capplication/vnd.dropmix.golden"+payload
    return HEADER+[3,45,*data,*zlib.crc32(payload).to_bytes(4,"big"),0xfe]


class StickerFrames:
    playing = False

    def copy_struct(self,src,dst,count):
        if count==3 and (self.playing or self.firing) and self.mem[Y]<=dst<=STACK-3:
            require(0x6fd2<=src<=self.symbol["golden_pr03_bss"]-3 and
                    self.mem[src:src+3]==[0x26,1,0],"unexpected inventory constant")
            self.mem[dst:dst+3] = self.mem[src:src+3]
            return
        super().copy_struct(src,dst,count)

    def frame(self):
        m,sp,s = self.mem,self.mem[Y],self.symbol
        tx,n,rx,capacity = m[AL],m[AH],m[sp],m[sp+1]
        # The survey keeps only the invariant three-byte inventory in
        # .rodata. All variable commands and every reply stay on the stack.
        if n==3 and "golden_pr03_approve_v" in s:
            require(s["after_program"]<=tx<=s["golden_pr03_bss"]-3 and
                    m[tx:tx+3]==[0x26,1,0],"bad static inventory frame")
        else:
            require(sp<=tx<=STACK-n,"invalid command buffer")
        require(self.present and (self.playing or self.firing) and tx==m[s["pending_frame"]] and
                n==m[s["pending_length"]] and sp<=rx<=STACK-capacity,
                "out-of-window frame")
        cmd = m[tx:tx+n]
        if cmd==[0x26,1,0]:
            require(capacity==10, "inventory reply buffer")
            m[rx:rx+10] = [0,0,*UID]
            m[AL] = 10
            return
        if cmd==[0x22,0x2b,*UID]:
            require(capacity==15, "system information reply buffer")
            m[rx:rx+15] = [0,15,*UID,0,0,12,3,1]
            m[AL] = 15
            return
        require(cmd[2:10]==UID and len(cmd)>10 and 0<=cmd[10]<13,
                "unexpected sticker or block")
        start = 4*cmd[10]
        if cmd[:2]==[0x62,0x20]:
            require(n==11 and capacity==6, "wrong addressed read")
            reply = [0,0,*self.storage[start:start+4]]
            self.block_reads += 1
        else:
            require(cmd[:2]==[0x22,0x21] and n==15 and capacity==2 and start>=4 and
                    self.phase()==4 and not self.button, "unexpected write")
            self.writes.append(cmd[10])
            if cmd[10]!=self.drop_block:
                self.storage[start:start+4] = cmd[11:15]
            reply = [0]
        m[rx:rx+len(reply)] = reply
        m[AL] = len(reply)


class ScanModel(StickerFrames):
    """Drive the stock scan timer with the same modeled tag as the writer.

    The test only supplies decoded RF replies and observes the active
    antenna. All slot addresses and the publication decision come from
    the replayed application and the compiled adapter.
    """
    failure = None

    def call(self,target):
        m,sp,s = self.mem,self.mem[Y],self.symbol
        if self.playing and target==s["golden_csr_now"] and self.failure=="timeout" and len(self.frames)==16:
            m[AH],m[AL] = 0,359
        elif self.playing and target in (s["pr03_power_reader"],0x1b40):
            require(m[AL]==0 and m[s["reader_fault"]],"unexpected power request in scan")
            self.run(target)
        elif self.playing and target==PIN_SET and m[AL]==20:
            require(not m[AH] and self.failure in ("fault","drive"),"unexpected reader output")
            self.power_off += 1
        elif self.playing and target==SCAN:
            slot = self.pins.index(next(iter(self.active)))
            self.silent = not self.cards[slot]
            super().call(target)
        elif self.playing and target in (s["memset"],s["memcpy"]):
            dst,src,n = m[AL],m[AH],m[sp]
            work = s["state"]+82  # Golden.work on the mapped XAP build
            if target==s["memset"]:
                frame_words=8 if "golden_pr03_approve_v" in s else 7
                require(not src and (sp<=dst<=STACK-n and n in (frame_words,10,11,12) or
                        dst==work and n==52 or dst==s["game"]+10 and n==5),
                        f"unexpected discovery clear {dst:x}/{n}")
                m[dst:dst+n] = [0]*n
            elif src==0x6cfa:
                super().call(target)
            else:
                magic = (n==4 and 0x6fd2<=src<=s["golden_pr03_bss"]-4 and
                         sp<=dst<=STACK-4 and m[src:src+4]==list(b"DMXG"))
                # The packed survey compares a freshly encoded TLV with
                # the readback. Only its fixed 30-byte MIME type may be
                # copied into that position in a complete stack image.
                mime = ("golden_pr03_approve_v" in s and n==30 and
                        0x6fd2<=src<=s["golden_pr03_bss"]-n and sp<=dst-9<=STACK-52 and
                        m[dst-5:dst]==[3,45,0xd2,30,12] and m[src:src+n]==sticker(0)[9:39])
                require(magic or mime or sp<=src<=STACK-n and (sp<=dst<=STACK-n and 0<n<=52 or
                        n==4 and dst in range(work,work+52,4) or
                        n==10 and dst==BUFFER+10+(4-self.antenna)*350),
                        f"unexpected discovery copy {src:x}/{dst:x}/{n}")
                m[dst:dst+n] = m[src:src+n]
        else:
            super().call(target)

    def indirect(self,target):
        s = self.symbol
        if self.playing and target in (s["golden_pr03_current"],s["current_owner"]):
            self.run(target)
        elif self.playing and target==s["golden_pr03_window"]:
            require(self.active=={self.pins[self.antenna]} and self.registers[DRIVE]==0x8f and
                    self.mem[s["pr03_wire"]]==4-self.antenna, "discovery left selected antenna")
            self.frames.append(self.antenna)
            if self.antenna!=self.slot or self.failure=="no reply":
                require(self.mem[self.mem[AL]:self.mem[AL]+self.mem[AH]]==[0x26,1,0],
                        "unexpected frame outside the modeled tag")
                self.mem[AL] = 0
                return
            self.frame()
            if self.failure and self.frames.count(self.slot)==16:
                # Change one input as the last inventory response arrives.
                m = self.mem
                if self.failure=="changed":
                    m[m[m[Y]]+2] ^= 1
                elif self.failure=="link":
                    m[s["pr03_game_cid"]] += 1
                elif self.failure=="fault":
                    # No subsequent bus operation can complete. Require the
                    # exit to use independent output and selector calls.
                    self.stall = self.transfers+1
                    m[AH],m[AL] = 0,9
                    self.run(s["board_reader_fault"])
                    m[AL] = 0
        else:
            super().indirect(target)

    def scan_sticker(self,storage,slot,card,full=False,uid=UID,mode=0):
        self.slot = slot
        self.storage = storage.copy()
        self.playing = self.present = True
        self.irq = self.polls = self.block_reads = self.power_off = 0
        self.frames = []
        self.writes = []
        wire = 4-slot
        start = BUFFER+10+wire*350
        m = self.mem
        m[start:start+350] = [0xabab]*350
        selected = [4,3,2,1,0] if full else [slot]
        require(mode in (0,0x80,0xa0,0xc0,0xe0),"unknown game scan mode")
        self.request(0xa3,mode | (31 if full else 1<<wire))
        self.expire()
        self.check_bounds()
        self.silent = self.playing = self.present = False
        require(not self.active and not self.writes and self.storage==storage and
                self.timer is None and not m[self.symbol["game_scan"]],
                "slot not released or sticker mutated")
        if self.failure=="drive":
            require(not self.reports and self.scanned==[slot] and self.power_off==1 and
                    self.transfers==20 and m[BUFFER+wire]==0 and m[BUFFER+5+wire]==0xa003 and
                    m[start:start+350]==[0xabab]*350,"unexpected game response after bad drive")
            return None
        if self.failure=="fault":
            visited = selected[:selected.index(slot)+1]
            require(not self.reports and self.scanned==visited and self.power_off==1 and
                    self.transfers==22*len(visited)-2 and self.transfers+1==self.stall and
                    m[BUFFER+wire]==0 and m[BUFFER+5+wire]==0xa003 and
                    m[start:start+350]==[0xabab]*350, "fault touched bus, slot or report")
            return None
        require(self.scanned==selected and self.registers[DRIVE]==0x87 and not self.power_off and
                self.polls==200*len(selected) and self.transfers==22*len(selected),
                "field or selection sequence changed")
        want = [0,0,card>>8,card&255,*uid[5::-1]] if card else []
        require(m[BUFFER+wire]==int(bool(card)) and m[BUFFER+5+wire]==(0 if card else 0xa003)
                and m[start:start+350]==want+[0xabab]*(350-len(want)),
                "incorrect native sticker publication")
        require(len(self.reports)==1 and self.reports[0][:5]==bytes(
                int(bool(card)) if w==wire else (0 if full else 255) for w in range(5)) and
                self.reports[0][5+wire*2:7+wire*2]==card.to_bytes(2,"big"), "wrong native report")
        if card:
            groups=getattr(getattr(self,"device",None),"groups",[])
            require(groups in ([],[1,7]),"unexpected grouped playback range")
            count=6 if groups else 16
            require(self.frames==[p for p in selected for _ in range(count if p==slot else 1)]
                    and self.block_reads==13, "incomplete discovery")
        return bytes(m[start:start+10]) if card else None


def check_slot_paths(source,verify_update):
    """Exercise removal, a stored stack and failure at the last inventory."""
    scan = deepcopy(source)
    image = sticker(22)
    # An ordinary game connection is sufficient. The two padding words
    # after BoardIO must have no effect on discovery or the reported ID.
    scan.mem[scan.platform+11:scan.platform+13] = [0xabcd,0x4321]
    scan.scan_sticker(image,2,22)
    bad = image.copy()
    bad[48] ^= 1
    for data in (BLANK,bad,sticker(65535)):
        scan.scan_sticker(data,2,0)
        require(scan.frames,"unexercised invalid record")
    for failure in ("no reply","changed","timeout","link"):
        failed = deepcopy(scan)
        failed.failure = failure
        failed.scan_sticker(image,2,0)
        require(len(failed.frames)==(1 if failure=="no reply" else 16),
                "failure missed its target frame")
    # A negative control restores only the stock field-off call. A dead
    # reader can then stall the scan even after discovery reports a fault.
    stuck = deepcopy(scan)
    stuck.failure = "fault"
    stuck.visited.clear()
    stuck.ops.update(instructions(stuck.raw,stuck.base,[(0x1633,0x1635)]))
    try:
        stuck.scan_sticker(image,2,0)
    except ValueError as exc:
        require("execution budget" in str(exc) and 0x151b in stuck.visited and
                stuck.stall==stuck.transfers==21 and stuck.active=={stuck.pins[2]},
                "wrong negative control for reader fault")
    else:
        raise ValueError("missing native field-off wait")
    for slot in range(5):
        failed = deepcopy(scan)
        failed.failure = "fault"
        failed.scan_sticker(image,slot,0,full=True)
        require(failed.mem[scan.symbol["reader_fault"]] and not failed.live_owner(),
                "injected reader fault failed to revoke the owner")
        failed.request(0xa3,31)
        failed.expire()
        require(not failed.scanned and not failed.transfers and not failed.reports,
                "faulted reader received another scan")
        failed.check_bounds()
        verify_update(failed)

    # An accepted original stack never invokes the new branch, even when
    # the modeled sticker would be readable at that same location.
    scan.cards[2] = [bytes([0xaa,i,0,100+i,1,2,3,4,5,i]) for i in range(2)]
    scan.playing = scan.present = True
    scan.frames.clear()
    scan.visited.clear()
    scan.check_mask(4)
    require(not scan.frames and scan.symbol["golden_pr03_empty"] not in scan.visited,
            "sticker displaced native records")
    scan.cards[2] = []
    scan.request(0xa1,4)
    for card in (22,0,189):
        scan.storage = sticker(card) if card else BLANK.copy()
        scan.expire()
        require(scan.timer==(500,CALLBACK) and not scan.active and not scan.reports and
                scan.mem[BUFFER+2]==int(bool(card)) and
                (not card or scan.mem[BUFFER+712:BUFFER+714]==[0,card]),
                "recurring scan retained a removed card or stopped")
        scan.check_bounds()
    print("PR03 slot replay passed automatic discovery, native stack, repeated scan,")
    print("removal, bad records, missing or changed tag, timeout, lost owner and reader fault.")
    print("Blocked the native field-off stall and checked updater routing at all five slots.")


class TimerModel(StickerFrames):
    def load(self, source, slot):
        self.actions.clear()
        self.start(ram=source.mem.copy())
        self.ops.update({pc:ins for pc,ins in source.ops.items() if BUTTON_GET<=pc<0x27f9
                         or DELAY<=pc<0x1bee or SELECT<=pc<0x1cb4
                         or 0x1507<=pc<0x1518 or 0x3c2f<=pc<0x3c37})
        self.pins = source.pins
        self.lamp = self.lamp_fault = None
        self.light_packets = []
        self.now = 9
        self.button = self.present = self.firing = False
        self.slot = slot
        self.playing = False
        self.drop_block = None
        self.storage = BLANK.copy()
        self.writes = []
        self.lights = []
        self.scans = self.block_reads = self.samples = 0

    def begin(self, source, card, slot, previous=0, start=9):
        self.load(source,slot)
        self.now = start
        if previous:
            self.storage = sticker(previous)
        self.command([1,1,0,0,0,1,card>>8,card&255,slot])
        require(self.actions==[("exclusive",1),"schedule"] and self.phase()==1,
                "writer did not enter placement")

    def phase(self):
        return self.mem[self.symbol["state"]]

    def call(self,target):
        m,sp,s = self.mem,self.mem[Y],self.symbol
        if self.lamp and self.lamp.call(self,target):
            return
        if target==s["golden_csr_now"]:
            m[AH],m[AL] = self.now>>16,self.now&65535
        elif target==BUTTON_GET:
            self.run(target)
        elif target==PIO_GET:
            require(m[AL]==15, "expected DropMix switch")
            m[AL] = int(not self.button)
            self.samples += 1
        elif target==TIMER_CREATE and self.firing and m[sp+1]==s["expired"]:
            require(m[sp]==1 and m[AL]==20000 and not m[AH] and not m[s["timer"]],
                    "bad writer timer rearm")
            self.actions.append("schedule")
            m[AL] = 88
        elif target in (s["__umodhi3"],s["__udivhi3"]):
            a,b = m[AH]*65536+m[AL],m[sp]*65536+m[sp+1]
            require(b in (500,1000), "unexpected cue arithmetic")
            value = a%b if target==s["__umodhi3"] else a//b
            m[AH],m[AL] = divmod(value,65536)
        elif target in (s["memset"],s["memcpy"]):
            dest,src,n = m[AL],m[AH],m[sp]
            state = s["state"]
            require(0<n<=186 and (sp<=dest<=STACK-n or state<=dest<=state+186-n or
                    (self.playing and (dest==s["game"]+10 and n==5 or dest==DESC+2 and n==8))),
                    f"writer copy outside stack or controller {dest:x}/{n}")
            if target==s["memset"]:
                require(not src,"unexpected fill")
                m[dest:dest+n] = [0]*n
            else:
                require(sp<=src<=STACK-n or state<=src<=state+186-n or
                        0x6fd2<=src<=s["golden_pr03_bss"]-n, "unknown writer source")
                m[dest:dest+n] = m[src:src+n]
        else:
            super().call(target)

    def indirect(self,target):
        m,sp,s = self.mem,self.mem[Y],self.symbol
        if target in {s[k] for k in ("sample","golden_pr03_current","current_owner",
                                     "inventory","read_v","write_v")}:
            self.run(target)
        elif target==INVENTORY:
            self.scans += 1
            p = m[AL]
            require(sp<=p<=STACK-60 and m[p:p+60]==([4]+[0]*11)*5, "missing five fields")
            m[p:p+60] = [0]*60
            if self.present:
                base = p+12*self.slot
                m[base:base+12] = [12,*UID,256 if getattr(self,"device",None) else 52,1,8]
            m[AL] = 1
        elif target==s["golden_pr03_window"]:
            self.frame()
        elif target==s["golden_pr03_light"]:
            require(not self.lamp,"nested lamp request")
            self.lamp = StatusRequest(self)
            self.run(target)
            self.lamp.finish(self)
            self.lamp = None
        elif self.lamp and target==m[s["golden_pr03_radio"]]:
            self.lamp.owns(self)
        else:
            super().indirect(target)

    def play(self,record,card):
        m,s = self.mem,self.symbol
        require(not self.phase() and not m[s["timer"]],"playback during write")
        self.storage = record.copy()
        self.playing = self.present = True
        writes = self.writes.copy()
        m[DESC-1:DESC+11] = [0xabcd,0xaa,0,*([0xcc]*8),0xedcb]
        self.run(s["board_game_open"])
        high,low = m[AH],m[AL]
        require(high or low,"missing game scan")
        m[STACK] = DESC
        self.run(s["board_game_discover_v"])
        valid = bool(m[AL])
        data = [card>>8,card&255,*UID[5::-1]] if card else [0xcc]*8
        require(valid==bool(card) and m[DESC-1:DESC+11]==[0xabcd,0xaa,0,*data,0xedcb]
                and self.writes==writes and m[Y]==STACK,"incorrect game record")
        m[AH],m[AL] = high,low
        self.run(s["board_game_end"])
        self.playing = False
        return bytes(m[DESC:DESC+10]) if valid else None

    def tick(self,down=False,delta=20):
        m,s = self.mem,self.symbol
        self.now = (self.now+delta)&0xffffffff
        self.button = down
        self.firing = True
        before = self.samples
        m[AL] = m[s["timer"]]
        require(m[AL]==88, "missing writer timer")
        self.run(s["expired"])
        self.firing = False
        require(self.samples==before+1 and m[Y]==STACK and not m[s["in_tick"]] and
                m[s["timer"]]==(88 if self.phase() else 0), "unexpected writer return")
        return self.phase()


def check_writer_timer(stock,source,parent,vectors=None):
    class Timed(TimerModel,parent):
        pass

    trial = Timed(stock,source)
    receiver = Timed(stock,source)

    def prepare(card,slot,previous=0,start=9):
        trial.begin(source,card,slot,previous,start)
        require(trial.tick()==1 and trial.scans==1 and not trial.writes and
                trial.lights==[(1,48)],"empty field or blue indication changed")
        trial.present = True
        require(trial.tick()==2 and trial.block_reads==13 and not trial.writes and
                trial.lights[-1]==(3,57),"preview failed")
        trial.event(ACCESS,61,READ)
        state = trial.log[-1][2]
        require(state[6:15]==(2,0,slot,8,card>>8,card&255,previous>>8,previous&255,
                               int(not previous)), "unexpected preview fields")
        trial.command([1,3,0,0,0,1,previous>>8,previous&255,2 if previous else 1])
        require(trial.tick()==3 and trial.lights[-1]==((2,65) if previous else (1,255))
                and not trial.writes,"write without a button press")

    def confirm():
        require(trial.tick(True)==3 and trial.tick(False,60)==4 and
                not trial.writes and trial.lights[-1]==(2,255),"press did not enter write")

    def complete(card,slot,previous=0,start=9):
        prepare(card,slot,previous,start)
        confirm()
        for step in range(13):
            if trial.tick()==5:
                break
        require(trial.phase()==5 and trial.lights[-1][0]==3 and trial.tick()==6 and
                trial.mem[trial.symbol["state"]+1]==4 and trial.lights[-1]==(4,255) and
                trial.storage==sticker(card),"expected a verified sticker")
        require(trial.writes[0]==trial.writes[-1]==1 and
                trial.writes[1:-1]==sorted(set(trial.writes[1:-1])) and
                (previous or trial.writes==[1,*range(2,13),1]),"unsafe block order")
        require(trial.tick(delta=1200)==0 and trial.actions[-1]==("exclusive",0),
                "writer did not return to game")
        receiver.load(source,slot)
        record = receiver.play(trial.storage,card)
        require(not receiver.writes and receiver.block_reads==13,"receiver altered sticker")

        return record

    # The timer supplies an 8-bit level through a split XAP argument.
    # Compare every level and position to the independent packed layout.
    for slot in range(5):
        trial.begin(source,22,slot)
        m,s = trial.mem,trial.symbol
        trial.firing = True
        m[Y] = STACK-2
        for color in range(6):
            for level in range(256):
                m[AL],m[AH] = slot,color
                m[STACK-2:STACK] = level,level//2
                trial.indirect(s["golden_pr03_light"])
                require(m[Y]==STACK-2 and not trial.lamp,"unbalanced light frame")
        for index,color in ((5,1),(0,6),(0xffff,1),(0,0xffff)):
            m[AL],m[AH] = index,color
            before = StatusRequest.port(trial)
            trial.run(s["golden_pr03_light"])
            require(m[Y]==STACK-2 and before==StatusRequest.port(trial),
                    "invalid cue changed a peripheral")
        require(len(trial.light_packets)==6*256,"missing or extra display transfer")
        m[Y] = STACK
        trial.firing = False
    print("All 7680 position, color and level combinations matched the packed status model.")

    # A failed light operation must stop a write just as a reader fault
    # would. Keep the entire outstanding payload across an updater handoff.
    for fault in ("busy","stale","late","loss1","loss2","timeout","malformed","loss3"):
        for writing in (False,True):
            if writing:
                prepare(22,2)
                confirm()
            else:
                trial.begin(source,22,2)
            trial.lamp_fault = fault
            packets = len(trial.light_packets)
            issued = fault in ("timeout","malformed","loss3")
            require(trial.tick()==6 and trial.writes==([1] if writing else []) and
                    len(trial.light_packets)==packets+issued and
                    trial.mem[trial.symbol["state"]+1]==(3 if writing else 1),
                    f"light failure did not stop writer at {fault}")
            pending = StatusRequest.port(trial)
            for accepted in (False,True):
                app = parent(stock,source)
                app.start(accepted=accepted,busy=bool(pending[0]),ram=trial.mem.copy())
                for event in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
                    app.event(*event)
                    require(StatusRequest.port(app)==pending, "updater changed light request")
                require(app.log[-1]==("reset request" if accepted else "ordinary"),
                        "light fault lost stock handoff")
            require(trial.tick(delta=1200)==0 and trial.actions[-1]==("exclusive",0) and
                    len(trial.light_packets)==packets+issued and trial.writes==([1] if writing else [])
                    and StatusRequest.port(trial)==pending,"late timer touched failed light request")
    print("16 lamp faults preserved the mailbox and control through 32 updater outcomes.")
    complete(22,2)
    scan = deepcopy(source)
    trial.play(trial.storage,22)
    bad = trial.storage.copy()
    bad[48] ^= 1
    receiver.play(bad,0)
    complete(189,3,22)
    require(trial.writes==[1,11,12,1],"overwrite did not skip unchanged body blocks")
    complete(22,0,start=0xfffffff0)

    prepare(189,1)
    require(trial.tick(True)==3 and trial.tick(True,2000)==6 and
            not trial.writes and trial.lights[-1]==(5,255),"long hold did not cancel")
    prepare(22,3)
    confirm()
    trial.drop_block = 11
    for _ in range(13):
        if trial.tick()==7:
            break
    require(trial.phase()==7 and trial.mem[trial.symbol["state"]+1]==3 and
            trial.lights[-1][0]==5 and trial.writes.count(1)==1 and
            trial.storage[4:8]==BLANK[4:8],"failed block was published")
    receiver.play(trial.storage,0)
    for stop in ("peer","update"):
        prepare(22,4)
        confirm()
        require(trial.tick()==4 and trial.writes==[1],"missing length invalidation")
        if stop=="peer":
            trial.event(REMOTE)
            require(trial.tick()==6 and trial.lights[-1]==(5,255) and
                    trial.mem[trial.symbol["state"]+1]==3,"disconnect did not abort")
        else:
            shutdown = parent(stock,source)
            shutdown.start(accepted=True,ram=trial.mem)
            shutdown.event(ACCESS,CURRENT,READ)
            shutdown.event(ACCESS,CURRENT,WRITE)
            require(shutdown.actions==["cancel",("exclusive",0)] and
                    not trial.mem[trial.symbol["timer"]],"update did not stop active writer")
            # Deliver an already queued timer before confirming disconnect.
            trial.mem[AL] = 88
            trial.run(trial.symbol["expired"])
            require(trial.mem[Y]==STACK and not trial.mem[trial.symbol["timer"]],
                    "stale callback rearmed writer")
            shutdown.event(COMPLETE)
            require(shutdown.log[-1]=="reset request","stock handoff stopped")
        require(trial.writes==[1],"write after link loss or update")
    print("Compiled timer passed blank, overwrite, fresh play, bad record, clock wrap,")
    print("hold, missing body block, peer close and accepted update during a write.")
    if vectors is None:
        return
    raw = (vectors/"vectors.bin").read_bytes()
    reference = (vectors/"game.bin").read_bytes()
    require(len(raw)==440*318 and len(reference)==440*782,"unexpected catalog vectors")
    # Point the original A4/A5 formatters at the live scan memory.
    # The synthetic request descriptor is outside both program areas.
    game = Replay(stock)
    require(scan.mem[0x650b:0x6515]==game.mem[0x650b:0x6515],
            "writer damaged PR03 list format tables")
    game.mem = scan.mem
    game.scan_base = BUFFER
    seen = set()
    for index in range(440):
        row = raw[index*318:(index+1)*318]
        card = int.from_bytes(row[:2],"big")
        expected = HEADER+list(row[6:54])
        base = 782*index
        require(card and card not in seen and row[:2]==reference[base:base+2] and
                expected==sticker(card),"inconsistent Java sticker input")
        seen.add(card)
        for slot in range(5):
            record = complete(card,slot)
            require(trial.storage==expected,"writer differs from Java record")
            # Portable discovery preserves the supplied two-byte prefix.
            # The PR03 callback creates its own record with zero padding.
            published = scan.scan_sticker(trial.storage,slot,card,full=True)
            require(record[:2]==bytes([0xaa,0]) and published==bytes(2)+record[2:],
                    "native slot differs from independent controller read")
            game.mem[REQ+3],game.mem[REQ+11] = BUFFER,DESC
            summary = scan.reports[0]
            details = game.report(DETAILS)
            ids = game.report(PRINTS)
            off = base+2+slot*4*39
            require(details==published and
                    summary+ids+bytes(2)+record+bytes(10)==reference[off:off+39],
                    f"incorrect game report at card {card} slot {slot}")
    print("XAP timer wrote, verified and rediscovered all 440 IDs across all five slots.")
    print("All 2200 native scans passed A3, A4 with zero padding, and A5 against the catalog fixtures.")
