"""Bounded power-button and indicator experiments on the verified PR03 asset.

No BLE, file output or flash. In the color test one immediate is varied on
a private copy of the program section. No installer or boot record is made.
The recovery branch is a proposed application integration in the simulator.
"""
from copy import deepcopy
from pathlib import Path
import re
import struct
import sys

from pr03_antenna import PIO_GET, TIMER_CREATE, CONTEXT, BUFFER, DISPATCH, START
from pr03_play import AL, AH, Y, STACK, check_pr03, instructions, require
from pr03_recovery import ConnectionReplay, TargetGuard, STATUS_MODE, RESTART, CONNECTION
from pr03_update import (UpdateReplay, PROCESS, EVENT, CID, ADD_DB, ACCESS, READ, WRITE,
                         CURRENT, COMPLETE, REPLY, RESET as WARM_RESET, SLEEP, event_words)

RESET, INIT, SYSTEM = 0x576,0x580,0x6d7
BUTTON_INIT, BUTTON_GET, INTERRUPT = 0x27d0,0x27ec,0x27f9
EARLY, ALTERNATE, INDICATOR = 0x2cf5,0x6d87,0x2b43
HANDLERS = {"AppPowerOnReset":(0x3bff,RESET,0xe789),
            "AppInit":(0x3c04,INIT,0xe78c),
            "AppProcessSystemEvent":(0x3c09,SYSTEM,0xe78f),
            "AppProcessLmEvent":(0x3c22,PROCESS,0x94ba)}
ADVERTISE, CONNECT, CANCEL_CONNECT = 0x8f13,0xaf5f,0xaf5d
EXTRA = ((0xfa4,0xfb6),(0x3cd3,0x3cec),(0x3d02,0x3d0d),(0x3d28,0x3d3e),
         (RESET,0x5aa),(0x5ec,0x629),(0xcff,0xd5f),(EARLY,0x2d2f),
         (0x2e54,0x2eb8),(0xa2e,0xa33),(0x1187,0x11ba),(0x11c4,0x1211),
         (0x3324,0x332f),(0xc99,0xcae),(0x2cbc,0x2cda),
         (BUTTON_INIT,0x2810),(0x1e67,0x1ec1),(0x3bf6,0x3c27))


def check_sdk(run, rom):
    """Match callback registration pairs against A05 library relocations."""
    table = run("objdump","-r","libgatt_lib_ram.a")
    part = table.split("main_ram.o:")[1].split("RELOCATION RECORDS FOR [.text.ram_app_init]:")[1]
    pairs = re.findall(r"^[0-9a-f]+\s+R_XAP2_\S+\s+(\S+)",part.split("\n\n")[0],re.M)
    names = {int(addr,16):name for addr,name in re.findall(r"^([0-9a-f]+) T (\w+)$",rom,re.M)}
    for name,(_,_,dest) in HANDLERS.items():
        require(pairs.count(name)==1 and pairs[pairs.index(name)+1]==names.get(dest),
                "A05 callback registration mismatch")
    print("Four PR03 application callback registrations matched the A05 reference library.")


class ButtonReplay(ConnectionReplay):
    nvm_setup_status = 0
    nvm_app_status = 0

    def __init__(self, apk, database=None):
        super().__init__(apk)
        def program(region,data):
            self.raw,self.base = bytes(data),region.start-0x2000
            self.ops.update(instructions(data,self.base,EXTRA))
        def tables(region,data):
            for start,length in ((0x651f,10),(0x6538,12)):
                self.mem[start:start+length] = struct.unpack_from(
                    f">{length}H",data,2*(start-region.start))
            self.mem[0x64f1:0x64fb] = struct.unpack_from(">10H",data,2*(0x64f1-region.start))
        services = []
        check_pr03.verify(apk,observe=program,constants=tables,profile=services,database=database)
        require(struct.unpack_from(">H",self.raw)[0]==0x3bf6, "changed application entry")
        for start,callback,dest in HANDLERS.values():
            pc,op,_,arg,_,_ = self.ops[start]
            require(op==0x14 and arg==callback and self.ops[pc][1]==0x9c and
                    self.ops[pc][4]==dest, "changed callback registration")
        field = [v for s in services for v in s.fields if v.value==39]
        require(len(field)==1 and field[0].uuid=="0005cfd4-2730-4bb8-b160-502596e4c2fe" and
                field[0].properties==34 and field[0].cccd==40, "unexpected button field")
        self.down = False
        self.button_reads = []
        self.edges = []
        self.status = []
        self.timers = []
        self.button_reply = None
        self.recovery = False
        self.initializing = True
        self.registers = {0x7f:0x18}
        self.auxiliary = []
        self.ble = []
        self.sleep = []
        self.leaf_returns = {0x1189}
        self.reset_requests = 0

    def color_trial(self):
        # Compare code bytes in volatile RAM only. Do not alter the asset,
        # its package, the normal verification path or any loader material.
        old = self.ops[INDICATOR+9]
        require(old[1:4]==(0x10,AH,0xfff), "unexpected indicator instruction")
        trial = bytearray(self.raw)
        pos = 2*(INDICATOR+9-self.base)
        require(trial[pos]==0x10, "unexpected color prefix")
        trial[pos] = 0x01
        require(len(trial)==len(self.raw) and sum(x!=y for x,y in zip(trial,self.raw))==1,
                "color trial is not a one-byte change")
        ops = instructions(trial,self.base,[(INDICATOR,0x2b54)])
        require([pc for pc,op in ops.items() if op!=self.ops[pc]]==[INDICATOR+9] and
                ops[INDICATOR+9][0:4]==(old[0],0x10,AH,0x0ff), "wrong new immediate")
        self.ops.update(ops)

    def call(self, target):
        m,sp = self.mem,self.mem[Y]
        a,b = m[AL],m[AH]
        if target in (EARLY,0xd05,BUTTON_INIT,BUTTON_GET,INTERRUPT,0x1eac):
            self.run(target)
        elif target==PIO_GET and a==15:
            self.button_reads.append(self.down)
            m[AL] = int(not self.down)
        elif target==0xf719:
            require(a==0x8000 and b==0, "unexpected input event mask")
            self.edges.append(m[sp])
        elif target==TIMER_CREATE and m[sp+1] in (0xcff,0xd24):
            require(m[sp]==1, "nonrelative power timer")
            self.timers.append((m[sp+1],(b<<16)|a))
            m[AL] = 60+len(self.timers)
        elif target==REPLY:
            require(a==CID and b==39 and m[sp:sp+2]==[0,1], "incorrect button read")
            self.button_reply = m[m[sp+2]]
        elif target in (0xfa4,0x3cd3):
            self.run(target)
        elif target==0xefc4:
            m[AL] = self.nvm_setup_status  # Modeled NvmConfigureI2cEeprom_A05.
        elif target==0x10d9:
            require(m[0x94f8:0x94fd]==[0x3d28,0x3cec,0x3d02,0x3d3e,0x3cd3],
                    "missing storage callbacks before application setup")
            m[AL] = self.nvm_app_status  # No storage operation.
        elif target in (0xdfaa,0x332f,0xb13a,0x1175,0x8764,0x8bfe):
            # Native services, storage and link management are opaque.
            m[AL] = 0
        elif target in (0x2e54,0xd2d,0x2ea4,0xa2e,0x1187,0x118a,0x11ad,
                        0x11c4,0x11ed,0x3324,0xc99,0x2cbc,0x2704):
            self.run(target)
        elif target==WARM_RESET:
            self.reset_requests += 1  # only used by the expiry test
        elif target==SLEEP:
            self.sleep.append(a)
        elif target in (0x2a69,0x2a6f):
            # The native power function also controls automatic sleep.
            # Simulate quiet hardware while retaining its sleep requests.
            if not self.recovery:
                self.auxiliary.append(target)
        elif target in (0x8c72,0x8dfc,0x8e6f,0x3316,0x1270,0x1282,0x32b7):
            # Assume successful stack configuration and advertisement data.
            m[AL] = 0
        elif target==CONNECT:
            require((a,b)==(0,20), "unexpected connect request parameters")
            self.ble.append((target,a,b))
        elif target==ADVERTISE:
            require((a,b,m[sp])==(1,0,1), "unexpected advertising parameters")
            self.ble.append((target,a,b,m[sp]))
            m[AL] = 0  # acknowledgment only
        elif target==TIMER_CREATE and m[sp+1]==0x7d9:
            require(m[sp]==1, "nonrelative advertising timer")
            self.timers.append((m[sp+1],(b<<16)|a))
            m[AL] = 60+len(self.timers)
        elif target in (0x13c4,0x2a43):
            self.auxiliary.append(target)
            m[AL] = 1  # normal peripheral setup is assumed to succeed
        elif self.recovery and target==STATUS_MODE:
            return  # no light effects scheduled on this application path
        else:
            if target==START and m[self.tx+11]==0x1111:
                self.status.append(tuple(m[self.tx:self.tx+11]))
            super().call(target)

    def storage_extent(self):
        # Configuration in the pinned asset is checked in stock_layout.
        # Run the native address calculation only, never the I2C read.
        m = self.mem
        start, size = check_pr03.NVM_OFFSET, check_pr03.NVM_WORDS
        require(m[0x94f8]==0x3d28 and self.ops[0x3d3a][4]==0xead6 and
                self.ops[0x3d03][3]==0x9fb9 and self.ops[0x3d2e][3]==0x9fb8,
                "unexpected storage callback or configuration")
        m[0x9fb8],m[0x9fb9] = start,size
        for offset,n in ((0,1),(2,1),(0,size),(size-1,1)):
            m[AL],m[AH],m[STACK] = 0x400,n,offset
            self.run(m[0x94f8],0x3d3a)
            require(m[Y]==STACK-4 and m[AH]==start+2*offset and
                    m[STACK-4:STACK-1]==[1,2*n,0x400] and
                    m[AH]+2*n<=start+2*size,"unexpected application store address")
            m[Y] = STACK

    def button(self, down):
        self.down = down
        m = self.mem
        data = event_words(ACCESS,39,READ)
        m[EVENT:EVENT+7] = data
        m[AL] = EVENT
        self.run(0x1e67)
        require(m[Y]==STACK and m[AL]==1 and self.button_reply==int(down), "button polarity")

    def power_on(self, reason, first, current):
        m = self.mem
        self.down = first
        self.run(RESET)
        require(m[Y]==STACK and self.button_reads==[first] and m[ALTERNATE]==int(first)
                and self.actions==[("mode",15,0),("direction",15,0)]
                and self.timers==[(0xcff,300000000)] and m[0x6d91]==BUFFER,
                "unexpected reset sequence")
        self.down = current
        if self.guard is not None:
            self.run(BUTTON_GET)
            self.recovery = self.guard.power(reason,m[ALTERNATE],m[AL])
            require(self.guard()==(not self.recovery), "incorrect boot latch")
        if self.recovery:
            self.quiet_route()
        m[AL] = reason
        self.run(INIT)
        require(m[Y]==STACK, "unbalanced early startup")

    def quiet_route(self):
        # Model only the already-selected application path in a disposable
        # instruction map. No device jump targets or modified file produced.
        # Preserve the context pointer, native power test and connection
        # assignment. An intentional skip must not log a reader error.
        for pc,end in ((0x59b,0x5aa),(0x5ae,0x5c6),(0x5d9,0x5e3),(0xc8c,0xc98)):
            require(pc in self.ops and end in self.ops and 0<end-pc<128,
                    "recovery edge outside verified code")
            ins = instructions(bytes((end-pc,0xe0)),pc,[(pc,pc+1)])
            require(ins[pc][4]==end, "wrong replay branch")
            self.ops.update(ins)

    def advertise(self):
        m = self.mem
        require(self.registration==self.expected_registration and not self.ble, "unexpected GATT setup")
        m[EVENT:EVENT+2] = event_words(ADD_DB)
        m[AL],m[AH] = ADD_DB,EVENT
        self.run(self.process)
        require(m[Y]==STACK and m[AL]==1 and m[0x6de0]==2 and
                self.ble==[(CONNECT,0,20),(CONNECT,0,20),(ADVERTISE,1,0,1)] and
                self.sleep[-1:]==[0], "unexpected advertising transition")

    def expire_held(self):
        m = self.mem
        require(m[0x6de0]==9 and self.timers[-1]==(0xd24,2500000) and
                m[ALTERNATE+4:ALTERNATE+6]==[0,0], "unexpected held timer context")
        m[AL] = m[ALTERNATE+1]
        self.run(0xd24)
        require(m[Y]==STACK and self.reset_requests==1 and self.registration is None
                and not self.ble and not m[ALTERNATE+2] and not m[ALTERNATE+3],
                "held timer did not request the expected reset")


def check_stock(apk):
    base = ButtonReplay(apk)
    reader = deepcopy(base)
    for down in (False,True,False):
        reader.button(down)
    require(reader.button_reads==[False,True,False], "possible alternate button input")
    for first in (False,True):
        for current in (False,True):
            native = deepcopy(base)
            native.power_on(0,first,current)
            require(native.button_reads==[first] and native.transfers==30 and
                    native.status_sent==3 and native.edges==[3], "stock reset I/O")
            if first:
                require(native.registration is None and native.mem[0x6de0]==9 and
                        native.timers[-1]==(0xd24,2500000), "unexpected held startup")
                native.expire_held()
            else:
                require(native.registration==(281,0x6e63) and len(native.timers)==1,
                        "unexpected normal registration")
    require({0x594,0xfa5,0x3cd4,0xfae}<=native.visited,"missing EEPROM startup setup")
    native.storage_extent()
    print("PR03 configured the modeled EEPROM callbacks. Four read spans checked before I2C.")
    print("PIO 15 low matched handle 39 pressed. The early low sample entered state 9,")
    print("scheduled 2.5 seconds and omitted registration after 30 reader and 3 status operations.")
    print("With no further button events the timer requested a warm reset.")

    normal,trial = deepcopy(base),deepcopy(base)
    trial.color_trial()
    updater = UpdateReplay(apk)
    results = []
    for test in (normal,trial):
        test.power_on(0,False,False)
        test.advertise()
        test.connect()
        test.check_mask(4)
        require(len(test.status)==5 and not test.errors, "unexpected status traffic")
        results.append(handoff(test,updater))
    require(normal.status[:4]==trial.status[:4] and
            normal.status[-1]==(0x1480,)+(0xff0f,)*10 and
            trial.status[-1]==(0x1480,)+(0xff00,)*10 and
            normal.auxiliary==trial.auxiliary and normal.registration==trial.registration and
            normal.sleep==trial.sleep and normal.ble==trial.ble and
            normal.packed==trial.packed and normal.scanned==trial.scanned and
            normal.reports==trial.reports and normal.timers==trial.timers and
            normal.visited==trial.visited and results[0]==results[1],
            "color trial differed outside its intended output")
    print("One-byte RAM-only color trial changed only the last of five status submissions.")
    print("Ten color values changed from FFF to 0FF. Scan and modeled update results matched.")


def handoff(test, app, prefilter=None, *, accepted=True, busy=False):
    # Starting after a modeled live game connection, end before the ROM
    # reset. No actual application selection, persistent operation or loader.
    app.start(accepted=accepted,busy=busy,ram=test.mem)
    for args in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
        require(prefilter is None or not prefilter(*args), "stock updater event consumed")
        app.event(*args)
    expected = [("reply",0,(1,)),"selection",("reply",0 if accepted else 0xa41,())]
    expected += ["disconnect","output","sleep","reset request"] if accepted else ["ordinary"]
    require(app.log==expected and test.mem[0x6e12]==int(busy), "button test update routing")
    return tuple(app.log)


def check_button(elf, run, apk, prefilter):
    controller = TargetGuard(elf,run)
    base = ButtonReplay(apk)
    updater = UpdateReplay(apk)
    recoveries = 0
    for reason in (0,1,2,3,4,0xffff):
        for first in (False,True):
            for second in (False,True):
                test = deepcopy(base)
                guard = deepcopy(controller)
                test.guard = guard
                expected = first and second and reason in (0,1,4)
                if expected:
                    # Either peripheral would hang the simulated application
                    # if a first submission slipped through the isolation.
                    test.stall = test.status_stall = 1
                test.power_on(reason,first,second)
                require(test.recovery==expected and test.button_reads==[first,second],
                        "incorrect boot gesture")
                require(guard.power(4,False,False)==expected and guard.power(0,True,True)==expected,
                        "late release or application re-entry changed recovery latch")
                if not expected:
                    require(test.transfers==30 and test.status_sent==3 and
                            (test.registration is None)==first, "non-recovery branch changed")
                    continue
                recoveries += 1
                require(test.registration==(281,0x6e63) and not test.transfers and
                        not test.auxiliary and not test.status_calls and not test.errors and
                        not test.edges and len(test.timers)==1 and not test.seen,
                        "reader, button event or status traffic at recovery registration")
                require(not prefilter(CONNECTION), "extension claimed connection")
                require(not prefilter(ADD_DB), "extension claimed database confirmation")
                test.advertise()
                require(test.sleep==[0] and not test.auxiliary and not test.status_calls and
                        not test.packed and not test.transfers, "peripheral activity in advertising")
                test.connect(isolated=True)
                for command in (0xa1,0xa3):
                    test.request(command,4)
                    test.expire()
                    require(not test.mem[CONTEXT+10] and not test.timer, "scan rearmed")
                require(not test.packed and not test.status_calls and not test.scanned and
                        not test.active and not test.errors and not test.reports and
                        not guard.entered and guard.revoked==1 and not guard.reads and
                        test.seen==[DISPATCH,DISPATCH], "reader or status activity in recovery")
                for busy in (False,True):
                    for accepted in (False,True):
                        attempt = deepcopy(test)
                        attempt.mem[0x6e12] = int(busy)
                        handoff(attempt,updater,prefilter,accepted=accepted,busy=busy)
    require(recoveries==3, "unexpected recovery case count")
    low = deepcopy(base)
    low.guard = deepcopy(controller)
    low.power_sample = 0x329
    low.power_on(0,True,True)
    require(low.recovery and low.registration is None and not low.status_sent and
            not low.transfers and 0x61c in low.visited, "native power refusal lost")
    print("Compiled recovery selector passed 24 startup cases plus a low-power refusal.")
    print("Held power-ups and warm reset requested advertising, isolated scans and lights,")
    print("and reached six reset requests in twelve trials with clear or busy reader state.")
    print("All six selection refusals closed normally. BLE, SDK and application selection simulated.")


if __name__=="__main__":
    if len(sys.argv)!=2:
        raise SystemExit("Supply a verified local APK for the offline PR03 startup and color test")
    check_stock(Path(sys.argv[1]))
