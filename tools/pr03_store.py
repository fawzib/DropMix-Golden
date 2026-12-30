"""Exercise PR03 storage discovery on a reference v6 header, in memory only.

Use the original read-only header and check its source before emulating any
reads. The application under test comes from Settings. No loader code, board,
firmware transfer, protected record contents or EEPROM writes are used.
"""
from hashlib import sha256
from pathlib import Path
import re
import struct
import sys

from pr03_play import AH, AL, STACK, Y, check_pr03, instructions, require
from pr03_selection import Choices
from pr03_update import ACCESS, CURRENT, READ

# Header plus seven descriptors of the unmodified A05 SDK reference v6
# bootloader. The installed C3410 loader and storage layout remain unknown.
HEADER_SHA256 = "9620461a1ecc91a58ef8b5fbbbb4dbbd34021b191576a4a6f3fa03be140e9c82"
LOCATION = 0x6d57
REFERENCE = 0x3c00
ENABLE, INIT, CLOCK, READ_EEPROM = 0xe9fa, 0xea22, 0xea1b, 0xead6
ROM = {ENABLE:"I2cEnable", INIT:"I2cInit", CLOCK:"I2cConfigClock", READ_EEPROM:"I2cEepromRead"}
SETUP = (ENABLE, INIT, CLOCK, ENABLE)


def reference_header(source):
    """Read exactly the SDK header. Never load any bootloader instructions."""
    require(source.readline(96).strip()=="// Control Header", "wrong reference file")
    words = []
    for offset in range(0,62,2):
        row = re.fullmatch(r"@([a-fA-F0-9]{6}) +([a-fA-F0-9]{4})",source.readline(96).strip())
        require(row and int(row[1],16)==offset, "missing or displaced reference record")
        words.append(int(row[2],16))
    require(sha256(struct.pack(">31H",*words)).hexdigest()==HEADER_SHA256,
            "unexpected SDK v6 reference header")
    return tuple(words)


class Storage(Choices):
    """Replace the setup and location fixtures with Settings instructions."""
    def __init__(self,apk):
        super().__init__(apk)

        def extend(region,data):
            self.ops.update(instructions(data,region.start-0x2000,(
                (0x3049,0x3053), (0x305d,0x30ae), (0x31ee,0x321a), (0x3246,0x3288))))
        check_pr03.verify(apk,observe=extend)

    def begin(self,header,failure=None):
        self.header = header
        self.fault = failure
        self.setup = []
        self.reads = []
        self.version_reads = []
        self.variant,self.fail,self.ops_seen = 6,None,[]

    def call(self,target):
        m,sp = self.mem,self.mem[Y]
        if target==0x3253:
            self.ops_seen.append("setup")
            require(not m[AL] and not m[AH] and not m[sp],"unexpected setup arguments")
            previous = len(self.setup)
            self.run(target)
            require(tuple(self.setup[previous:])==SETUP and m[Y]==sp,"I2C setup order")
        elif target in (ENABLE,INIT,CLOCK):
            index = len(self.setup)%4
            require(target==SETUP[index],"unexpected I2C setup call")
            if target==ENABLE:
                require(m[AL]==int(index==3),"I2C enable order")
            elif target==INIT:
                require((m[AL],m[AH],m[sp],m[sp+1])==(255,255,2,7),"I2C pins or mode")
            else:
                require((m[AL],m[AH])==(15,21),"I2C clock")
            self.setup.append(target)
            m[AL] = 0
        elif target==0x305d:
            self.ops_seen.append("locate")
            require(not m[LOCATION],"unnecessary header lookup")
            self.run(target)
            require(m[Y]==sp and m[LOCATION]==(0 if m[AL] else REFERENCE),
                    "wrong shared location after lookup")
        elif target in (0x3246,0x31ee):
            self.run(target)
        elif target==READ_EEPROM:
            mode,count,dst = m[sp:sp+3]
            offset = m[AH]
            require((offset,count) in ((0,6),(6,56)) and m[AL]==0x50 and mode==1 and
                    sp<dst and dst+count//2<=STACK, "unexpected EEPROM request")
            self.reads.append((offset,count))
            if self.fault==offset:
                m[AL] = 1
                return
            words = self.header[offset//2:(offset+count)//2]
            require(len(words)==count//2,"incomplete reference input")
            m[dst:dst+len(words)] = words
            m[AL] = 0
        elif target in (0x3049,0x304f):
            # Execute the SDK address selection up to its record reader.
            # Use only the existing API fixture for the returned value.
            dst = m[AL]
            self.run(target,0x302a)
            require(m[AH]==dst and m[AL]==REFERENCE+(128 if target==0x3049 else 0),
                    "wrong version or current-application source")
            self.version_reads.append(m[AL])
            m[AL] = dst
            super().call(target)
        else:
            super().call(target)


def read_reference(name):
    if name=="-":
        return reference_header(sys.stdin)
    with Path(name).open(encoding="ascii") as stream:
        return reference_header(stream)


def settings_peer(stock,source,ram,header,gate=None):
    """One simulated PR03 update service on a copy of the running GD01 state.

    Android supplies its ordinary Settings choice. The radio, header, current
    application record and persistence result are fixture inputs. Stop the
    controller at its reset request, before supplying any loader response.
    """
    from pr03_start import Shutdown
    from pr03_update import COMPLETE, PROCESS, WRITE
    from pr03_reboot import window

    class Settings:
        extended = gate is None

        def read_setting(self,handle):
            if handle==56:
                # Version 6 is a static one-octet value in the registered
                # service prefix. It does not reach the PR03 access handler.
                require(not self.log and not self.version_seen,"unexpected protocol read")
                self.version_seen=True
                return self.mem[source.services+280]>>8
            require(handle==CURRENT and self.version_seen and not self.log,
                    "unexpected application read")
            self.event(ACCESS,CURRENT,READ)
            require(self.log==[("reply",0,(1,))] and self.reads==[(0,6),(6,56)] and
                    self.version_reads==[REFERENCE+128,REFERENCE],
                    "missing current application or header lookup")
            return self.log[0][2][0]

        def select_setting(self,payload):
            require(self.log==[("reply",0,(1,))] and payload==bytes([0]),
                    "unexpected Settings choice")
            self.selection_word=payload[0]
            self.ops_seen.clear()
            self.event(ACCESS,CURRENT,WRITE)
            require(self.ops_seen==["setup","format","commit"] and
                    self.log[1:]==["selection",("reply",0,()),"disconnect"] and
                    self.mem[0x6cc1]==self.mem[0x6d58]==1 and
                    self.mem[source.symbol["stopped"]]==int(self.extended) and
                    self.mem[source.symbol["updating"]]==int(self.extended) and
                    not self.mem[source.symbol["writer"]] and not self.mem[source.symbol["timer"]],
                    "Settings selection did not stop the writer before disconnect")

        def finish_setting(self):
            require(self.log[-1:] == ["disconnect"],"close without successful selection")
            self.event(COMPLETE)
            require(self.log[-1]=="reset request" and self.reads==[(0,6),(6,56)] and
                    len(self.setup)==8,"no controller reset request on link completion")
            if self.extended:
                require(len(self.power_calls)==2,"missing shutdown actions")
                print("Android Settings choice reached the compiled application. Writer stopped before close.")
            else:
                require(self.routed==[PROCESS]*3+[gate.symbol["reader_off"],gate.symbol["lights_off"]]
                        and window(self)==window(source),"quiet update used the stalled peripheral")
                print("Android Settings reached quiet callbacks without using the stalled peripheral.")
            print("PR03 requested reset. Storage commit, link completion and returning loader simulated.")

    if gate is None:
        class Running(Settings,Shutdown,Storage):
            pass
        peer=Running(stock,source)
    else:
        from pr03_packing import linked_updater
        class Quiet(Settings,Storage):
            pass
        peer=linked_updater(stock,source,gate,base=Quiet)
        peer.routed=[]
    peer.begin(header)
    peer.start(accepted=True,ram=ram.copy())
    peer.version_seen=False
    require(source.registration==(316 if peer.extended else 281,source.services) and
            peer.mem[source.services:source.services+281]==source.candidate and
            peer.mem[source.services+280]==0x0600 and
            peer.mem[source.symbol["extended"]]==int(peer.extended),
            "missing registered GD01 game and updater")
    return peer


def exercise(test,header,ram=None):
    """Run the same cases before and after the compiled writer, when supplied."""
    expected = [(0,6),(6,56)]
    for failure in (0,6,"checksum"):
        test.begin(header,failure)
        test.start(ram=ram.copy() if ram is not None else None)
        if failure=="checksum":
            # An accidental bit error in a descriptor must fail the stock check.
            test.header = header[:-1]+(header[-1]^1,)
        test.event(ACCESS,CURRENT,READ)
        n = 1 if failure==0 else 2
        require(test.log==[("reply",0,(255,))] and test.reads==expected[:n] and
                not test.version_reads and not test.mem[LOCATION] and not test.mem[0x6cc1]
                and not test.mem[0x6d58] and test.ops_seen==["setup","locate"],
                "failed lookup reported a current application or requested reset")
        test.header,test.fault = header,None
        test.event(ACCESS,CURRENT,READ)
        require(test.log[-1]==("reply",0,(1,)) and test.reads[n:]==expected,
                "same-link retry did not reload reference header")
        test.event(ACCESS,CURRENT,READ)
        require(test.log[-1]==("reply",0,(1,)) and test.reads[n:]==expected and
                test.version_reads==[REFERENCE+128,REFERENCE]*2 and len(test.setup)==12,
                "cached lookup skipped setup or read another header")
    for failure,retry in (("commit",False),("commit",True),(None,False)):
        test.begin(header)
        test.trial(6,False,failure,ram=ram.copy() if ram is not None else None,retry=retry)
        require(test.reads==expected and test.version_reads==[REFERENCE+128,REFERENCE]+
                [REFERENCE+128]*(1+int(retry)) and len(test.setup)==4*(2+int(retry)),
                "selection failed to reuse the verified location")
    print("SDK v6 header read in two calls. PR03 located shared records at 0x3C00 and 0x3C80.")
    print("Three lookup failures, three same-link retries and cached reads passed.")
    print("Selection refusal, retry and acceptance passed. Record results and commits simulated.")


if __name__=="__main__":
    if len(sys.argv)!=3:
        sys.exit("Supply a verified Settings APK and the SDK reference v6 bootloader.img or - for its header.")
    exercise(Storage(Path(sys.argv[1])),read_reference(sys.argv[2]))
