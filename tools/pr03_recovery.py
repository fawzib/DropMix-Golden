"""Offline PR03 reader reinitialization and application recovery checks.

Only verified input is decoded. The guard, surrounding radio and successful
connection are supplied at callback boundaries. There is no device access,
persistent storage, loader implementation or executable output.
"""
from copy import deepcopy
from pathlib import Path
import struct
import sys

from pr03_antenna import AntennaReplay, BOOT, BUFFER, WORDS, CONTEXT, DISPATCH, START
from pr03_play import AL, AH, Y, STACK, check_pr03, instructions, require
from pr03_update import (PROCESS, EVENT, CID, LinkedCode, UpdateReplay, ACCESS, READ, WRITE,
                         CURRENT, COMPLETE)

CONNECTION = 0x3e
ON_CONNECTED, STATE, RESTART, LINK_CONTEXT = 0x9a1, 0xc0c, 0xc85, 0x1e11
STATUS_SUBMIT, STATUS_INIT, STATUS_MODE = 0x26dd, 0x26e7, 0x2a89
RANGES = ((PROCESS,0xb90), (ON_CONNECTED,0x9b3), (STATE,0xc99), (LINK_CONTEXT,0x1e3d),
          (STATUS_SUBMIT,0x27d0), (STATUS_MODE,0x2b1d), (0x2b43,0x2b54), (0x2c1d,0x2c97))


class ConnectionReplay(AntennaReplay):
    process = PROCESS
    expected_registration = (281,0x6e63)

    def __init__(self, apk):
        super().__init__(apk)

        def program(region, data):
            self.ops.update(instructions(data, region.start-0x2000, RANGES))

        def tables(region, data):
            self.mem[0x64d7:0x64e0] = struct.unpack_from(">9H",data,(0x64d7-region.start)*2)

        check_pr03.verify(apk,observe=program,constants=tables)
        require(BUFFER+WORDS==0x6cc1 and self.mem[BUFFER+WORDS]==0, "unexpected update flag")
        self.guard = None
        self.seen = []
        self.status_calls = self.status_sent = self.status_stall = 0
        self.status_header = 0x1480
        self.isolate_status = True

    def call(self, target):
        m = self.mem
        if target==STATUS_SUBMIT:
            self.status_calls += 1
            require((m[AL],m[AH])==(0x6d1f,22), "unrecognized status operation")
            if self.guard is not None and self.isolate_status and not self.guard():
                m[AL] = 0
                return
            self.run(target)
            return
        if target==START and m[self.tx+11]==0x1111:
            # Status output and reader traffic enter the same nonblocking
            # starter with different options. Supply only the completion.
            require(m[0xe820]==22 and m[self.tx]==self.status_header and m[0x6e12]==1 and
                    not m[self.done], "status transfer layout")
            self.status_sent += 1
            m[self.done] = int(self.status_stall!=self.status_sent)
            return
        if target==0x8d0d and m[AL] in (0x6d1f,0x6d21):
            require(not m[AH] and m[m[Y]]==20, "unexpected status buffer")
            m[m[AL]:m[AL]+20] = [0]*20
            return
        if target==0xb35c:
            require(m[AL]==20000, "unexpected startup delay")
            return
        if target==0xd65:
            m[AL] = 77 if m[AL] else 0  # status timer, no expiry during this event
            return
        if target in (BOOT,DISPATCH):
            self.seen.append(target)
            if self.guard is not None:
                self.guard.invoke(self,target)
                return
        if target in (ON_CONNECTED,STATE,RESTART,LINK_CONTEXT,0xb6a,
                      STATUS_INIT,STATUS_MODE,0x2767,0x2714,0x2b43,0x2c1d,
                      0x2c2d,0x2790,0x277c,0x2798):
            self.run(target)
        else:
            super().call(target)

    def connect(self, *, isolated=False):
        m = self.mem
        require(self.registration==self.expected_registration and m[Y]==STACK, "unregistered connection")
        # Assume the stack completed registration and established the link.
        # Supply only the public connection event and timing fields.
        m[0x6de0],m[0x6de6] = 2,CID
        event = [CONNECTION,0,0x123,1,0,0,0,0,0,24,0,400,0]
        m[EVENT:EVENT+len(event)] = event
        m[AL],m[AH] = CONNECTION,EVENT
        self.transfers = 0
        self.run(self.process)
        require(m[Y]==STACK and m[AL]==1 and m[0x6de0]==3 and
                m[0x6de7:0x6dea]==event[9:12] and m[0x6e18]==CID and
                m[EVENT:EVENT+len(event)]==event and
                self.seen==([] if isolated else [BOOT,BOOT]),
                "unexpected link context or reader initialization count")


def check_connection(apk):
    boot = ConnectionReplay(apk)
    boot.start_services(0x18)
    require(boot.transfers==30 and boot.status_sent==3, "unexpected startup transfer count")
    test = deepcopy(boot)
    test.connect()
    require(test.transfers==30 and test.status_sent==5 and not test.errors,
            "unexpected connection transfer count")
    test.check_mask(4)
    require(test.seen==[BOOT,BOOT,DISPATCH], "scan call missing")
    for point in range(1,31):
        stalled = deepcopy(boot)
        stalled.stall = point
        try:
            stalled.connect()
        except ValueError as exc:
            require(str(exc)=="game path exceeded its execution budget" and
                    stalled.transfers==point and stalled.mem[0x6e12]==1 and
                    0x151b in stalled.visited and RESTART in stalled.visited and
                    stalled.seen==[BOOT,BOOT], "unexpected link failure")
        else:
            raise ValueError("connection escaped the blocked reader wait")
    print("PR03 reinitialized the reader on link completion. All 30 missing")
    print("replies stopped this callback within the replay budget after registration.")


class TargetGuard(LinkedCode):
    """Execute the compiled reader decision and both sticky stop latches."""

    def __init__(self, elf, run):
        bodies = {"golden_csr_recovery_boot","golden_csr_reader_allowed","golden_csr_run_reader","board_reader_blocked",
                  "board_reader_fault","board_prepare_update"}
        imports = {"PanicReadAppPanic","PanicReadFwFault","board_disconnected"}
        super().__init__(elf,run,bodies,imports)
        self.leaf_returns = {pc for pc,ins in self.ops.items()
                             if ins[1]==0xe2 and ins[3]==0}
        require(len(self.leaf_returns)==2, "unexpected reader decision return sites")
        self.reads = []
        self.revoked = 0
        self.diagnostics = ((0,0),(0,0))
        self.entered = []
        self.recovery = False

    def power(self, reason, first, second):
        m = self.mem
        m[Y],m[AL],m[AH],m[STACK] = STACK,reason,int(first),int(second)
        self.run(self.symbol["golden_csr_recovery_boot"])
        require(m[Y]==STACK and m[AL] in (0,1), "invalid boot selection")
        self.recovery = bool(m[AL])
        return self.recovery

    def invoke(self, native, task):
        # Each reference link has its own stack and globals. Transfer only
        # the original context argument, the selected task and its return.
        require(native.mem[AL]==CONTEXT, "wrong native reader context")
        self.native,self.task = native,task
        m = self.mem
        m[Y],m[AL],m[AH] = STACK,native.mem[AL],task
        self.run(self.symbol["golden_csr_run_reader"])
        require(m[Y]==STACK, "compiled guard stack changed")
        native.mem[AL] = m[AL]
        self.native = None

    def indirect(self, target):
        require(target==self.task and target in (BOOT,DISPATCH) and self.mem[AL]==CONTEXT,
                "unexpected native reader callback")
        native = self.native
        sp = native.mem[Y]
        native.mem[AL] = self.mem[AL]
        self.entered.append(target)
        native.run(target)
        require(native.mem[Y]==sp, "native reader callback stack changed")
        self.mem[AL] = native.mem[AL]

    def stop(self, name):
        # Each first stop latches its flag and tail-calls the C disconnect
        # handler. Its state cleanup is covered by the native host test.
        sp = self.mem[Y]
        self.run(self.symbol[name], self.symbol["board_disconnected"])
        require(self.mem[Y]==sp, "reader stop stack changed")
        self.revoked += 1

    def call(self, target):
        m,s = self.mem,self.symbol
        if target==s["board_reader_blocked"]:
            self.run(target)
        elif target==s["board_reader_fault"]:
            self.stop("board_reader_fault")
        elif target in (s["PanicReadAppPanic"],s["PanicReadFwFault"]):
            index = int(target==s["PanicReadFwFault"])
            require(len(self.reads)==index and m[AL]==m[Y]+index and m[m[AL]]==0xffff,
                    "fault diagnostics repeated or missing sentinel")
            self.reads.append(index)
            result,value = self.diagnostics[index]
            if value is not None:
                m[m[AL]] = value
            m[AL] = result
        else:
            raise ValueError(f"unexpected reader guard call {target:x}")

    def __call__(self):
        m = self.mem
        m[Y],m[AL],m[AH] = STACK,42,0
        self.run(self.symbol["golden_csr_reader_allowed"])
        require(m[Y]==STACK and m[AL] in (0,1) and self.reads==([] if self.recovery else [0,1]),
                "invalid reader guard result")
        return bool(m[AL])


def check_guard(elf, run, apk, prefilter):
    controller = TargetGuard(elf,run)
    stock = ConnectionReplay(apk)
    app = UpdateReplay(apk)
    normal = (0,0)
    failures = [((0,1),normal),(normal,(0,2)),((0,1),(0,2)),
                ((1,0),normal),(normal,(1,0)),((0,None),normal),(normal,(0,None))]
    # Negative control. Blocking the native reader alone still permits a
    # different peripheral user to wait on the same completion indefinitely.
    for point in range(1,6):
        stalled = deepcopy(stock)
        stalled.guard = deepcopy(controller)
        stalled.guard.diagnostics = failures[0]
        require(not stalled.guard(), "missing diagnostic failure")
        stalled.isolate_status = False
        stalled.status_stall = point
        try:
            stalled.start_services(0x18,reader_off=True)
            stalled.connect()
        except ValueError as exc:
            require(str(exc)=="game path exceeded its execution budget" and
                    not stalled.guard.entered and not stalled.transfers and
                    stalled.status_sent==point and stalled.mem[0x6e12]==1 and
                    (stalled.registration is None)==(point<=3) and 0x151b in stalled.visited,
                    "unexpected shared peripheral stall")
        else:
            raise ValueError("unanswered status transfer did not stall the application")
    print("Reader-only isolation failed on all 5 missing status completions,")
    print("3 before registration and 2 at link completion.")
    for case in [*failures,"clean","runtime","update"]:
        guard = deepcopy(controller)
        test = deepcopy(stock)
        test.guard = guard
        saved = case in failures
        if saved:
            guard.diagnostics = case
        require(guard()==(not saved), "initial reader decision")
        test.start_services(0x18,reader_off=saved)
        require(test.transfers==(0 if saved else 30), "incorrect early reader access")
        # Native code may subsequently clear the diagnostics. Never resample.
        guard.diagnostics = (normal,normal)
        if case in ("runtime","update"):
            guard.stop("board_reader_fault" if case=="runtime" else "board_prepare_update")
        require(not prefilter(CONNECTION), "connection consumed by extension")
        test.connect()
        require(test.status_calls==5 and test.status_sent==(0 if saved else 5 if case=="clean" else 3),
                "unexpected shared peripheral access")
        if case=="clean":
            require(test.transfers==30 and guard.revoked==0 and not test.errors,
                    "healthy startup changed")
            test.check_mask(4)
            require(guard.entered==[BOOT,BOOT,DISPATCH], "native call order changed")
            continue
        require(test.transfers==0 and test.errors==[0xe109]*(2 if saved else 1),
                "faulted reader restarted at connection")
        for command in (0xa1,0xa3):
            test.request(command,4)
            test.expire()
            require(not test.transfers and not test.timer and not test.mem[CONTEXT+10] and
                    not test.reports and not test.active and not test.scanned,
                    "reader timer survived isolation")
        require(test.seen==[BOOT,BOOT,DISPATCH,DISPATCH] and guard.revoked==1 and
                guard.entered==([] if saved else [BOOT]) and
                not guard() and not test.mem[0x6cc1], "unexpected fault or pending flag")
        # Assume a responsive BLE stack delivers the update. Keep the
        # application RAM and busy state, and stop at the ROM reset request.
        app.start(accepted=True,ram=test.mem)
        for args in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
            require(not prefilter(*args), "update event consumed after recovery")
            app.event(*args)
        require(app.log==[("reply",0,(1,)),"selection",("reply",0,()),"disconnect",
                          "output","sleep","reset request"], "reader blocked update replay")
    print("Compiled reader guard passed clean startup plus 9 stop cases. Both initializations")
    print("and queued scans were checked. Each isolated case reached the modeled reset request.")


if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("Supply a verified local Golden APK")
    check_connection(Path(sys.argv[1]))
