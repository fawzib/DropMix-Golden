"""Offline handoff replay for the verified Settings PR03 application only.

Exercise the application event dispatcher and stop at public API boundaries.
No device, file writes, real update payloads, persistent state or bootloader.
The application selection result is a fixture. This cannot prove restoration.
"""
from pathlib import Path
import sys

from pr03_antenna import PIN_SET, TIMER_CREATE, TIMER_DELETE
from pr03_play import AL, AH, STACK, Y, Replay, check_pr03, instructions, require

# SDK event codes and access flags checked by the A05 build in xap_objects.py.
ADD_DB = 0xa80
ACCESS, LOCAL, REMOTE, COMPLETE = 0xa9c, 0xa85, 0xa86, 5
READ, WRITE = 0x8001, 0xc002
EXTENSION = (59, 61)
CURRENT = 49
EVENT, CID = 0x400, 7  # synthetic memory and connection
PROCESS, ROUTE, CLOSE = 0xace, 0x836, 0x8ab
READ_OTA, WRITE_OTA, IN_RANGE = 0xdb0, 0xded, 0xe98
REPLY, DISCONNECT, SAVE, SLEEP, RESET = 0xb07e, 0xaf5a, 0xef64, 0xe11b, 0xe4a0
UPDATE_API = {REPLY:"GattAccessRsp", DISCONNECT:"GattDisconnectReq", SAVE:"NvmWrite",
              SLEEP:"SleepModeChange", RESET:"WarmReset"}
RANGES = ((PROCESS,0xb90), (ROUTE,0x898), (CLOSE,0x8bf), (0xc99,0xcae),
          (READ_OTA,0xe32), (0xe62,0xea3), (0xf0e,0xf35), (0x1b40,0x1b51),
          (0x2a69,0x2a7e), (0x2a89,0x2b1d), (0x301c,0x302a))


def event_words(code, handle=0, flags=0, status=0):
    if code==ADD_DB:
        return [code,status]
    if code==0x3e:
        return [code,status,0x123,1,0,0,0,0,0,24,0,400,0]
    if code==COMPLETE:
        # The HCI handle and ATT CID deliberately differ.
        return [code,status,0x123,0x13,0,0,0]
    if code in (LOCAL,REMOTE):
        return [code,CID,status,0,0,0,0]
    require(code==ACCESS, "unsupported event fixture")
    return [code,CID,handle,flags,0,int(flags==WRITE),EVENT+16]


class UpdateReplay(Replay):
    process = PROCESS
    require_live_link = False
    selection_word = 0xdead  # Separate tests leave a sentinel in the synthetic event.

    def __init__(self, apk):
        def program(region, data):
            self.ops = instructions(data, region.start-0x2000, RANGES)

        services = []
        check_pr03.verify(apk, observe=program, profile=services)
        ota = services[-1]
        require(ota.handle==47 and [(v.value,v.properties,v.cccd) for v in ota.fields] ==
                [(49,10,0),(51,8,0),(53,18,54),(56,2,0)], "changed stock service")
        require(self.ops[0x3027][1]==0xe0 and self.ops[0x3027][4]==RESET,
                "unexpected reset target")
        self.start()

    def start(self, accepted=False, busy=False, saved=False, ram=None):
        if ram is None:
            self.mem = [0]*65536
            self.mem[Y] = STACK
            self.mem[0x6e12] = int(busy)
        else:
            require(ram[Y]==STACK and ram[0x6e12]==int(busy) and not ram[0x6cc1],
                    "reader has not returned cleanly to the event loop")
            self.mem = ram
        if ram is not None and self.require_live_link:
            # The combined replay must reach the game connection by itself.
            # Do not replace the application state, either CID or profile.
            require(not saved and ram[0x6de0]==4 and ram[0x6de6]==ram[0x6e18]==CID,
                    "handoff needs the original connected game context")
        else:
            self.mem[0x6de0],self.mem[0x6de6] = 4,CID
            self.mem[0x6dea],self.mem[0x6cda] = int(saved),2 if saved else 0
        self.accepted = accepted
        self.visited = set()
        self.log = []

    def call(self, target):
        m,sp = self.mem,self.mem[Y]
        if target in (ROUTE,CLOSE,0xb6a,IN_RANGE,READ_OTA,WRITE_OTA,0xf0e,0xf25,
                      0xc99,0x2a69,0x2a6f,0x2a89,0x1b40):
            self.run(target)
        elif target==0x301c:
            self.run(target,0x3026)  # leaf return
        elif target==0x30ae:
            m[AL] = 1  # modeled current application
        elif target==0x31a6:
            self.log.append("selection")
            m[AL] = int(not self.accepted)  # opaque result, no OTA code or state
        elif target==REPLY:
            require(m[AL]==CID and m[AH]==m[EVENT+2], "reply went to a different request")
            status,size,data = m[sp:sp+3]
            require(size<=1 and bool(size)==bool(data), "unexpected reply size")
            self.log.append(("reply",status,tuple(m[data:data+size])))
        elif target==SAVE:
            self.log.append("save")  # no data read or persisted
            m[AL] = 0
        elif target==DISCONNECT:
            require(m[AL]==CID and m[0x6cc1]==1, "unexpected disconnect")
            self.log.append("disconnect")
        elif target==0xc0c:
            require(m[AL]==7, "unexpected ordinary close")
            self.log.append("ordinary")
        elif target==PIN_SET:
            require((m[AL],m[AH])==(20,0), "unexpected output during shutdown")
            self.log.append("output")
        elif target==SLEEP:
            require(m[AL]==1, "unexpected sleep transition")
            self.log.append("sleep")
        elif target==0x3027:
            # Stop just before the ROM. No restart is simulated.
            self.run(target,RESET)
            self.log.append("reset request")
            raise EndOfReplay
        elif target==TIMER_CREATE:
            require(m[sp+1]==0xb90, "unexpected timer")
            m[AL] = 42
        elif target==TIMER_DELETE:
            require(m[AL]==42, "unexpected timer deletion")
        else:
            raise ValueError(f"unexpected application call {target:x}")

    def event(self, code, handle=0, flags=0):
        m = self.mem
        # Only the joined replay sets this from the simulated Android adapter.
        word = self.selection_word if handle==CURRENT and flags==WRITE else 0xdead
        data = event_words(code,handle,flags)
        m[EVENT:EVENT+7] = data
        m[EVENT+16] = word
        m[AL],m[AH] = code,EVENT
        try:
            self.run(self.process)
        except EndOfReplay:
            require(code==COMPLETE and m[0x6cc1]==1, "premature reset request")
        else:
            require(m[Y]==STACK and m[AL]==1, "native LM event did not return TRUE")
        require(m[EVENT:EVENT+7]==data and m[EVENT+16]==word, "mutated event")

    def classified(self, handle):
        self.mem[AL] = handle
        self.run(IN_RANGE)
        require(self.mem[Y]==STACK, "classifier stack leak")
        return self.mem[AL]


class EndOfReplay(Exception):
    """Do not let the modeled reset boundary return into application code."""


def check_update(apk, prefilter=None):
    test = UpdateReplay(apk)

    def deliver(*args):
        if prefilter:
            require(not prefilter(*args), "Golden consumed a stock event")
        test.event(*args)

    for handle in range(1,62):
        require(test.classified(handle)==int(handle>46), "changed update service boundary")
        if prefilter:
            for flags in (READ,WRITE):
                require(prefilter(ACCESS,handle,flags)==(handle in EXTENSION),
                        "incorrect extension routing")
    for handle in EXTENSION:
        for flags,status in ((READ,0xa02),(WRITE,0xa03)):
            test.start()
            test.event(ACCESS,handle,flags)  # deliberately omit the new prefilter
            require(test.log==[("reply",status,())], "unexpected native extension response")
    print("PR03 routed 47..61 to the update service and rejected both proposed values.")
    if prefilter:
        require(not prefilter(COMPLETE,status=1) and not prefilter(COMPLETE,matched=False),
                "failed or unrelated close consumed")
        print("Linked XAP filter passed 118 other requests through and isolated 4 extension requests.")

    for accepted in (False,True):
        for busy in (False,True):
            for saved in (False,True):
                for event in (None,LOCAL,REMOTE):
                    test.start(accepted,busy,saved)
                    deliver(ACCESS,CURRENT,READ)
                    expected = [("reply",0,(1,))]
                    require(test.log==expected and not test.mem[0x6cc1], "unexpected read action")
                    deliver(ACCESS,CURRENT,WRITE)
                    expected += ["selection",("reply",0 if accepted else 0xa41,())]
                    if accepted:
                        if saved:
                            expected.append("save")
                        expected.append("disconnect")
                    require(test.log==expected and test.mem[0x6cc1]==int(accepted),
                            "unexpected update result")
                    if event:
                        deliver(event)
                        require(test.log==expected, "GATT close alone triggered a reset")
                    deliver(COMPLETE)
                    expected += ["output","sleep","reset request"] if accepted else ["ordinary"]
                    require(test.log==expected and test.mem[0x6e12]==int(busy),
                            "incorrect close handling or reader state changed")
    print("24 PR03 handoffs. Only the 12 modeled successes reached the reset request,")
    print("each after link completion. A busy flag is not a stalled loop. No restore was performed.")


def after_timeout(test, prefilter, driver):
    """Keep PR03's pending transfer in synthetic RAM across the LM replay.

    The standalone linked filter has a separate address space. No overlap
    or memory fit is assumed between that fixture and stock PR03.
    """
    m = driver.mem
    radio = driver.radio
    require(driver.faulted and driver.polls==1024 and not m[radio.done],
            "expected unresolved transfer")
    fields = (driver.BUSY,radio.done,radio.tx,radio.rx,driver.LENGTH,radio.tx+11)
    before = [m[p] for p in fields]
    test.start(accepted=True,busy=True,ram=m)
    for args in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
        require(not prefilter(*args), "stock request lost after timeout")
        test.event(*args)
        require(before==[m[p] for p in fields], "application altered the pending transfer")
    require(test.log==[("reply",0,(1,)),"selection",("reply",0,()),"disconnect",
                       "output","sleep","reset request"], "handoff after timeout")


class LinkedCode(Replay):
    """Load only named functions from a temporary A05 reference link."""
    def __init__(self, elf, run, bodies, imports):
        self.mem = [0]*65536
        self.visited = set()
        self.symbol = {}
        ranges = []
        for line in run("nm","-S","--defined-only",elf.name).splitlines():
            row = line.split()
            if len(row)!=4 or row[-1] not in bodies|imports or row[2] not in ("T","t"):
                continue
            address,size,name = int(row[0],16),int(row[1],16),row[-1]
            self.symbol[name] = address
            if name in bodies:
                ranges.append((address,address+size))
        missing = (bodies|imports)-set(self.symbol)
        require(not missing, f"missing reference functions {sorted(missing)}")
        for line in run("objdump","-h",elf.name).splitlines():
            row = line.split()
            if len(row)>=6 and row[1]==".text":
                size,base,offset = (int(row[i],16) for i in (2,3,5))
                self.ops = instructions(elf.read_bytes()[offset:offset+2*size],base,ranges)
                break
        require(getattr(self,"ops",None), "missing linked program")


class TargetFilter(LinkedCode):
    """Run the event filter in a separate temporary A05 link.

    Keep the timer, owner revocation and extension service bodies outside
    this routing test. test_writer_link.c exercises them with live C state.
    """
    OWNER = 0x600

    def __init__(self, elf, run):
        bodies = {"golden_csr_install", "golden_csr_dispatch", "golden_csr_handles_lm"}
        imports = {"golden_csr_now", "golden_csr_access", "board_owner_lost", "schedule"}
        super().__init__(elf,run,bodies,imports)
        m = self.mem
        m[self.OWNER] = CID
        for last,report,writer,expected in ((55,58,60,0),(56,58,60,0),(56,59,60,0),
                                             (56,59,61,1),(56,60,62,0)):
            m[Y],m[AL],m[AH] = STACK,last,report
            m[STACK:STACK+2] = [writer,0x710]  # non-null test sampler, never called
            self.run(self.symbol["golden_csr_install"])
            require(m[Y]==STACK and m[AL]==expected,"bad handle reservation")

    def call(self,target):
        m,s,sp = self.mem,self.symbol,self.mem[Y]
        if target==s["golden_csr_dispatch"]:
            self.run(target)
        elif target==s["golden_csr_now"]:
            self.log.append("clock")
            m[AH],m[AL] = 0,9
        elif target==s["golden_csr_access"]:
            require((m[AL],m[AH],*m[sp:sp+4])==(EVENT,*EXTENSION,self.OWNER,0,9),
                    "extension arguments changed")
            self.log.append("access")
            m[AL] = 1
        elif target==s["schedule"]:
            self.log.append("schedule")
        elif target==s["board_owner_lost"]:
            require((m[AL],m[AH])==(self.OWNER,CID), "incorrect disconnect owner")
            self.log.append("lost")
        else:
            raise ValueError("unexpected call from linked filter")

    def __call__(self,code,handle=0,flags=0,status=0,matched=True):
        m = self.mem
        event = event_words(code,handle,flags,status)
        m[EVENT:EVENT+len(event)] = event
        m[Y],m[AL],m[AH],m[STACK] = STACK,code,EVENT,self.OWNER if matched else 0
        self.log = []
        self.run(self.symbol["golden_csr_handles_lm"])
        require(m[Y]==STACK and m[EVENT:EVENT+len(event)]==event and m[AL] in (0,1),
                "filter stack or event changed")
        expected = []
        if code==ACCESS and handle in EXTENSION:
            expected = ["clock","access","schedule"]
        elif code in (LOCAL,REMOTE) or (code==COMPLETE and not status and matched):
            expected = ["clock","lost"]
        require(self.log==expected, "unexpected extension work during native event")
        return bool(m[AL])


if __name__ == "__main__":
    if len(sys.argv)!=2:
        raise SystemExit("Usage: python -B tools/pr03_update.py <verified APK>")
    check_update(Path(sys.argv[1]))
