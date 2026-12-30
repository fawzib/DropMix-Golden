"""Exercise the PR03 v6 application-selection gates entirely in volatile RAM.

Run the original current-application decision routines. Model the storage
helpers, omit all persistence and stop at the reset request. This test has
no transport, OTA payload, device access or loader implementation.
"""
from pathlib import Path
import sys

from pr03_play import AH, AL, STACK, Y, check_pr03, instructions, require
from pr03_update import ACCESS, COMPLETE, CURRENT, READ, WRITE, UpdateReplay


class Choices(UpdateReplay):
    def __init__(self, apk):
        super().__init__(apk)

        def extend(region,data):
            self.ops.update(instructions(data,region.start-0x2000,
                                         [(0x30ae,0x30d2),(0x31a6,0x31ee)]))
        check_pr03.verify(apk,observe=extend)

    def call(self,target):
        m,sp = self.mem,self.mem[Y]
        if target==0x30ae:
            self.run(target)
        elif target==0x31a6:
            # The standalone test supplies the public v6 choice here. In
            # the joined replay PR03 must pass Android's byte unmodified.
            require(m[AL]==self.selection_word and m[AL] in (0,0xdead),
                    "unexpected application choice")
            self.log.append("selection")
            if m[AL]==0xdead:
                m[AL] = 0
            self.run(target)
        elif target==0x3253:
            self.ops_seen.append("setup")
            require(not m[AL] and not m[AH] and not m[sp],"unexpected setup request")
            m[AL] = 0
        elif target==0x305d:
            self.ops_seen.append("locate")
            m[AL] = int(self.fail=="locate")
            if not m[AL]:
                m[0x6d57] = 1
        elif target==0x3049:
            self.ops_seen.append("format")
            require(sp<=m[AL]<STACK,"bad format destination")
            m[m[AL]] = self.variant
            m[AL] = int(self.fail=="format")
        elif target in (0x304f,0x3053):
            require(target==(0x304f if self.variant else 0x3053),"wrong read branch")
            self.ops_seen.append("current")
            index = m[AL]+(0 if self.variant else 2)
            require(sp<=index<STACK,"bad current application destination")
            m[index] = 1
            m[AL] = int(self.fail=="current")
        elif target in (0x30d2,0x3132):
            require(target==(0x3132 if self.variant else 0x30d2),"wrong selection branch")
            self.ops_seen.append("commit")
            # Treat each persistence helper as an opaque SDK dependency.
            # Only its return value is modeled. No I2C or EEPROM access.
            m[AL] = int(self.fail=="commit")
        else:
            super().call(target)

    def trial(self,variant,busy,fail,*,ram=None,retry=False):
        require(not retry or fail=="commit", "only retry a rejected selection")
        self.start(accepted=fail is None,busy=busy,ram=ram)
        self.variant,self.fail,self.ops_seen = variant,fail,[]
        m = self.mem
        self.event(ACCESS,CURRENT,READ)
        expected = ["setup","locate","format","current"]
        if fail in ("locate","format","current"):
            require(self.ops_seen==expected[:expected.index(fail)+1] and
                    self.log==[("reply",0,(255,))] and not m[0x6cc1] and not m[0x6d58],
                    f"read failure did not report unknown application ({fail})")
            return
        require(self.log==[("reply",0,(1,))] and self.ops_seen==expected,
                "current application read did not return the modeled value")
        self.ops_seen.clear()
        # Test the selection stage separately after a good current read.
        if fail=="format again":
            self.fail = "format"
        if fail=="already selected":
            m[0x6d58] = 1
        self.event(ACCESS,CURRENT,WRITE)
        requested = [] if fail=="already selected" else ["setup","format"]
        if fail in ("commit",None):
            requested.append("commit")
        accepted = fail is None
        require(self.ops_seen==requested and m[0x6cc1]==int(accepted) and
                m[0x6d58]==int(accepted or fail=="already selected"),
                f"wrong selection state ({fail})")
        require(self.log[1:]==["selection",("reply",0 if accepted else 0xa41,())]+
                (["disconnect"] if accepted else []),"wrong response or premature disconnect")
        if retry:
            # Exercise a second explicit host request on the same live
            # connection. Never manufacture a reset after a refused write.
            self.ops_seen.clear()
            self.fail = None
            before = len(self.log)
            self.event(ACCESS,CURRENT,WRITE)
            require(self.ops_seen==["setup","format","commit"] and
                    self.log[before:]==["selection",("reply",0,()),"disconnect"] and
                    m[0x6cc1]==m[0x6d58]==1, "retry lost selection or disconnected early")
            # The linked shutdown assertion also tracks the outcome of
            # the most recent selection, including a successful retry.
            self.accepted = accepted = True
        self.event(COMPLETE)
        require(self.log[-1]==("reset request" if accepted else "ordinary") and
                m[0x6e12]==int(busy), "wrong close after selection")


def check(apk):
    test = Choices(apk)
    for variant in (0,1):
        for busy in (False,True):
            for fail in ("locate","format","current","format again","already selected","commit",None):
                test.trial(variant,busy,fail)
    print("28 stock decision cases. Twelve unknown current reads, twelve refused selections,")
    print("four modeled successes reaching a reset request. Storage and Bluetooth simulated.")


if __name__=="__main__":
    if len(sys.argv)!=2:
        sys.exit("Supply a local APK with the verified Settings PR03 application.")
    check(Path(sys.argv[1]))
