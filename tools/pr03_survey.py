"""Read-only offline test of the direct five-antenna inventory path.

The reference ROM, CPU restart, Bluetooth events, antenna settings, elapsed
time, electromagnetic responses and independent permission are modeled.
No device access, persistent operations or update file generation.
"""
from copy import deepcopy
from types import SimpleNamespace

from pr03_antenna import SELECT, DELAY
from pr03_update import ACCESS, CURRENT, READ, WRITE, COMPLETE, REMOTE
from pr03_play import AL, AH, Y, STACK, require
from pr03_radio import RadioPath, RegisterModel, CAPABILITY, mailbox, SURVEY_PROFILE
from pr03_start import Shutdown
from pr03_writer import TimerModel, sticker

PERMISSION = 0x7131
COPY_FAILED = 7


class Air(RegisterModel):
    def __init__(self, fields, game=False):
        super().__init__(game)
        self.fields = fields
        self.visits = []
        self.poll = None
        self.hits = 0
        self.responded = self.late = False
        self.moves = []

    def read(self,reg):
        if self.poll:
            if reg==6:
                self.hits += 1
                if self.poll=="collision":
                    return self.irq|2
                if self.poll=="no tx":
                    return self.irq&~8
                if self.poll=="preamble" and self.hits==2:
                    return self.irq|1
                if self.poll=="delayed" and self.hits==3:
                    self.fifo = self.delayed
                    self.irq |= 0x1c
                    self.poll = None
                    self.responded = True
            if reg==11:
                if self.poll=="idle":
                    return 0
                if self.poll=="delayed" and self.hits==2:
                    return 7
                return 6
            if reg==10 and self.poll=="bad status":
                return 4
            if reg==4 and self.poll=="dirty":
                return 1
            if reg==0:
                return 7
        return super().read(reg)

    def write(self,app,reg,value):
        if not app.playing and reg==0x28 and not self.configuring:
            # Only TxEn may change between antenna selections. The
            # original selector model also checks the field is off
            # before activating a line and settles before any frame.
            require(self.mode==self.tuned==0 and value==self.antenna[0]^8 and
                    len(self.lines)==1 and not self.fifo and self.irq==0x20,
                    "unexpected live field change")
            self.moves.append((app.slot,value))
            self.antenna[0]=value
            return
        if reg==0 and value==7 and self.fifo==[0x26,1,0]:
            # The active pin, independent of the requested UI position,
            # determines which simulated antenna sees a response.
            lines=app.active if app.playing else self.lines
            require(len(lines)==1, "inventory without one active pin")
            slot = app.pins.index(next(iter(lines)))
            self.visits.append(slot)
            mode = self.fields.get(slot,"silent")
            if mode!="tag":
                # Check the exact command, antenna and modem just as in
                # the reply model, but do not place any bytes in the FIFO.
                self.delayed = super().exchange(app)
                self.irq |= 8
                self.poll,self.hits = mode,0
                return
        if reg==0 and value==0:
            if self.poll=="late":
                self.irq |= 1
                self.late = True
            self.poll = None
        super().write(app,reg,value)

    def indirect(self,app,target):
        result = super().indirect(app,target)
        # Observe the last completed read of a late receive flag. The
        # following cleanup may clear pins but must never touch this bus.
        if self.late and target==app.symbol["golden_pr03_register"] and (
                app.mem[app.symbol["pr03_tx"]]==0xff0d):
            require(self.preserved is None and not app.mem[app.symbol["pr03_busy"]],
                    "late indication was not consumed exactly once")
            self.preserved=mailbox(app)
        return result

    def start(self,app):
        # Give the listening receiver a millisecond per simulated IRQ read.
        if self.poll and app.mem[app.symbol["pr03_tx"]]==0xff0d:
            if app.playing:
                self.us=(self.us if self.us is not None else 9000)+1000
            else:
                app.now = (app.now+1)&0xffffffff
        super().start(app)


class Survey(RadioPath,TimerModel,Shutdown):
    permission_us=0

    def call(self,target):
        clear = target==SELECT and self.mem[AL]==0xffff
        if target==SELECT and self.mem[AL]!=0xffff:
            require(self.mem[AL]<5, "invalid slot selector")
            self.slot=self.mem[AL]
        if target==DELAY and getattr(self.device,"air_overhead",0):
            self.device.settles+=1
            self.device.us+=self.mem[AL]
        super().call(target)
        if clear:
            self.slot=self.wanted

    def indirect(self,target):
        if target==self.symbol.get("golden_pr03_approve_v"):
            require(not self.playing and self.mem[AL]==self.wanted and
                    self.device.lines=={self.pins[self.wanted]},"unexpected field check")
            self.run(target)
            self.grants+=int(bool(self.mem[AL]))
            return
        if target==PERMISSION:
            m = self.mem
            require(m[AL]==self.wanted and m[AH]>=m[Y] and m[AH]<=STACK-8 and
                    m[m[AH]:m[AH]+8]==self.device.identity and m[m[Y]]==4*self.device.blocks and
                    self.device.lines=={self.pins[self.wanted]},"bad permission request")
            self.grants += 1
            if self.permission_us:
                self.device.us+=self.permission_us
            m[AL] = int(self.approve)
            return
        super().indirect(target)


def linked(source,permission=True):
    """None keeps the linked callback. True injects a decision and False removes it."""
    app = deepcopy(source)
    app.expected_registration = (316,app.services)
    if permission is not None:
        app.mem[app.platform+2] = PERMISSION if permission else 0
    require(app.mem[app.type5:app.type5+18]==SURVEY_PROFILE,"startup changed the linked radio profile")
    app.advertise()
    app.open_att()
    app.open_link()
    app.pair()
    require(app.live_owner() and app.mem[app.symbol["caps"]]==(0x1000 if permission is False else 0x3000),
            "incorrect survey capabilities")
    return app


def empty_scan(app,now=9):
    """Run native A3 on an empty board at the simulated game clock."""
    app.cards=[[] for _ in range(5)]
    app.scan_ms=now
    app.check_mask(0x9f)


def writer(stock,source,fields,slot=2,card=22,prior=0,start=9):
    if start!=9:
        source=deepcopy(source)
        empty_scan(source,start)
    w = Survey(stock,source)
    w.aux = source.aux
    w.device = Air(fields)
    w.wanted = slot
    w.grants,w.approve = 0,True
    w.begin(source,card,slot,start=start)
    w.storage = CAPABILITY+(sticker(prior)[4:] if prior else [3,0,0xfe]+[0]*45)
    w.present = True
    return w



def game_reports(stock,source,storage,slot,card,model="SLIX2"):
    """Only a copy of modeled sticker memory crosses to this fresh game."""
    from pr03_antenna import BUFFER
    from pr03_play import Replay, REQ, DESC, DETAILS, PRINTS
    game=deepcopy(source)
    require(game.mem[game.symbol["caps"]]==0x1000 and not game.mem[game.platform+2],
            "playback test must use a read-only game without a writer provider")
    d=game.device=NxpAir(model,game=True)
    d.fields={slot:"tag"}
    record=game.scan_sticker(storage,slot,card,full=True,uid=d.identity)
    # Only the target is inventoried twice. The second inventory binds
    # the byte snapshot to the same live sticker.
    expected=[i for i in range(4,-1,-1) for _ in range(2 if i==slot else 1)]
    require(d.groups==([1,7] if storage[3]==1 and model in ("SLIX","SLIX2") else []) and
            d.releases==[1]*5 and d.visits==expected and not d.checks_seen,
            "game failed to survey and release all five antennas")
    # Reuse the native slot buffer, including its count and status words.
    # Read A4 before A5 because A5 compacts the entries in place.
    report=Replay(stock)
    require(game.mem[0x650b:0x6515]==report.mem[0x650b:0x6515],
            "scan damaged PR03 list format tables")
    report.mem=game.mem
    report.scan_base=BUFFER
    report.mem[REQ+3],report.mem[REQ+11]=BUFFER,DESC
    details=report.report(DETAILS)
    prints=report.report(PRINTS)
    require(details==record and prints==card.to_bytes(2,"big"),"fresh PR03 details changed")
    # The summary itself is in wire order. The Android reader already
    # reverses that order and delivers the physical slot to the game.
    return (slot,card,game.reports[0],details,prints)


def update(stock,source,w):
    for accepted in (False,True):
        trial=Shutdown(stock,source)
        trial.start(accepted=accepted,ram=w.mem.copy())
        for event in ((ACCESS,CURRENT,READ),(ACCESS,CURRENT,WRITE),(COMPLETE,)):
            trial.event(*event)
        require(trial.log[-1]==("reset request" if accepted else "ordinary"),
                "stock selection changed after survey")


def denied(stock,app):
    for mode in ("tag","collision","dirty","no tx","idle","bad status","preamble","late"):
        w=writer(stock,app,{0:mode,2:"tag"})
        require(w.tick()==(6 if mode=="late" else COPY_FAILED) and not w.grants and not w.block_reads and
                w.device.visits==[0] and not w.writes and not w.device.lines,
                "advanced on an uncertain neighbour: "+mode)
        if mode=="late":
            require(w.device.preserved==mailbox(w) and w.mem[w.symbol["reader_fault"]] and
                    w.device.releases==[0],"late reply failed to isolate the port")
        update(stock,app,w)
    for mode in ("absent","denied","first occupied","last occupied"):
        fields={} if mode=="absent" else {2:"tag"}
        if mode=="first occupied":
            fields[1]="tag"
        if mode=="last occupied":
            fields[4]="tag"
        w=writer(stock,app,fields)
        w.approve=mode!="denied"
        require(w.tick()==(1 if mode=="absent" else COPY_FAILED) and not w.block_reads and
                not w.writes and w.grants==int(mode=="denied") and not w.device.lines,
                "unsafe action with "+mode)
        update(stock,app,w)
    print("12 missing, conflicting, denied and faulted surveys stopped before any block read or write.")
    print("24 update outcomes after survey stops passed.")


def previews(stock,app):
    for slot in range(5):
        w=writer(stock,app,{slot:"delayed"},slot=slot,start=0xffffffe7)
        order=[p for p in range(5) if p!=slot]+[slot]
        require(w.tick()==2 and w.grants==1 and w.block_reads==13 and not w.writes and
                w.device.visits==order and w.device.responded and
                w.device.releases==[1] and not w.device.lines and w.now<100 and
                w.device.moves==[(p,SURVEY_PROFILE[0] if level else SURVEY_PROFILE[0]^8)
                                 for a,b in zip(order,order[1:]) for p,level in ((a,0),(b,1))],
                "missed delayed sticker or wrong slot order")
    print("Five XAP antenna orders passed slow responses and clock rollover.")


def prepared(stock,app,card,prior=0,device=None):
    w=writer(stock,app,{2:"tag"},card=card,prior=prior)
    if device is not None:
        w.device=device
        w.storage[:4]=device.cc
    require(w.tick()==2 and w.grants==1 and w.block_reads==13 and not w.writes,
            "missing preview")
    w.command([1,3,0,0,0,1,prior>>8,prior&255,2 if prior else 1])
    require(w.tick()==3 and w.tick(True)==3 and w.tick(False,60)==4 and
            not w.writes,"button confirmation changed")
    return w


class NxpAir(Air):
    """Wire-order synthetic UIDs. No observed serials, keys or protected data."""
    profiles = {
        "SLIX":   (0x10,1,28,13),
        "SLIX2":  (0x08,1,80,39),
        "SLIX-S": (0x10,2,40,19),
    }

    def __init__(self,model,game=False):
        super().__init__({2:"tag"},game)
        variant,product,self.blocks,space=self.profiles[model]
        self.identity=[1,2,3,4,variant,product,4,0xe0]
        self.cc=[0xe1,0x40,space,1]
        self.model=model
        self.groups=[]
        self.locked=None
        self.status=self.checks_seen=0
        self.short=False
        self.events=[]
        self.quiet=False
        self.recheck=False
        self.failure=None
        self.isolations=[]

    def write(self,app,reg,value):
        if reg==0 and value==7:
            if self.fifo[:2]==[0x22,2]:
                # Stay Quiet has no reply. Exercise the same modem checks
                # and the same receive timer as the neighbouring antennas.
                RegisterModel.exchange(self,app)
                self.irq|=8
                self.poll,self.hits="silent",0
                return
            if self.quiet and self.fifo==[0x26,1,0]:
                self.isolations.append("listen")
                mode={"other":"tag","ignored":"tag","collision":"collision"}.get(self.failure,"silent")
                original=self.fields
                self.fields={app.slot:mode}
                try:
                    return super().write(app,reg,value)
                finally:
                    self.fields=original
        if self.quiet:
            require(reg!=0x28 and self.lines=={app.pins[app.wanted]},
                    "lost antenna during field check")
        return super().write(app,reg,value)

    def respond(self,app,cmd):
        if cmd[:2]==[0x22,2]:
            require(not self.quiet and not app.playing and cmd[2:]==self.identity,
                    "unexpected Stay Quiet")
            self.isolations.append("quiet")
            self.quiet=True
            return []
        if self.quiet:
            if cmd==[0x26,1,0]:
                return [0,49,self.identity[0]^int(self.failure=="other"),*self.identity[1:]]
            require(cmd==[0x22,0x26,*self.identity],"missing addressed Reset to Ready")
            self.isolations.append("ready")
            self.quiet=False
            self.recheck=True
            return [int(self.failure=="ready error")]
        if self.recheck and cmd==[0x26,1,0]:
            self.isolations.append("match")
            self.recheck=False
            return [0,49,self.identity[0]^int(self.failure=="changed"),*self.identity[1:]]
        if cmd[1] in (0xab,0xb8):
            require(not app.playing,"game requested write permission")
            self.checks_seen+=1
            self.events.append("status")
            if self.model=="SLIX2":
                require(cmd==[0x22,0xab,4,*self.identity],"bad NXP System Information request")
                reply=[0,0x24,self.status,0,0,0,0,0]
            else:
                require(self.model=="SLIX-S" and cmd==[0x22,0xb8,4,*self.identity,1,11],
                        "bad SLIX-S block protection range")
                reply=[0]*12+[self.status]
            return reply[:-1] if self.short else reply
        if cmd[:2]==[0x62,0x23]:
            require(app.storage[3]==1 and self.model in ("SLIX","SLIX2") and
                    len(cmd)==12 and cmd[2:10]==self.identity and cmd[10] in (1,7) and cmd[11]==5,
                    "unexpected six-block read")
            self.groups.append(cmd[10])
            reply=[0]
            for block in range(cmd[10],cmd[10]+6):
                self.events.append(("read",block))
                app.block_reads+=1
                reply.extend([int(block==self.locked),*app.storage[4*block:4*block+4]])
            return reply
        if cmd[:2]==[0x62,0x20]:
            self.events.append(("read",cmd[10]))
            reply=super().respond(app,cmd)
            if cmd[10]==self.locked:
                reply[1]=1
            return reply
        if cmd[:2]==[0x22,0x21]:
            guard=[1,0x2b,("read",0)]+([] if self.model=="SLIX" else ["status"])+[("read",cmd[10])]
            require(self.events[-len(guard):]==guard and not self.status and
                    not self.short and cmd[10]!=self.locked, "unchecked or protected write")
            self.events.append(("write",cmd[10]))
        else:
            self.events.append(cmd[1])
        return super().respond(app,cmd)


def check_field(stock,normal):
    """Use the linked XAP callback, without the synthetic permission hook."""
    source=linked(normal,None)
    empty_scan(source)
    require(source.mem[source.platform+2]==source.symbol["golden_pr03_approve_v"],
            "field test replaced the firmware callback")
    for model in NxpAir.profiles:
        d=NxpAir(model)
        w=prepared(stock,source,189,22,d)
        for phase in (4,4,4,5,6):
            require(w.tick()==phase,"wrong overwrite phase with tag isolation")
        require(w.storage==d.cc+sticker(189)[4:] and w.writes==[1,11,12,1] and
                d.isolations==["quiet","listen","ready","match"]*7 and
                not d.lines and not d.quiet and w.grants==7,
                model+" missing an addressed field check")
        update(stock,source,w)
    for failure in ("other","collision","ignored","ready error","changed"):
        w=writer(stock,source,{2:"tag"},prior=22)
        d=w.device=NxpAir("SLIX2")
        d.failure=failure
        w.storage[:4]=d.cc
        before=w.storage.copy()
        require(w.tick()==COPY_FAILED and not w.grants and not w.block_reads and
                not w.writes and not d.lines and not d.quiet and before==w.storage and
                d.isolations[:3]==["quiet","listen","ready"],
                failure+" allowed tag access or missed cleanup")
        update(stock,source,w)
    w=prepared(stock,source,189,22,NxpAir("SLIX2"))
    before=w.storage.copy()
    w.device.failure="other"
    require(w.tick()==COPY_FAILED and before==w.storage and not w.writes and
            not w.device.lines,"second responder before write was ignored")
    update(stock,source,w)
    print("Linked field check passed three overwrites, five failed previews and a late neighbour.",flush=True)
    return source


def check_copy_outcomes(stock,app):
    """Measure the result lifetime even when a heartbeat arrives."""
    results={}
    refusals=set()
    for cause in ("lock","geometry","short","partial","silent","removed","unreadable","identical"):
        if cause=="partial":
            w=prepared(stock,app,22,device=NxpAir("SLIX2"))
            require(w.tick()==4 and w.writes==[1],"first write did not finish")
            w.device.locked=2
        elif cause in ("removed","unreadable","identical"):
            # A confirmed duplicate goes straight to readback. Simulate a
            # lost target at release or a locked block during verification.
            w=writer(stock,app,{2:"tag"},prior=22)
            w.device=NxpAir("SLIX2")
            w.storage[:4]=w.device.cc
            require(w.tick()==2,"missing overwrite preview")
            w.command([1,3,0,0,0,1,0,22,2])
            require(w.tick()==3 and w.tick(True)==3,"unexpected confirmation")
            if cause=="removed":
                w.device.fields.clear()
                require(w.tick(False,60)==COPY_FAILED,"missing tag accepted")
            else:
                require(w.tick(False,60)==5,"identical tag prompted a write")
                if cause=="unreadable":
                    w.device.locked=1
        elif cause=="silent":
            w=writer(stock,app,{})
            require(w.tick()==1 and not w.writes,"silence reported a lock")
            w.command([1,4,0,0,0,1,0,0,0])
            require(w.log==[("reply",0,())],"cannot exit while waiting")
        else:
            w=writer(stock,app,{2:"tag"})
            d=w.device=NxpAir("SLIX2")
            w.storage[:4]=d.cc
            if cause=="geometry":
                d.blocks+=1
            elif cause=="lock":
                d.locked=1
            else:
                d.short=True
        failed=cause not in ("silent","identical")
        phase=COPY_FAILED if failed else 6
        if cause not in ("silent","removed"):
            require(w.tick()==phase,"unexpected outcome for "+cause)
        w.event(ACCESS,61,READ)
        report=w.log[-1][2]
        expected={"partial":3,"silent":1,"unreadable":3,"identical":4}.get(cause,2)
        require(report[6:8]==(phase,expected) and not w.device.lines,"bad status for "+cause)
        require(bool(report[14]&2)==(cause=="partial"),"incorrect write-attempt flag")
        if cause in ("lock","geometry","short"):
            refusals.add(report)
        before=w.storage.copy()
        w.command([1,2,0,0,0,1,0,0,0])
        require(w.log==[("reply",0,())],"heartbeat refused")
        early=w.tick(False,1199)
        after=w.tick(False,1)
        require(w.storage==before and w.writes==([1] if cause=="partial" else []) and
                not w.device.lines and not w.mem[w.symbol["updating"]],
                "unrequested write or update after "+cause)
        require(early==phase and after==(COPY_FAILED if failed else 0),
                "failure did not retain the session or terminal result did not release")
        results[cause]=(early,after)
        if cause in ("lock","partial"):
            check_waiting(w,stock,app)
    print("Distinct packets for locked, invalid geometry and short reply:",len(refusals))
    print("Copy phases at 1199 and 1200 ms after result:",results)


def check_waiting(w,stock,app):
    """Hold a recoverable refusal past the attempt limit with no further RF."""
    storage,writes=w.storage.copy(),w.writes.copy()
    events,visits=w.device.events.copy(),w.device.visits.copy()
    def idle(t):
        require(t.storage==storage and t.writes==writes and t.device.events==events and
                t.device.visits==visits and not t.device.lines and not t.mem[t.symbol["updating"]],
                "failed session reentered the reader or updater")
    def command(t,op,ok=True):
        t.command([1,op,0,0,0,1,0,0,0])
        require(t.log==[("reply",0 if ok else 0xa03,())],"unexpected failed-session command")
    for _ in range(52):
        command(w,2)
        require(w.tick(False,900)==COPY_FAILED and w.lights[-1][0]==5,
                "live owner lost the idle failure state")
    idle(w)
    require(len(set(w.lights[-10:]))>1 and ("exclusive",0) not in w.actions,
            "failure lost red pulse or reservation")
    command(w,3,False)
    w.command([1,1,0,0,0,2,0,22,2])
    require(w.log==[("reply",0xa03,())],"new attempt reused old scan")
    command(w,2)
    require(w.tick(True)==COPY_FAILED and w.tick(False,100)==COPY_FAILED,
            "short tap retried without the app")
    update(stock,app,w)
    for stop in ("exit","hold","lost","expired"):
        t=deepcopy(w)
        if stop=="exit":
            command(t,4)
        elif stop=="hold":
            require(t.tick(True)==COPY_FAILED and t.tick(True,2000)==6,"long hold failed")
        elif stop=="lost":
            t.event(REMOTE)
        else:
            require(t.tick(False,2880)==6,"heartbeat expiry missed")
        require(t.phase()==6 and t.tick(delta=1200)==0 and t.actions[-1]==("exclusive",0)
                and not t.mem[t.symbol["timer"]],"failed session could not exit via "+stop)
        idle(t)
    print("Idle copy failure held over 48 seconds with",len(writes),
          "prior writes. App exit, hold, disconnect, heartbeat expiry and update routing passed.")


def check_copy_exits(stock,app):
    """No automatic reset or further programming on a user exit."""
    base=prepared(stock,app,22,device=NxpAir("SLIX2"))
    for written in (False,True):
        if written:
            require(base.tick()==4 and base.writes==[1],"no first block")
        for why in ("exit","hold","disconnect","timeout"):
            w=deepcopy(base)
            if why=="exit":
                w.command([1,4,0,0,0,1,0,0,0])
                require(w.log==[("reply",0,())],"exit refused")
            elif why=="hold":
                require(w.tick(True)==4 and w.tick(True,2000)==6,"hold did not cancel")
            elif why=="disconnect":
                w.event(REMOTE)
            else:
                require(w.tick(False,3000)==6,"no contact timeout")
            require(w.phase()==6 and w.mem[w.symbol["state"]+1]==(3 if written else 1),
                    "wrong exit result "+why)
            require(w.tick(False,1200)==0 and w.storage==base.storage and w.writes==base.writes and
                    not w.mem[w.symbol["updating"]] and not w.device.lines and
                    w.actions[-1]==("exclusive",0),"unsafe exit "+why)
    print("Eight exits before and after block 1 returned to play without another write.")


class SurveyCuts(NxpAir):
    """Capture the linked survey at register submissions, before and after a reply."""
    field_steps=("quiet","listen","ready","match")

    def __init__(self):
        super().__init__("SLIX2")
        self.cuts={}

    def capture(self,app,label,done):
        require(app.firing and app.present and mailbox(app)[:2]==(1,done)
                and app.mem[app.symbol["in_tick"]],"bad checkpoint "+label)
        require(app.mem[app.symbol["golden_pr03_platform"]+2]==app.symbol["golden_pr03_approve_v"],
                "checkpoint with a simulated permission callback")
        self.cuts[label]=SimpleNamespace(mem=app.mem.copy(),writes=app.writes.copy(),
                                         storage=app.storage.copy())

    def start(self,app):
        word=app.mem[app.symbol["pr03_tx"]]
        tx=word==0x0700 and self.mode==0
        write=tx and self.fifo[:2]==[0x22,0x21]
        n=len(app.writes)
        step=None
        if app.phase()==4 and not n:
            if word&255==0x50 and not self.configuring:
                self.capture(app,f"switch {len(self.moves)%8}",0)
            if self.poll and word==0xff0d and self.hits==0 and app.slot!=app.wanted:
                self.capture(app,f"listen {app.slot}",0)
            if tx and app.slot==app.wanted:
                # These four commands run on a single energized antenna.
                if self.fifo==[0x22,2,*self.identity]:
                    step="quiet"
                elif self.fifo==[0x22,0x26,*self.identity]:
                    step="ready"
                elif self.fifo==[0x26,1,0] and (self.quiet or self.recheck):
                    step="listen" if self.quiet else "match"
                if step:
                    self.capture(app,"before "+step,0)
            if tx and self.fifo[1]==0xab:
                self.capture(app,"page status",0)
        if write:
            self.capture(app,f"before {n+1}",0)
        final=tx and app.phase()==5 and self.fifo==[0x62,0x23,*self.identity,7,5]
        super().start(app)
        if step:
            require(self.isolations[-1]==step,"incorrect field command order")
            self.capture(app,"after "+step,1)
        if write:
            self.capture(app,f"after {n+1}",1)
        if final:
            self.capture(app,"verification",1)

    def snapshots(self,overwrite=False):
        expected={f"switch {k}" for k in range(8)} | {f"listen {k}" for k in (0,1,3,4)}
        expected.update(("page status","verification"))
        expected.update(side+" "+step for side in ("before","after") for step in self.field_steps)
        for step in self.field_steps:
            a,b=self.cuts["before "+step],self.cuts["after "+step]
            require(not a.writes and not b.writes and a.storage==b.storage,
                    "field check modified the tag")
        blocks=[1,11,12,1] if overwrite else [1,*range(2,13),1]
        for k,block in enumerate(blocks,1):
            expected.update((f"before {k}",f"after {k}"))
            a,b=self.cuts[f"before {k}"],self.cuts[f"after {k}"]
            pos=4*block
            require(len(a.writes)==k-1 and b.writes==a.writes+[block] and
                    a.storage[:pos]==b.storage[:pos] and a.storage[pos+4:]==b.storage[pos+4:],
                    "interrupted write crossed the intended block")
        require(self.cuts.keys()==expected,"missing survey checkpoints "+str(expected^self.cuts.keys()))
        return {(overwrite,label):old for label,old in self.cuts.items()}


class RegisterCost:
    """Synthetic costs. The optional on-air model also charges the field delays."""
    def __init__(self,cost,fixture,game=False):
        super().__init__(fixture,game)
        self.cost=cost
        self.sent=[]
        self.air_overhead=self.air_max=self.settles=0
        self.program_us=0

    def exchange(self,app):
        # Replies cost 8 ms. Neighbours have no reply, and pay the
        # polling cost until the real XAP clock comparison expires.
        writing=self.fifo[:2]==[0x22,0x21]
        if writing:
            self.sent.append(self.us)
        tx=len(self.fifo)
        reply=super().exchange(app)
        elapsed=8000
        if self.air_overhead:
            # Data at 26.48 kbit/s. Each direction adds a two-byte CRC.
            # Retain the original 8 ms floor for shorter exchanges.
            raw=((tx+len(reply)+4)*8000000+26479)//26480
            self.air_max=max(self.air_max,raw)
            elapsed=max(elapsed,raw+self.air_overhead)
        # A tag may commit before the controller gets its reply.
        self.us+=elapsed+(self.program_us if writing else 0)
        return reply

    def start(self,app):
        RegisterModel.start(self,app)
        self.us+=self.cost


class TimedAir(RegisterCost,Air):
    pass


class TimedNxp(RegisterCost,NxpAir):
    pass


def check_game_groups(source):
    """Measure a single game lookup and require exact coverage on both read paths."""
    def play(d,groups,card=22):
        game=deepcopy(source)
        game.device=d
        d.us=9000
        d.air_overhead=1000
        game.scan_sticker(d.cc+sticker(22)[4:],2,card,uid=d.identity)
        require(not d.checks_seen and not d.isolations and d.releases==[1] and
                not d.sent and d.groups==groups,"unexpected game radio access")
        if card:
            require(d.events==[1,0x2b,*[("read",i) for i in range(13)],1],
                    "game read skipped a block or the closing inventory")
        return d.us-9000

    for model in ("SLIX","SLIX2"):
        for cost in (50,125):
            single=TimedNxp(cost,model,game=True)
            single.cc[3]=0
            slow=play(single,[])
            group=TimedNxp(cost,model,game=True)
            group.locked=12 # A readable locked block can play.
            fast=play(group,[1,7])
            require(group.frames==6 and single.frames==16 and fast<slow and
                    group.starts<single.starts,"no lookup cost reduction")
            print(model,"game lookup at",cost,"us/register:",slow,"to",fast,
                  "us,",single.starts,"to",group.starts,"register transfers.")
    limited=TimedNxp(50,"SLIX2",game=True)
    limited.blocks=79
    play(limited,[1,7])
    for model in ("SLIX","SLIX2","SLIX-S"):
        d=TimedNxp(50,model,game=True)
        if model!="SLIX-S": d.blocks+=1
        play(d,[])
    unknown=TimedNxp(50,"SLIX2",game=True)
    unknown.identity[4]=0x18
    play(unknown,[])

    class Broken(TimedNxp):
        def respond(self,app,cmd):
            reply=super().respond(app,cmd)
            if cmd[:2]==[0x62,0x23] and cmd[10]==self.bad:
                if self.cut: return reply[:-1]
                reply[-5]=2 # Neither locked nor unlocked.
            return reply

    for start in (1,7):
        for cut in (True,False):
            d=Broken(50,"SLIX2",game=True)
            d.bad,d.cut=start,cut
            play(d,[1] if start==1 else [1,7],0)
            require(d.frames==(4 if start==1 else 5),"read retried after malformed group")
    print("Read-only game checked size, model, capability, four malformed groups and both SLIX2 sizes.")


def check_press(stock,app):
    """Measure the real timer rearm point, including synchronous register work."""
    w=writer(stock,app,{2:"tag"})
    d=w.device=TimedNxp(50,"SLIX2")
    w.storage[:4]=d.cc
    d.us=29000
    require(w.tick()==2 and w.grants==1,"missing timed preview")
    ready=[1,3,0,0,0,1,0,0,1]

    def sample(t,down=False,ms=20):
        t.device.us+=ms*1000
        t.now=t.device.us//1000
        return t.tick(down,0)

    def idle(t):
        require(t.device.starts==d.starts and t.grants==1 and
                not t.device.lines and not t.writes,"RF operation while waiting for user")

    # A held button when Android acknowledges the preview cannot confirm it.
    early=deepcopy(w)
    require(sample(early,True)==2,"early press")
    early.command(ready)
    require(sample(early,True)==3 and sample(early,False,100)==3,"early release accepted")
    idle(early)
    w.now=d.us//1000
    w.command(ready)
    before=d.starts
    require(sample(w)==3 and d.starts==before,"armed without an idle sample")
    for duration,phase in ((20,3),(751,3),(2000,6)):
        t=deepcopy(w)
        require(sample(t,True)==3 and sample(t,False,duration)==phase,
                f"unexpected {duration} ms release")
        idle(t)
    hold=deepcopy(w)
    require(sample(hold,True)==3 and sample(hold,True,2000)==6 and
            hold.lights[-1]==(5,255),"hold did not cancel locally")
    idle(hold)
    gone=deepcopy(w)
    require(sample(gone,False,3000)==6,"stale client retained confirmation")
    idle(gone)
    for fault in ("moved","second","contents","denied"):
        t=deepcopy(w)
        require(sample(t,True)==3,"press unexpectedly confirmed")
        if fault=="moved":
            t.device.fields.clear()
        elif fault=="second":
            t.device.fields[4]="tag"
        elif fault=="contents":
            t.storage[44]^=1
        else:
            t.approve=False
        before=t.storage.copy()
        require(sample(t,False,100)==COPY_FAILED and not t.writes and t.storage==before and
                not t.device.lines and t.mem[t.symbol["state"]+1]==2,
                "release ignored target change: "+fault)
    # Start one millisecond after an up sample. At 50 us per register
    # the previous implementation did not see the switch for 104.25 ms.
    for offset in range(0,20000,1000):
        t=deepcopy(w)
        start=t.device.us
        instants=[]
        while t.phase()==3 and len(instants)<7:
            when=t.device.us-start+20000
            instants.append(when)
            sample(t,offset<=when<offset+100000)
        require(t.phase()==4 and not t.writes and t.grants==2 and
                t.block_reads==26 and not t.device.lines and
                instants==list(range(20000,instants[-1]+1,20000)),
                f"missed or unverified tap at {offset} us")
    print("100 ms taps passed all 20 offsets. Early presses, hold, timeout and four release changes stopped.")


def check_cost(base,model=None):
    for cost in (25,50,75,100):
        w=deepcopy(base)
        d=w.device=TimedNxp(cost,model) if model else TimedAir(cost,{2:"tag"})
        d.us=start=(w.now+20)*1000
        stage=w.tick()
        sent=[t-start for t in d.sent]
        expected=model=="SLIX2" or cost in (25,50)
        require(stage==(4 if expected else COPY_FAILED) and w.writes==([1] if expected else []) and
                len(sent)==int(expected) and all(0<t<350000 for t in sent) and
                not d.lines and d.releases==[1] and not w.mem[w.symbol["reader_fault"]],
                "survey crossed deadline or failed to restore the field")
        require(not model or not expected or d.checks_seen==2,"missing page check in timing test")
        print(model or "Generic","survey timing in microseconds",cost,"per request,",d.starts,"requests,",
              d.frames,"frames, write at",sent,"finished at",d.us-start)


def check_block_groups(stock,app):
    """Verify every individual lock and the fallback without MBREAD."""
    for model in ("SLIX","SLIX2"):
        for block in range(1,13):
            w=writer(stock,app,{2:"tag"},prior=22)
            d=w.device=NxpAir(model)
            d.locked=block
            w.storage[:4]=d.cc
            before=w.storage.copy()
            groups=[1] if block<=6 else [1,7]
            require(w.tick()==COPY_FAILED and d.groups==groups and not d.lines and
                    not w.writes and w.storage==before and d.releases==[1],
                    f"{model} missed lock in block {block}")

    for model in NxpAir.profiles:
        d=NxpAir(model)
        d.cc[3]=0
        w=prepared(stock,app,189,22,device=d)
        for phase in (4,4,4,5,6):
            require(w.tick()==phase,"bad single-block overwrite on "+model)
        require(w.writes==[1,11,12,1] and w.storage==d.cc+sticker(189)[4:] and
                w.lights[-1]==(4,255) and not d.groups and not d.lines,
                "MBREAD capability ignored or single-block verification failed")
    print("24 individual locks stopped grouped reads. Three single-block overwrite controls passed.")


def check_target_changes(stock,app):
    """Interrupt the snapshot and the separate last poll on an overwrite."""
    class Change(NxpAir):
        def __init__(self, fault):
            super().__init__("SLIX2")
            self.fault=fault
            self.hit=False

        def respond(self,w,cmd):
            if w.grants==3:
                require(not self.hit and cmd[1]!=0x21,"continued after a changed target")
                if ((cmd[1]==0x20 and cmd[10]==self.fault) or
                        (cmd[1]==0x23 and self.fault in range(cmd[10],cmd[10]+6))):
                    # Truncate one addressed response, including the last
                    # one. Never trust bytes left from the previous tick.
                    self.hit=True
                    return super().respond(w,cmd)[:-1]
                if self.fault=="identity" and cmd[1]==1:
                    require(self.events[-1]==("read",12),"repolled before the snapshot")
                    response=super().respond(w,cmd)
                    self.hit=True
                    response[2]^=1
                    return response
                if self.fault=="size" and cmd[1]==0x2b:
                    require(self.events[-2:]==[("read",12),1],"missing last inventory")
                    response=super().respond(w,cmd)
                    self.hit=True
                    response[12]-=1
                    return response
            return super().respond(w,cmd)

    for fault in (0,1,12,"identity","size"):
        d=Change(fault)
        w=prepared(stock,app,189,22,d)
        before=w.storage.copy()
        require(w.tick()==COPY_FAILED and d.hit and not w.writes and w.storage==before and
                not d.lines and d.releases==[1]*3 and w.mem[w.symbol["state"]+1] in (2,3),
                f"lost target continued at {fault}")
        update(stock,app,w)
    print("Five partial or changed target responses preserved print 22 and passed ten updater outcomes.")


def check_write_margin(stock,app):
    """Delay only the final clock read before staging each overwrite block."""
    class Boundary(TimedNxp):
        def indirect(self,w,target):
            if not self.hit and target==w.symbol["golden_pr03_current"] and self.events[-5:]==self.guard:
                require(self.us<self.limit,"clock advanced past the test boundary")
                self.us=self.limit
                self.hit=True
            return super().indirect(w,target)

    w=prepared(stock,app,189,22,device=NxpAir("SLIX2"))
    blocks=[1,11,12,1]
    for i,block in enumerate(blocks):
        for elapsed in (309,310):
            t=deepcopy(w)
            d=t.device=Boundary(40,"SLIX2")
            d.us=start=(t.now+20)*1000
            d.air_overhead=1000
            d.program_us=20000
            d.limit=start+elapsed*1000
            d.hit=False
            d.guard=[1,0x2b,("read",0),"status",("read",block)]
            stage=t.tick()
            require(d.hit and not d.lines and d.releases==[1],"missed pre-write budget check")
            if elapsed==309:
                require(stage==(5 if i==3 else 4) and t.writes==blocks[:i+1] and
                        len(d.sent)==1 and d.limit<=d.sent[0] and d.us-start<350000,
                        "write did not fit in the remaining window")
            else:
                require(stage==COPY_FAILED and not d.sent and t.writes==blocks[:i] and t.storage==w.storage
                        and t.mem[t.symbol["state"]+1]==3,"late command reached the sticker")
                update(stock,app,t)
        require(w.tick() in (4,5) and w.writes==blocks[:i+1],"lost normal overwrite")
    print("Four commands at 309 ms completed. Four at 310 ms stopped before transmission. Eight updater outcomes passed.")


def check_same_slot(stock,app):
    """Separate a visible collision from a second object the radio cannot see."""
    for model in NxpAir.profiles:
        w=writer(stock,app,{2:"tag"},card=189,prior=22)
        w.device=NxpAir(model)
        w.storage[:4]=w.device.cc

        def refuse(stage,button=False,ms=20):
            for collision in (True,False):
                t=deepcopy(w)
                # Either the reader sees a collision, or the independent
                # provider rejects a field with one apparently valid reply.
                if collision:
                    t.device.fields[2]="collision"
                else:
                    t.approve=False
                require(t.tick(button,ms)==COPY_FAILED and t.storage==w.storage and
                        t.writes==w.writes and t.block_reads==w.block_reads and
                        t.grants==w.grants+int(not collision) and not t.device.lines and
                        t.device.releases[-1]==1 and not t.mem[t.symbol["reader_fault"]],
                        model+" unsafe same-slot response during "+stage)
                t.event(ACCESS,61,READ)
                status=t.log[-1][2]
                require(status[6:8]==(COPY_FAILED,3 if w.writes else 2) and
                        bool(status[14]&2)==bool(w.writes) and t.tick()==COPY_FAILED and
                        t.device.frames==w.device.frames+5+int(not collision) and
                        not t.mem[t.symbol["updating"]],model+" bad failure or automatic retry")
                update(stock,app,t)

        refuse("preview")
        require(w.tick()==2 and not w.writes,"missing used sticker preview")
        w.command([1,3,0,0,0,1,0,22,2])
        require(w.tick()==3 and w.tick(True)==3,"missing button press")
        refuse("release",ms=60)
        require(w.tick(False,60)==4 and not w.writes,"missing button confirmation")
        for block in (1,11,12,1):
            refuse("block "+str(block))
            require(w.tick() in (4,5) and w.writes[-1:]==[block],"bad overwrite control")
        refuse("verification")
        require(w.tick()==6 and w.writes==[1,11,12,1] and w.storage==w.device.cc+sticker(189)[4:],
                "uncontested overwrite failed")
    print("42 target collision or independent denial stops, 84 updater outcomes and three overwrite controls passed.")


def check_permission_time(stock,app):
    """Charge only two clean 8 ms listens. No extra RF commands are modeled."""
    for model in ("SLIX","SLIX2","SLIX-S"):
        base=prepared(stock,app,22,device=NxpAir(model))
        for cost in (25,40):
            for delay in (0,16000):
                t=deepcopy(base)
                d=t.device=TimedNxp(cost,model)
                d.air_overhead=1000
                d.program_us=20000
                d.us=start=(t.now+20)*1000
                t.permission_us=delay
                expected=not delay or cost==25 or model!="SLIX-S"
                require(t.tick()==(4 if expected else COPY_FAILED) and t.grants==base.grants+1 and
                        t.writes==([1] if expected else []) and len(d.sent)==int(expected) and
                        not d.lines and d.releases==[1] and not t.mem[t.symbol["reader_fault"]] and
                        (d.us-start<350000 if expected else t.storage==base.storage),
                        "unexpected result with extra clearance time")
                print(model,cost,"us per register, clearance",delay,"us, write at",
                      [s-start for s in d.sent],"finished at",d.us-start,flush=True)


def check_airtime(stock,app,base,model):
    """Stress the first staging write, separately from the flat-time replay."""
    for cost,program in ((25,20000),(40,20000),(40,40000),(50,20000),(60,20000),(75,20000)):
        w=deepcopy(base)
        d=w.device=TimedNxp(cost,model)
        d.air_overhead=1000
        d.program_us=program
        d.us=start=(w.now+20)*1000
        stage=w.tick()
        sent=[t-start for t in d.sent]
        # SLIX2 uses two six-block reads, including all 12 lock statuses.
        # SLIX-S uses individual reads. At 40 us its late response can
        # follow a successful physical change without an acknowledgement.
        grouped=model=="SLIX2"
        submitted=grouped or cost<=40
        acknowledged=submitted and (grouped or program==20000)
        require(d.settles==5 and d.air_max==(14200 if grouped else 9064) and
                d.groups==([1,7] if grouped else [])
                and not d.lines and d.releases==[1] and w.writes==([1] if submitted else [])
                and len(sent)==int(submitted) and all(0<t<350000 for t in sent)
                and (not acknowledged or d.us-start<350000)
                and (stage,w.mem[w.symbol["state"]+1])==((4,0) if acknowledged else (COPY_FAILED,3)),
                "unexpected antenna, duration or write under air time stress")
        update(stock,app,w)
        print(model,"airtime stress",program,"us programming,",cost,"us per register,",
              "write at",sent,"finished at",d.us-start,"stage",stage,flush=True)


class BadSwitch(Air):
    """Present a bad drive readback on exactly one antenna transition."""
    def __init__(self,at):
        super().__init__({2:"tag"})
        self.at=at
        self.tripped=False

    def read(self,reg):
        value=super().read(reg)
        if (reg==0x28 and not self.tripped and not self.configuring and
                len(self.moves)==self.at):
            self.tripped=True
            return value^8
        return value


def check_drive(stock,normal,app):
    # A set TxEn bit alone does not establish the transmitter clock or
    # polarity. Keep both the configured and the live PR03 values exact.
    # Check the actual A05 admission decision. Both input modes can
    # use each of the three enabled collision levels. This does not
    # establish which sensitivity works on the physical antenna.
    cases=[(0,v,False) for v in (0,0x87,0x89,0x8e,0xcf,0x18f)]
    cases.extend((16,v,False) for v in (0,0x13,0x93,0x52,0x22,0x16,0x112))
    cases.extend((16,v,True) for v in (0x10,0x11,0x12,0x90,0x91,0x92))
    for offset,value,allowed in cases:
        limited=deepcopy(normal)
        limited.expected_registration=(316,limited.services)
        limited.mem[limited.platform+2]=PERMISSION
        limited.mem[limited.type5+offset]=value
        limited.advertise()
        limited.open_att()
        limited.open_link()
        limited.pair()
        require(limited.live_owner()==allowed and
                bool(limited.mem[limited.symbol["initialized"]])==allowed and
                limited.mem[limited.symbol["caps"]]==(0x3000 if allowed else 0),
                f"unexpected radio admission at {0x28+offset:#x} for {value:#x}")
        update(stock,limited,limited)
    for value in (0x81,0x8f,0x07):
        w=writer(stock,app,{2:"tag"})
        d=w.device
        d.antenna[0]=value
        require(w.tick()==6 and not w.writes and not d.loads and not d.frames and not d.routes
                and not w.lights and d.releases==[0] and w.mem[w.symbol["reader_fault"]],
                "mismatched native drive enabled writer")
        update(stock,app,w)
    for value in (0x89,0x87,0x0f):
        game=deepcopy(app)
        game.failure="drive"
        d=game.device=RegisterModel(game=True)
        d.antenna[0]=value
        game.scan_sticker(CAPABILITY+sticker(22)[4:],2,0)
        require(not d.loads and not d.frames and d.releases==[0] and
                game.mem[game.symbol["reader_fault"]],"mismatched drive enabled game")
        update(stock,app,game)
    print("19 radio configurations and six live drive mismatches checked. All 50 updater outcomes passed.")


def check_transmitter(stock,app):
    """Verify the real survey binding against several factory load trims."""
    # PR03 sets TxAmp and TxCon in its startup sequence and never supplies
    # Txl. Vary both nibbles of that register on the independent reader.
    from pr03_antenna import CONFIG
    from pr03_packing import link_type5
    # The A05 compiler branches immediately after storing the snapshot
    # pointer. With mode 7 in AL and a null pointer in AH this must fail
    # before the first register access. Try both modes and an invalid one.
    for mode,saved in ((7,0),(0,0),(1,app.type5)):
        test=deepcopy(app)
        test.visited.clear()
        test.mem[AL],test.mem[AH]=mode,saved
        test.run(test.symbol["configure"])
        require(test.mem[Y]==STACK and not test.mem[AL] and
                test.symbol["golden_pr03_register"] not in test.visited,
                "missing snapshot or unsupported protocol reached the reader")
    tx=dict(CONFIG)
    require((tx[0x29],tx[0x2a])==(0x10,1) and 0x2b not in tx,"PR03 transmitter setup changed")
    reservation="golden_pr03_type5 = . ; . = . + 18;"
    for offset,value in ((1,0x10),(2,9),(3,10)):
        fixed=SURVEY_PROFILE.copy()
        fixed[offset]=value
        try:
            link_type5(reservation,fixed)
        except ValueError as exc:
            require("incompatible Type 5" in str(exc),"incorrect transmitter refusal")
        else:
            raise ValueError("accepted a fixed transmitter override")
    for trim in (0,0x0a,0x85,0xff):
        w=writer(stock,app,{2:"tag"},prior=22)
        d=w.device=NxpAir("SLIX2")
        w.storage[:4]=d.cc
        d.home=d.home.copy()
        d.home[3]=d.antenna[3]=trim
        require(d.home[1:3]==[tx[0x29],tx[0x2a]] and w.tick()==2 and w.block_reads==13 and
                not w.writes and d.releases==[1] and not d.lines and d.antenna==d.home and
                len(d.tuning_trace)==132 and d.visits[:5]==[0,1,3,4,2],
                "survey disturbed native transmitter setup")
    # A mismatch before TxEn must never lead to a frame. A mismatch when
    # returning ownership must withhold it from the game. Check both
    # independent stock update outcomes on the resulting application.
    for mode in (0,7):
        for reg in (0x29,0x2a,0x2b):
            w=writer(stock,app,{2:"tag"},prior=22)
            d=w.device=NxpAir("SLIX2")
            w.storage[:4]=d.cc
            before=w.storage.copy()
            d.injection=(mode,reg,"read")
            require(w.tick()==(COPY_FAILED if not mode else 6) and not w.writes and
                    before==w.storage and not d.lines and d.releases==[int(not mode)] and
                    bool(w.mem[w.symbol["reader_fault"]])==bool(mode) and
                    (w.block_reads==13 if mode else not d.frames),
                    f"unsafe readback at {reg:#x} during mode {mode}")
            update(stock,app,w)
    print("Native transmitter retained for four trims. Six mismatches and 12 updater outcomes passed.")


def check_switches(stock,app):
    for step in range(1,9):
        w=writer(stock,app,{2:"tag"})
        d=w.device=BadSwitch(step)
        require(w.tick()==COPY_FAILED and d.tripped and len(d.moves)==step and
                d.visits==[0,1,3,4][:(step+1)//2] and not d.lines and d.releases==[1] and
                not w.grants and not w.writes and not w.block_reads,
                "bad antenna transition reached another tag")
        update(stock,app,w)
    print("All eight incorrect switch readbacks stopped the sweep and preserved both update decisions.")


def complete(stock,app,player,card,prior=0):
    w=prepared(stock,app,card,prior)
    if not prior:
        check_cost(w)
        for reason in ("second","denied","disconnect"):
            stopped=deepcopy(w)
            if reason=="second":
                stopped.device.fields[4]="tag"
            elif reason=="denied":
                stopped.approve=False
            else:
                stopped.event(REMOTE)
            require(stopped.tick()==(6 if reason=="disconnect" else COPY_FAILED) and not stopped.writes and not stopped.device.lines,
                    "confirmation survived "+reason)
        print("A second sticker, revoked permission and a disconnected peer each prevented a confirmed write.")
    expected=[1,11,12,1] if prior else [1,*range(2,13),1]
    for block in expected:
        require(w.tick() in (4,5) and w.writes[-1:]==[block], "wrong publication order")
    require(w.phase()==5 and w.tick()==6 and w.lights[-1]==(4,255) and
            w.tick(delta=1200)==0 and w.writes==expected and
            w.storage==CAPABILITY+sticker(card)[4:] and not w.device.lines and
            w.device.releases==[1]*w.grants and len(w.device.moves)==8*w.grants and
            w.grants==len(expected)+3,
            "survey did not finish, verify or restore every antenna")
    scan=deepcopy(player)
    scan.device=RegisterModel(game=True)
    scan.scan_sticker(w.storage,2,card)
    require(scan.device.releases==[1],"new game reader failed to release the slot")
    update(stock,app,w)
    print("Print",card,"passed",w.grants,"surveys,",len(expected),"block writes, verification and fresh play.")
    print(w.device.starts,"register transfers and",len(w.device.releases),"restored antenna windows.")


def check_nxp(stock,app,model):
    # Rejection before preview must leave even a previously used card unchanged.
    cases=["geometry","lock","unknown"]
    if model=="SLIX":
        cases+=["reserved type"]
    else:
        cases+=["short"]
        # SLIX2 low and high page read/write bits. SLIX-S protection
        # reply for the last mapped block, including its individual lock.
        cases+=([1,2,16,32] if model=="SLIX2" else [1,2,4])
    for reason in cases:
        w=writer(stock,app,{2:"tag"},prior=189)
        d=w.device=NxpAir(model)
        w.storage[:4]=d.cc
        before=w.storage.copy()
        if reason=="geometry":
            d.blocks+=1
        elif reason=="lock":
            d.locked=12
        elif reason=="unknown":
            d.identity[5]=0x7f
        elif reason=="reserved type":
            d.identity[4]=0x18
        elif reason=="short":
            d.short=True
        else:
            d.status=reason
        require(w.tick()==COPY_FAILED and not w.writes and w.storage==before and not d.lines and
                d.releases==[1],f"{model} did not reject {reason}")
    if model=="SLIX2":
        # Also exercise the alternate data-only geometry in isolation.
        other=writer(stock,app,{2:"tag"})
        other.device=NxpAir(model)
        other.device.blocks=79
        other.storage[:4]=other.device.cc
        require(other.tick()==2 and other.block_reads==13 and not other.writes and
                other.device.checks_seen==1 and not other.device.lines,"data-only size failed")
    w=prepared(stock,app,22,device=SurveyCuts() if model=="SLIX2" else NxpAir(model))
    expected=[1,*range(2,13),1]
    for block in expected:
        if block==3:
            # The third tick is mid-body. There is no full snapshot here.
            changes=["lock","contents","cc"]
            if model!="SLIX":
                changes.append("protected")
            for reason in changes:
                stopped=deepcopy(w)
                d=stopped.device
                if reason=="lock":
                    d.locked=block
                elif reason=="contents":
                    stopped.storage[4*block]^=1
                elif reason=="cc":
                    stopped.storage[1]=0x43
                else:
                    d.status=2 if model=="SLIX2" else 4
                before=stopped.storage.copy()
                require(stopped.tick()==COPY_FAILED and stopped.writes==[1,2] and
                        stopped.storage==before and not d.lines and stopped.lights[-1][0]==5,
                        model+" continued after "+reason)
                update(stock,app,stopped)
        require(w.tick() in (4,5) and w.writes[-1:]==[block],model+" publication order")
    require(w.phase()==5 and w.tick()==6 and w.lights[-1]==(4,255) and
            w.writes==expected and w.storage==w.device.cc+sticker(22)[4:] and
            not w.device.lines and w.device.releases==[1]*w.grants,
            model+" verification failed")
    scan=deepcopy(app)
    scan.device=NxpAir(model,game=True)
    scan.scan_sticker(w.storage,2,22,uid=scan.device.identity)
    require(scan.device.releases==[1] and not scan.device.checks_seen,
            model+" reader retained field or checked write permissions")
    update(stock,app,w)
    print(model,"passed",len(cases),"preview rejections,",len(changes),
          "mid-body stops, 13 writes, verification, play and",2*(len(changes)+1),"update outcomes.")
    return w.device.snapshots() if model=="SLIX2" else {}


def overwrite_cuts(stock,app):
    """Check every distinct modeled image while replacing a nonempty tag."""
    w=prepared(stock,app,189,22,device=SurveyCuts())
    blocks=[1,11,12,1]
    for i in range(1,len(blocks)+1):
        require(w.tick()==(5 if i==4 else 4) and w.writes==blocks[:i],
                "wrong SLIX2 overwrite step")
    require(w.tick()==6 and w.lights[-1]==(4,255) and
            w.storage==w.device.cc+sticker(189)[4:] and not w.device.lines,
            "SLIX2 overwrite verification failed")
    cuts=w.device.snapshots(overwrite=True)
    # A register completion only models submission. For each command
    # compare the images before the request and after an assumed commit.
    # It cannot establish what a real interrupted RF write would leave.
    distinct={}
    for point in cuts.values():
        count=len(point.writes)
        require(point.writes==blocks[:count],"out-of-order interruption")
        expected=22 if count==0 else 189 if count==4 else 0
        require(count in (0,4) or point.storage[4:8]==[3,0,0xfe,0],
                "published a partially replaced record")
        if count in distinct:
            require(point.storage==distinct[count],"unstable interrupted image")
            continue
        distinct[count]=point.storage
        scan=deepcopy(app)
        scan.device=NxpAir("SLIX2",game=True)
        scan.scan_sticker(point.storage,2,expected,uid=scan.device.identity)
        require(scan.device.releases==[1] and not scan.device.checks_seen,
                "interrupted SLIX2 scan kept the antenna or requested permission")
    require(len(distinct)==5 and len(cuts)==30,"missing overwrite checkpoints")
    print("30 SLIX2 overwrite checkpoints. Five fresh scans returned 22, empty, empty, empty, 189.")
    return cuts


def check_candidate(stock,app):
    """A game match can prompt inspection. Only the same verified medium can be written."""
    scan=deepcopy(app)
    scan.cards=[[],[],[bytes([0xaa,0,0,22,1,2,3,4,5,6])],[],[]]
    scan.check_mask(0x9f)
    # The first two tests model a silent card or a second object under
    # the sticker. Neither establishes a compatible writable target.
    for replies in ({},{2:"tag"}):
        w=writer(stock,scan,replies)
        w.approve=False
        require(w.tick()==COPY_FAILED and not w.writes and not w.block_reads and
                not w.device.lines and w.grants==int(bool(replies)),
                "inconclusive single-card check allowed access")
    # Synthetic only. Assume the independent adapter has identified the
    # single observed object and verified a writable, mapped data area.
    for body in ([255]*48,[3,255,0,100]+[7]*44,[9]+sticker(22)[5:],
                 [3,0,0xfe,0]+[0]*43+[1]):
        w=writer(stock,scan,{2:"tag"},card=189)
        w.device=NxpAir("SLIX2")
        before=w.device.cc+body
        w.storage=before.copy()
        require(w.tick()==2 and not w.writes,"opaque content blocked inspection")
        w.event(ACCESS,61,READ)
        require(w.log[-1][2][12:15]==(0,0,0),"opaque payload bypassed consent or spoofed preview")
        w.command([1,3,0,0,0,1,0,0,1])
        require(w.log==[("reply",0xa03,())] and w.phase()==2 and w.storage==before,
                "empty-tag acknowledgement accepted for unknown contents")
        w.command([1,3,0,0,0,1,0,0,2])
        require(w.tick()==3 and w.tick(True)==3 and w.tick(False,60)==4 and
                not w.writes and w.storage==before,"overwrite before confirmation")
        for _ in range(14):
            if w.tick()==6:
                break
        require(w.phase()==6 and w.lights[-1]==(4,255) and w.storage==w.device.cc+sticker(189)[4:]
                and w.writes[0]==w.writes[-1]==1 and all(1<=b<=12 for b in w.writes)
                and not w.device.lines,"overwrite or verification failed")
    print("One game record triggered inspection. Two inconclusive cases stopped, four opaque payloads verified.")


def check_native_veto(stock,app):
    """A native observation can refuse a request, never approve RF access."""
    from pr03_antenna import BUFFER
    s=app.symbol
    scan=deepcopy(app)
    m=scan.mem
    test=Shutdown(stock,app)
    scan.cards=[[] for _ in range(5)]
    one=bytes([0xaa,0,0,22,1,2,3,4,5,6])
    two=bytes([0xaa,1,0,189,1,2,3,4,5,7])
    counts=[0,0]

    def request(allowed,only=None):
        # Fork at this observation so all five physical locations start
        # with the same first session, native slot memory and idle link.
        for slot in range(5):
            ram=m.copy()
            test.actions.clear()
            test.start(ram=ram)
            before=mailbox(test)
            test.command([1,1,0,0,0,1,0,22,slot])
            accepted=allowed and (only is None or only==slot)
            if not accepted:
                require(test.log==[("reply",0xa03,())] and not test.actions and
                        not ram[s["timer"]] and not ram[s["port_state"]] and
                        ram[s["state"]:s["state"]+186]==m[s["state"]:s["state"]+186] and
                        mailbox(test)==before,"native veto consumed session or changed the port")
            else:
                require(test.log==[("reply",0,())] and test.actions==[("exclusive",1),"schedule"],
                        "clean rescan prevented retry")
            counts[int(accepted)]+=1

    # No scan, partial scans and mixed native stacks must all refuse
    # entry before a timer, session or shared peripheral is claimed.
    request(False)
    scan.cards[1],scan.cards[4]=[one,two],[two]
    scan.check_mask(31)
    request(False)
    update(stock,app,scan)
    scan.cards[1]=scan.cards[4]=[]
    for target in range(5):
        scan.cards[target]=[one]
        scan.check_mask(31)
        request(True,target)
        scan.cards[target]=[]
    scan.cards[2]=[one,two]
    scan.check_mask(31)
    request(False)
    scan.cards[2],scan.cards[4]=[one],[two]
    scan.check_mask(31)
    request(False)
    scan.cards[2]=scan.cards[4]=[]
    # The app uses the upper three bits to specify the scan mode.
    for mask in (31,0x9f,0xbf,0xdf,0xff):
        scan.check_mask(mask)
        request(True)
    # Even all 30 partial masks together cannot establish a single scan.
    for mask in range(1,31):
        scan.check_mask(0x80|mask)
        request(False)
    scan.scan_sticker(sticker(22),2,22,full=True)
    request(True,2)

    def observe(n,result,mapped=0,mask=31,elapsed=0,age=265):
        # The request clock is 9 ms. Exercise rollover at the scan boundary.
        start=(9-age)&0xffffffff
        m[AH],m[AL]=divmod(start,65536)
        scan.run(s["board_pr03_scan_start"])
        m[BUFFER:BUFFER+10]=[0,0,n,0,0,0,0,result,0,0]
        m[AL],m[AH],m[Y]=BUFFER,mask,STACK-3
        now=(start+elapsed)&0xffffffff
        m[STACK-3:STACK]=[mapped,now>>16,now&65535]
        scan.run(s["board_pr03_observe"])
        require(m[Y]==STACK-3,"veto callback damaged stack")
        m[Y]=STACK

    for n,result,mapped in ((0,0x900,0),(1,0xa003,0),(2,0,4),(0,0,4),(36,0,0)):
        observe(n,result,mapped)
        request(False)
        observe(0,0xa003)
        request(True)
    observe(1,0)
    request(True,2)
    for mask in (0,32):
        observe(0,0,mask=mask)
        request(False)
    update(stock,app,scan)
    for age in (2999,3000):
        observe(1,0,4,age=age)
        request(age<3000,2)
        observe(1,0,4,elapsed=age,age=age)
        request(age<3000,2)
    require(counts==[251,59],"incomplete native scan matrix "+str(counts))
    print("Native scan refused 251 requests, allowed 59 starts and passed four update outcomes.")


def check_survey(stock,normal,gate,quiet_reader):
    require(quiet_reader.registration==(281,quiet_reader.services) and
            not quiet_reader.transfers and not quiet_reader.status_sent,
            "reader recovery did not leave a quiet game connection")
    require(normal.process==gate.symbol["golden_event"],"unregistered controller")
    compiled=check_field(stock,normal)
    check_transmitter(stock,compiled)
    check_game_groups(linked(normal,False))
    limited=linked(normal,False)
    empty_scan(limited)
    refused=Shutdown(stock,limited)
    refused.start(ram=limited.mem.copy())
    refused.command([1,1,0,0,0,1,0,22,2])
    require(refused.log==[("reply",0xa03,())] and not refused.actions,
            "missing application permission started a writer")
    from pr03_packing import check_port, check_reports, check_system_inputs
    from pr03_start import check_catalog_commands
    app=linked(normal)
    check_reports(stock,app)
    check_native_veto(stock,app)
    # Use a native scan on both fixtures so permission alone distinguishes them.
    empty_scan(app)
    check_port(stock,app)
    check_system_inputs(stock,app)
    check_catalog_commands(app,Shutdown(stock,app))
    denied(stock,app)
    check_candidate(stock,app)
    check_copy_outcomes(stock,app)
    check_copy_exits(stock,app)
    previews(stock,app)
    check_drive(stock,normal,app)
    check_switches(stock,app)
    check_press(stock,app)
    check_block_groups(stock,app)
    check_target_changes(stock,app)
    check_write_margin(stock,app)
    check_same_slot(stock,app)
    check_permission_time(stock,app)
    complete(stock,app,limited,22)
    complete(stock,app,limited,189,22)
    cuts={}
    for model in NxpAir.profiles:
        # Preserve the isolated timing controls. Capture every restart
        # from an unmodified board binding, including the RF callback.
        if model!="SLIX":
            baseline=prepared(stock,app,22,device=NxpAir(model))
            check_cost(baseline,model)
            check_airtime(stock,app,baseline,model)
        cuts.update(check_nxp(stock,compiled,model))
    cuts.update(overwrite_cuts(stock,compiled))
    print("No hardware, image or physical writes. Compiled permission at all restart points. RF simulated.")
    return cuts
