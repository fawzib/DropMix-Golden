"""Execute the shipped Firmware bridge and real game callbacks on both ARM ABIs.

Only emulated connections. No Java runtime, BLE, images sent or device access.
The original adapter and parser replays live in firmware/probe/.
"""
from hashlib import sha256
import os
from pathlib import Path
import struct
import sys
import unittest
from zipfile import ZipFile

from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn import arm_const as arm, arm64_const as arm64
from make_patch import APK, BUILD, ROOT

STOCK = (ROOT / "firmware/baselines/PR03/C3410_CSR_PR03_update.img").read_bytes()
FOLDER = ROOT / "firmware/custom"
REVISION = (FOLDER / "VERSION").read_text("ascii").strip()
IMAGE = f"C3410_CSR_{REVISION}_update.img"
RAW = (FOLDER / IMAGE).read_bytes()
MANIFEST = (FOLDER / "firmware.sha256").read_text("ascii").strip()
CUSTOM = "assets/firmware/custom.img"
MAPPING, READER, DISPLAY, OTA = 0x3000000, 0x3100000, 0x3101000, 0x3102000
MAIL, PEER, VERSION, WIDGET = MAPPING + 0x50008, 0x3110000, 0x3111000, 0x3112000
START, CONFIRM, CANCEL = 0x3113000, 0x3114000, 0x3115000


class Game:
    def __init__(self, wide):
        self.wide = wide
        self.addr = lambda a, b: a if wide else b
        a = self.addr
        self.width = w = a(8, 4)
        self.r0, self.lr, self.sp, self.pc = [
            getattr(arm64, 'UC_ARM64_REG_'+x) if wide else getattr(arm, 'UC_ARM_REG_'+y)
            for x,y in (('X0','R0'),('LR','LR'),('SP','SP'),('PC','PC'))]
        lib = 'lib/'+a('arm64-v8a','armeabi-v7a')+'/libil2cpp.so'
        self.u = u = Uc(a(UC_ARCH_ARM64, UC_ARCH_ARM), UC_MODE_ARM)
        if not wide:
            u.reg_write(arm.UC_ARM_REG_FPEXC, 1 << 30)  # IsScanning checks a float cooldown
        u.mem_map(0x200000,0x3200000)
        with ZipFile(APK) as apk:
            code = apk.read(lib)
            u.mem_write(0x260000,code[0x260000:0x2200000])
        # Replay just the generated RX edits on the original v21 functions.
        selected = False
        for row in (BUILD/'board.tsv').read_text().splitlines():
            fields = row.split('\t')
            if len(fields)==2:
                selected = fields[0]==lib
                if selected: self.digest = fields[1]
            elif selected and len(fields)==3 and fields[1]!='-':
                site = int(fields[0],16)
                if site>=0x260000:
                    u.mem_write(site,bytes.fromhex(fields[2]))
        if 'GOLDEN_APK' in os.environ:
            with ZipFile(os.environ['GOLDEN_APK']) as built:
                assert sha256(built.read(lib)).hexdigest()==self.digest
                assert built.read(CUSTOM)==RAW
                assert built.read("assets/firmware/custom.sha256").decode("ascii").strip()==MANIFEST
        self.late = a(0x16ddcdc,0x14c08a0)
        self.connect = a(0x1a80164,0x190eb98)
        self.revision = a(0x16ec758,0x14d2d04)
        self.final = a(0x1a7c2f8,0x1909f40)
        self.image = a(0x1a57ec4,0x18de3f4)
        self.asset = a(0x1a57f10,0x18de44c)
        self.load = a(0xed6760,0xb31ba0)
        self.stock = a(0xc45e40,0x858a9c)
        self.switch = a(0x1a77268,0x1903d4c)
        self.invoke = a(0xe74eac,0xac43b8)
        self.state, self.canvas = OTA+3*w, DISPLAY+6*w
        self.peer = OTA+a(72,44)
        self.newer = OTA+a(97,57)
        self.put(a(0x2d92460,0x2824d08),MAPPING)
        self.put(a(0x2cb5d90,0x27c3ab8),WIDGET)
        self.put(WIDGET+20*w,WIDGET+0x200)
        self.put(WIDGET+0x200,DISPLAY)
        for i,v in enumerate((WIDGET,CONFIRM,CANCEL)):
            self.put(DISPLAY+(3+i)*w,v)
        self.put(self.state,1)
        self.put(MAIL,1)
        u.mem_write(MAIL+112,REVISION.encode('ascii'))
        # ShowUpdatePrompt's IL2CPP metadata is initialized by the game.
        u.mem_write(a(0x2d06ffc,0x190def8+self.get(0x190e134)), b'\1')
        self.string(PEER,'synthetic-board-a')
        self.string(VERSION,'C3410_CSR_GTR_PR03')
        self.reads, self.calls = [], []
        self.permission = a(0x141ee80,0x117e594)
        self.found = a(0x16de7c8,0x14c1620)
        self.stubs = {self.permission:0, self.found:0, a(0x1a8029c,0x190ecec):OTA, a(0x1a77a00,0x190469c):1,
                      a(0x16dd3c4,0x14bfcd0):1, a(0x1a586f8,0x18dedd0):START,
                      a(0x1a562c8,0x18dc240):1909, a(0xb99138,0x798618):0}
        for p in [*self.stubs,self.invoke,self.switch,self.image,self.stock,self.load]:
            u.hook_add(UC_HOOK_CODE,self.runtime,begin=p,end=p)
        self.attach()
        u.mem_write(MAPPING+0x50100,RAW)

    def put(self,p,value):
        self.u.mem_write(p,value.to_bytes(4,'little'))

    def get(self,p):
        return int.from_bytes(self.u.mem_read(p,4),'little')

    def string(self,p,value):
        self.u.mem_write(p+2*self.width,struct.pack('<I',len(value))+value.encode('utf-16le'))

    def runtime(self,u,pc,*_):
        arg, arg1 = u.reg_read(self.r0), u.reg_read(self.r0+1)
        if pc==self.invoke:
            assert arg in (CONFIRM,CANCEL)
            u.reg_write(self.r0,OTA)
            u.reg_write(self.pc, self.addr(0x1a79df0,0x19072f0) if arg==CONFIRM else
                        self.addr(0x1a7817c,0x1905008))
            return
        if pc==self.switch:
            if getattr(self, 'guarding', False):
                return
            assert arg==OTA
            self.calls.append(arg1)
            self.put(self.state,arg1)
            self.put(self.canvas,{1:0,3:1,4:2}[arg1])
        elif pc==self.image:
            # Model the parser around the actual TextAsset.get_text call site.
            self.ret = u.reg_read(self.lr)
            u.reg_write(self.pc,self.asset)
            return
        elif pc in (self.stock,self.load):
            if pc==self.load:
                assert arg==MAPPING+0x50100 and arg1==len(RAW)
                assert u.mem_read(arg,arg1)==RAW
            self.reads.append('stock' if pc==self.stock else 'custom')
            u.reg_write(self.pc,self.ret)
            return
        u.reg_write(self.r0,self.stubs.get(pc,0))
        u.reg_write(self.pc,u.reg_read(self.lr))

    def event(self,p):
        u=self.u
        u.reg_write(self.sp,0x3300000)
        u.reg_write(self.lr,0x3310000)
        u.reg_write(self.r0, VERSION if p==self.revision else READER)
        u.reg_write(self.r0+self.addr(19,4), READER)
        u.emu_start(p,p+4,count=10000)
        assert u.reg_read(self.pc)==p+4,hex(u.reg_read(self.pc))

    def attach(self):
        self.event(self.connect)
        self.put(self.peer,PEER)
        self.event(self.revision)

    def transition(self, state):
        # Execute the emitted state hook up to Unity's original prologue.
        self.guarding = True
        try:
            self.u.reg_write(self.sp,0x3300000)
            self.u.reg_write(self.r0,OTA)
            self.u.reg_write(self.r0+1,state)
            self.u.emu_start(self.switch,self.switch+4,count=10000)
            assert self.u.reg_read(self.pc)==self.switch+4
            assert self.u.reg_read(self.r0)==OTA
            actual = self.u.reg_read(self.r0+1)
            self.put(self.state,actual)
            return actual
        finally:
            self.guarding = False

    def packet(self, length, second=False):
        # Execute each write call through the native adapter boundary.
        site=self.addr(0x1a7cf8c,0x190ae2c) if second else self.addr(0x1a76cd0,0x1903694)
        stop=self.addr(0x1c9b2e8,0x1b90218)
        self.u.reg_write(self.sp,0x3300000)
        if self.wide:
            self.u.reg_write(self.r0+5,length)
        else:
            self.put(0x3300004,length)
        self.u.emu_start(site,stop,count=80)
        assert self.u.reg_read(self.pc)==stop and self.u.reg_read(self.lr)==site+4
        assert self.u.reg_read(self.sp)==0x3300000

    def scan_result(self, flags, other=False, signal=-40):
        # Execute the actual signal comparison, scan decision and both exits.
        a,u=self.addr,self.u
        obj=PEER+0x300
        self.string(obj,'other-board' if other else 'synthetic-board-a')
        self.put(READER+a(0x118,0xb8),obj)
        self.put(WIDGET+a(16,8),flags)
        for register,value in ((self.sp,0x3300000),(self.r0+a(19,4),READER),
                               (self.r0+a(22,8),WIDGET),(self.r0+a(20,10),signal),
                               (self.r0,-70)):
            u.reg_write(register,value)
        accept,reject=a(0x16e1ce4,0x14c5778),a(0x16e1aa4,0x14c54f8)
        stop=u.hook_add(UC_HOOK_CODE,lambda cpu,*_:cpu.emu_stop(),begin=reject,end=reject)
        try:
            u.emu_start(a(0x16e1cb8,0x14c5748),accept,count=1000)
            assert u.reg_read(self.pc) in (accept,reject)
            assert self.get(WIDGET+a(16,8))==flags
            return u.reg_read(self.pc)==accept
        finally:
            u.hook_del(stop)

    def consume_revision_request(self):
        # Real LateUpdate branch through dispatch of the firmware read.
        # Supply Unity's metadata, an available read queue and a delegate.
        a, u = self.addr, self.u
        for i,(wide,small) in enumerate(((0x2c1dfd0,0x2776808),(0x2c1a6e8,0x2774b94),
                                         (0x2b9afe0,0x2734fd0),(0x2be7a48,0x275b534),
                                         (0x2c38080,0x278386c))):
            self.put(a(wide,small),START+16*i)
            self.put(START+16*i,START+256+16*i)
        for entry,result in ((a(0x16dee1c,0x14c1e30),0),(a(0xeeba2c,0xb48164),WIDGET),
                             (a(0x1fdf7d8,0x1f791fc),0)):
            if entry not in self.stubs:
                self.stubs[entry]=result
                u.hook_add(UC_HOOK_CODE,self.runtime,begin=entry,end=entry)
        u.reg_write(self.r0+a(19,4),READER)
        stop=a(0x16df2d4,0x14c2420)
        u.emu_start(a(0x16de238,0x14c0ef8),stop,count=80)
        assert u.reg_read(self.pc)==stop
        assert [u.reg_read(self.r0+i) for i in range(4)]==[READER,START+304,START+320,WIDGET]

    def tick(self,action=0,size=len(RAW)):
        if action:
            self.u.mem_write(MAIL+4,struct.pack('<5I',self.get(MAIL+4)+1,action,
                             self.get(MAIL+36),self.get(MAIL+40),size))
        self.event(self.late)
        assert self.get(MAIL+4)==self.get(MAIL+28)
        assert self.get(MAIL+24)%2==0
        return self.get(MAIL+32)


class FirmwareTest(unittest.TestCase):
    def test_swaps_and_clone(self):
        for wide in (False, True):
            g = Game(wide)
            a, u = g.addr, g.u
            summary, frame = a(0x16e6d6c,0x14cbdf0), a(0x143f3f4,0x11a5b18)
            send = a(0x16e0634,0x14c3ae8)
            packet, stack = 0x3200000, 0x3201000
            data = packet + 4*g.width
            u.reg_write(g.sp, stack)
            if wide:
                u.reg_write(arm64.UC_ARM64_REG_X21, packet)
                u.reg_write(arm64.UC_ARM64_REG_X19, READER)
            else:
                u.reg_write(arm.UC_ARM_REG_FP, stack)
                u.reg_write(arm.UC_ARM_REG_R4, READER)
                g.put(stack-0x3c, stack+32)
                g.put(stack+32, packet)
            # A card stays down while the menus open and close. Only the
            # validated A3 body changes. Preserve both possible headers.
            for overlay in (0,1,2,1,0):
                g.put(MAIL+128, overlay)
                for prefix in (2,3):
                    raw = bytes(range(1,20))
                    u.mem_write(data, raw)
                    g.put(stack+a(16,-0x4c), prefix-2)
                    u.emu_start(summary,summary+4,count=100)
                    self.assertEqual(u.reg_read(g.pc),summary+4)
                    expected = raw[:prefix]+bytes(15)+raw[prefix+15:] if overlay else raw
                    self.assertEqual(u.mem_read(data,len(raw)),expected)
                # The game color frame yields to Clone Card only.
                stop = frame+4 if overlay==2 else send
                u.emu_start(frame,stop,count=32)
                self.assertEqual(u.reg_read(g.pc),stop)
                self.assertEqual(u.reg_read(g.lr),frame+4)

    def test_firmware_starts_scan(self):
        for wide in (False,True):
            g=Game(wide)
            scanning=READER+g.addr(0x138,0xcc)
            scan=g.addr(0x16e662c,0x14cb520)
            starts=[]
            def start(cpu,*args):
                starts.append(cpu.reg_read(g.r0))
                cpu.mem_write(scanning,b'\1')
                cpu.reg_write(g.pc,cpu.reg_read(g.lr))
            g.u.hook_add(UC_HOOK_CODE,start,begin=scan,end=scan)
            g.put(g.peer,0)
            self.assertEqual(g.tick(),0)
            self.assertFalse(starts)  # no permission
            self.assertEqual(g.get(MAIL+48),0)
            g.stubs[g.permission]=1
            g.put(MAIL,0)
            g.tick()
            self.assertFalse(starts)
            g.put(MAIL,1)
            self.assertEqual((g.tick(),g.tick()),(0,0))
            self.assertEqual(starts,[READER])
            self.assertEqual(g.get(MAIL+48),3)
            g.stubs[g.found]=1
            self.assertFalse(g.scan_result(0,signal=-80))
            self.assertEqual(g.tick(),0)
            self.assertEqual(g.get(MAIL+48),5)
            g.u.mem_write(scanning,b'\0')
            g.attach()
            self.assertEqual((g.tick(),g.tick(2),g.tick(4)),(0,2,3))
            g.transition(9)
            self.assertEqual(g.tick(),3)  # application still attached
            g.put(g.peer,0)
            cooldown=READER+g.addr(0x140,0xd4)
            connecting=READER+g.addr(0xe8,0x90)
            g.u.mem_write(cooldown,struct.pack('<f',0.5))
            self.assertEqual(g.tick(),3)
            self.assertEqual(starts,[READER])
            g.put(cooldown,0)
            self.assertFalse(g.scan_result(256,other=True))
            self.assertEqual((g.tick(),g.tick()),(3,3))
            self.assertEqual(g.get(MAIL+48),3)  # wrong board
            self.assertFalse(g.scan_result(256,signal=-80))
            self.assertEqual(g.tick(),3)
            self.assertEqual(g.get(MAIL+48),5)
            self.assertTrue(g.scan_result(256))
            g.u.mem_write(scanning,b'\0')
            g.u.mem_write(connecting,b'\1')
            self.assertEqual(g.tick(),3)
            self.assertEqual(g.get(MAIL+48),4)
            self.assertEqual(starts,[READER]*2)
            g.u.mem_write(connecting,b'\0')  # attempt ended before OnConnect
            g.stubs[g.found]=0
            self.assertEqual((g.tick(),g.tick()),(3,3))
            self.assertEqual(g.get(MAIL+48),3)
            self.assertEqual(starts,[READER]*3)
            self.assertEqual(g.reads,['custom'])
            g.u.mem_write(scanning,b'\0')
            g.put(g.peer,PEER)
            g.transition(14)
            g.tick()
            g.transition(15)
            self.assertEqual(g.tick(),4)
            self.assertEqual(starts,[READER]*3)  # final control still connected
            g.event(g.final)
            g.put(g.peer,0)
            self.assertEqual((g.tick(),g.tick()),(4,4))
            self.assertEqual(starts,[READER]*4)
            g.u.mem_write(scanning,b'\0')
            g.transition(1)
            self.assertEqual(g.tick(),4)
            self.assertEqual(starts,[READER]*5)
            self.assertFalse(g.scan_result(0,other=True))
            self.assertTrue(g.scan_result(0))
            g.u.mem_write(scanning,b'\0')
            g.event(g.connect)
            g.put(g.peer,PEER)
            g.transition(1)
            self.assertEqual(g.tick(),4)  # reject the previous link's revision
            g.consume_revision_request()
            g.string(VERSION,'C3410_CSR_GTR_'+REVISION)
            g.event(g.revision)
            self.assertEqual(g.tick(),5)
            self.assertEqual(g.calls,[3,4])

    def test_reconnect_after_failure(self):
        for wide in (False,True):
            g=Game(wide)
            failed=READER+g.addr(0xea,0x92)
            initialized=READER+g.addr(0x114,0xb4)
            init=g.addr(0x16de4ac,0x14c127c)
            starts=[]
            def initialize(cpu,*args):
                starts.append(cpu.reg_read(g.r0))
                cpu.reg_write(g.pc,cpu.reg_read(g.lr))
            g.u.hook_add(UC_HOOK_CODE,initialize,begin=init,end=init)
            self.assertEqual((g.tick(),g.tick(2),g.tick(4)),(0,2,3))
            g.put(g.peer,0)
            g.u.mem_write(failed,b'\1')
            g.transition(9)
            self.assertEqual(g.tick(),3)
            g.transition(15)
            g.event(g.final)
            g.transition(1)
            g.u.mem_write(initialized,b'\1')
            self.assertEqual(g.tick(),4)
            self.assertFalse(starts)
            g.u.mem_write(initialized,b'\0')
            g.put(MAIL,0)
            self.assertEqual(g.tick(),4)
            self.assertFalse(starts)
            g.put(MAIL,1)
            for expected in (1,2,2):
                g.u.mem_write(failed,b'\1')
                self.assertEqual(g.tick(),4)
                self.assertEqual(g.get(MAIL+48),0)  # BLE initialization is not a scan
                self.assertEqual(starts,[READER]*expected)
                self.assertEqual(g.tick(),4)
                self.assertEqual(len(starts),expected)
            g.u.mem_write(failed,b'\0')
            g.string(VERSION,'C3410_CSR_GTR_'+REVISION)
            g.attach()
            self.assertEqual(g.tick(),5)
            self.assertEqual(g.u.mem_read(MAIL+78,4),REVISION.encode())
            self.assertEqual(g.reads,['custom','stock'])

    def test_loader_game_name(self):
        for wide in (False,True):
            g=Game(wide)
            self.assertEqual(g.tick(),0)
            for flags in (0,1,256,257):
                self.assertEqual(g.scan_result(flags), flags!=256)
            self.assertEqual(g.tick(2),2)
            self.assertEqual(g.tick(4),3)
            self.assertFalse(g.scan_result(256))
            g.transition(7)
            g.put(g.peer,0)
            g.transition(9)
            for flags in (256,257):
                self.assertTrue(g.scan_result(flags))
                self.assertFalse(g.scan_result(flags,other=True))
                for signal in (-71,-70,127):
                    self.assertFalse(g.scan_result(flags,signal=signal))
            g.transition(15)
            self.assertTrue(g.scan_result(0))
            self.assertFalse(g.scan_result(0,other=True))

    def test_reopen_reads_board(self):
        for wide in (False, True):
            g=Game(wide)
            self.assertEqual(g.tick(),0)
            for ticket, version in enumerate((REVISION,'PR03'),1):
                g.put(MAIL+120,ticket)
                self.assertEqual(g.tick(),0)
                self.assertEqual(g.get(MAIL+48),2)
                self.assertEqual(g.u.mem_read(MAIL+64,1),b'\0')
                flag=READER+g.addr(0x154,0xe8)
                self.assertEqual(g.u.mem_read(flag,1),b'\1')
                g.consume_revision_request()
                self.assertEqual(g.tick(2),0)
                self.assertEqual(g.u.mem_read(flag,1),b'\0')
                g.string(VERSION,'C3410_CSR_GTR_'+version)
                g.event(g.revision)
                self.assertEqual(g.tick(),0)
                self.assertEqual(g.get(MAIL+48),1)
                self.assertEqual(g.u.mem_read(MAIL+78,4),version.encode())
            self.assertEqual(g.reads,[])

    def test_no_packet_only_checks_revision(self):
        for wide in (False,True):
            for source in (1,2):
                g=Game(wide)
                self.assertEqual(g.tick(),0)
                if source==1:
                    self.assertEqual((g.tick(1),g.tick(3)),(1,2))
                else:
                    self.assertEqual(g.tick(2),2)
                self.assertEqual(g.tick(4),3)
                g.packet(1)
                g.packet(1,True)
                for state in (7,8,9,16,1):
                    self.assertEqual(g.transition(state),state)
                self.assertEqual(g.tick(),4)
                self.assertEqual(g.get(MAIL+124),1)
                self.assertEqual(g.u.mem_read(MAIL+64,1),b'\0')
                g.consume_revision_request()
                self.assertFalse(g.scan_result(1))
                self.assertTrue(g.scan_result(0))
                self.assertEqual(g.transition(10),16) # late loader cannot start any image
                g.transition(1)
                self.assertEqual(g.tick(),4)
                g.event(g.revision)
                self.assertEqual(g.tick(),6)
                self.assertEqual(g.u.mem_read(MAIL+78,4),b'PR03')
                self.assertEqual(g.calls.count(4),1)
                self.assertEqual(g.tick(6),0)
                self.assertEqual(g.transition(10),16)

    def test_no_unattended_stock(self):
        for wide in (False,True):
            g=Game(wide)
            self.assertEqual(g.transition(10),16)
            self.assertEqual(g.transition(14),16)
            self.assertEqual(g.reads,[])
            g.transition(3) # Settings confirms Stock on the current board
            self.assertEqual(g.transition(4),4)
            self.assertEqual(g.transition(10),10)
            g.transition(16)
            g.transition(1)
            self.assertEqual(g.transition(10),16)

    def test_retry_after_application_return(self):
        for wide in (False,True):
            g=Game(wide)
            self.assertEqual((g.tick(),g.tick(2),g.tick(4)),(0,2,3))
            g.transition(14)
            g.packet(20)
            g.transition(16)
            g.transition(1)
            self.assertEqual(g.tick(),4)
            self.assertEqual(g.get(MAIL+124),2)
            g.event(g.revision)
            self.assertEqual(g.tick(),3)
            self.assertEqual(g.get(MAIL+124),3)
            self.assertEqual(g.reads,['custom','custom'])
            self.assertEqual(g.calls,[3,4,3,4]) # already idle when the old display is dismissed
            g.transition(14)
            g.packet(16,True)
            g.transition(16)
            g.transition(1)
            self.assertEqual(g.tick(),4)
            self.assertEqual(g.get(MAIL+124),4)
            self.assertEqual(g.transition(10),16)
            g.transition(1)
            g.event(g.revision)
            self.assertEqual(g.tick(),6)
            self.assertEqual(g.calls.count(4),2)
            self.assertEqual(g.u.mem_read(MAIL+78,4),b'PR03')

    def test_interrupted_loader_ownership(self):
        for wide in (False, True):
            for selected in (1,2):
                g=Game(wide)
                self.assertEqual(g.tick(),0)
                if selected==1:
                    self.assertEqual(g.tick(1),1)
                    self.assertEqual(g.tick(3),2)
                else:
                    self.assertEqual(g.tick(2),2)
                self.assertEqual(g.tick(4),3)
                self.assertEqual(g.transition(7),7)
                self.assertEqual(g.transition(14),14)
                g.packet(20,True) # first write outstanding, zero callbacks
                g.put(g.peer,0)
                for state in (16,1):
                    self.assertEqual(g.transition(state),state)
                self.assertEqual(g.tick(6),4)
                self.assertEqual(g.get(MAIL+124),2)
                g.put(MAIL,0)
                self.assertEqual(g.tick(),4)
                g.put(MAIL,1)
                g.event(g.connect)
                g.put(g.peer,PEER)
                g.string(PEER,'a-different-loader')
                self.assertEqual(g.transition(10),16)
                self.assertEqual(g.tick(),4)
                self.assertEqual(g.get(MAIL+116),1)
                g.string(PEER,'synthetic-board-a')
                g.event(g.connect)
                g.transition(1)
                for state in (10,12,13,14):
                    self.assertEqual(g.transition(state),state)
                    self.assertEqual(g.tick(),3)
                self.assertEqual(g.get(MAIL+116),0)
                self.assertEqual(g.get(MAIL+124),3)
                self.assertEqual(g.reads,['custom' if selected==2 else 'stock'])
                self.assertEqual(g.get(g.addr(0x2d92474,0x2824d18)),selected==2)
                self.assertEqual(g.transition(15),15)
                g.event(g.final)
                g.event(g.connect)
                g.transition(1)
                self.assertEqual(g.tick(),4)
                g.string(VERSION,'C3410_CSR_GTR_'+(REVISION if selected==2 else 'PR03'))
                g.event(g.revision)
                self.assertEqual(g.tick(),5)
                self.assertEqual(g.get(g.addr(0x2d92474,0x2824d18)),0)

    def test_custom_transfer(self):
        # Retain the stock probe's original APK, metadata and profile checks.
        # Run the new TextAsset selection and control callback inside its
        # ARM64 parser, updater, settings merge and loader simulation.
        sys.path.insert(0, str(ROOT / 'firmware/probe'))
        try:
            from test_update_transfer import Transfer, TRANSFER_REFS, METADATA, setup
        finally:
            sys.path.pop(0)
        app, profile, connection = setup(APK, Transfer, TRANSFER_REFS)
        d = connection(False)
        with ZipFile(APK) as base:
            meta = base.read(METADATA)
        code = Game(True)
        self.assertEqual((code.tick(),code.tick(2),code.tick(4)),(0,2,3))
        for address, size in ((0x29e2070, 65536), (0x1a57f10, 4), (0x1a7c2f8, 4),
                              (0x1a76cd0,4), (0x1a7cf8c,4)):
            d.u.mem_write(address, bytes(code.u.mem_read(address, size)))
        mapping = 0x4300000
        d.u.mem_map(mapping, 0xb0000)
        d.u.mem_write(mapping+0x50100, RAW)
        d.put(0x2d92460, mapping)
        d.put(0x2d92470, code.get(0x2d92474) << 32)
        def string_at(address, size, _):
            self.assertEqual((address, size), (mapping+0x50100, len(RAW)))
            return d.string(bytes(d.u.mem_read(address, size)).decode('ascii'))
        d.stub[0xed6760] = string_at
        d.image(app, RAW.decode('ascii'), meta)
        self.assertEqual(d.run(0x1a562c8, d.IMAGE), 1909)
        d.begin(profile[-1])
        code.put(code.peer,0)
        code.transition(d.word(24))
        self.assertEqual(code.tick(),3)
        d.reopened()
        d.complete()
        self.assertEqual(d.get(0x2d92478),0) # application selector and controls
        d.transfer('interrupted')
        self.assertEqual(d.word(0x40),954)
        self.assertEqual(d.get(0x2d92478),20)
        code.put(code.peer,PEER)
        code.transition(14)
        code.put(0x2d92478,20)
        code.put(code.peer,0)
        self.assertEqual(d.requests[-1],16)
        code.transition(16)
        self.assertEqual(code.tick(),4)
        self.assertEqual(code.get(MAIL+124),2)
        d.u.mem_write(d.UPDATER+24,struct.pack('<I',16))
        d.run(d.entry(16,1),d.UPDATER)
        self.assertEqual(d.word(24),1)
        code.transition(1)
        self.assertEqual(code.tick(),4)
        self.assertEqual(code.reads,['custom'])
        self.assertEqual(code.get(0x2d92474),1)
        # Drop only the outstanding request from the disconnected mock link.
        d.io=None
        d.reads.clear()
        self.assertTrue(d.offer('Dropmix OTA'))
        d.dispatch(0)
        d.service(d.loader)
        d.fields=d.expected()
        code.put(code.peer,PEER)
        self.assertEqual(code.transition(10),10)
        self.assertEqual(code.get(0x2d92474),1)
        d.complete()
        received = d.transfer('normal')
        self.assertEqual(d.word(0x40), 1909)
        self.assertEqual(d.get(0x2d92470), (1 << 32) | 1)
        expected=b''.join(struct.pack('<H',int(r.split()[1],16)) for r in RAW.splitlines()[1:])
        self.assertEqual(received,expected)
        self.assertEqual(len(received), 38176)
        d.rediscover(profile)

    def test_reference(self):
        self.assertEqual(sha256(STOCK).hexdigest(),'05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78')
        self.assertEqual(MANIFEST, sha256(RAW).hexdigest() + '  ' + IMAGE)
        self.assertNotEqual(RAW,STOCK)
        with ZipFile(APK) as base:
            parts = sorted((p for p in base.namelist() if 'sharedassets0.assets.split' in p),
                           key=lambda p:int(p.rsplit('split',1)[1]))
            tail = b''
            for p in parts:
                data = tail + base.read(p)
                if STOCK in data: break
                tail = data[-len(STOCK):]
            else: self.fail("compiled PR03 differs from original")

    def test_firmware_families(self):
        # Real generated comparison code, same two IL2CPP arguments as
        # FirmwareImage.IsLatestFirmwareVersionNewer supplies after its checks.
        for wide in (False, True):
            d = Game(wide)
            entry, done = d.addr(0x1a55f64, 0x18dbe24), 0x3120000
            prefix = 'C3410_CSR_GTR_'

            def newer(current, latest):
                for reg, ptr, text in ((1, VERSION, current), (2, START, latest)):
                    if text is not None:
                        d.string(ptr, text)
                    d.u.reg_write(d.r0 + reg, ptr if text is not None else 0)
                d.u.reg_write(d.r0, 0)
                d.u.reg_write(d.sp, 0x3200000)
                d.u.reg_write(d.lr, done)
                d.u.emu_start(entry, done, count=5000)
                self.assertEqual(d.u.reg_read(d.pc), done)
                self.assertEqual(d.u.reg_read(d.sp), 0x3200000)
                return d.u.reg_read(d.r0)

            for old, new, want in (
                ('PR02', 'PR03', 1), ('PR03', 'PR03', 0), ('PR04', 'PR03', 0),
                ('PR9', 'PR10', 1), ('PR03', 'DG01', 1), ('DG01', 'PR03', 0),
                ('DG01', 'DG01', 0), ('DG01', 'DG02', 1), ('DG10', 'DG09', 0),
                ('DG09', 'DG10', 1), ('DG99', 'DG00', 0), ('pr03', 'dg01', 1),
                ('PR2147483647', 'DG01', 1),
            ):
                self.assertEqual(newer(prefix + old, prefix + new), want, (wide, old, new))
            for bad in (None, '', 'DG01', 'C3411_CSR_GTR_DG01',
                        *(prefix + s for s in ('DG', 'DG1', 'DG001', 'DMG01', 'PRG01',
                                               'GD01', 'DG1X', 'DG01 ', 'PR2147483648', 'PR-1'))):
                self.assertEqual(newer(bad, prefix + 'DG99'), 0, (wide, bad))
                self.assertEqual(newer(prefix + 'PR00', bad), 0, (wide, bad))
            d.string(VERSION, prefix + 'DG01')
            d.event(d.revision)
            self.assertEqual(d.tick(), 0)
            self.assertEqual(d.u.mem_read(MAIL + 64, 18), b'C3410_CSR_GTR_DG01')

    def test_status_and_cancel(self):
        for wide in (False,True):
            d=Game(wide)
            self.assertEqual(d.tick(),0)
            self.assertEqual(d.get(MAIL+48),1)
            self.assertEqual(d.u.mem_read(MAIL+64,18),b'C3410_CSR_GTR_PR03')
            self.assertEqual(d.tick(2,0),0)
            self.assertEqual(d.tick(1),1)
            self.assertEqual(d.tick(5),0)
            self.assertEqual(d.calls,[])
            self.assertEqual(d.tick(2),2)  # PR03 -> Custom goes straight to confirmation
            self.assertEqual(d.u.mem_read(d.newer,1),b'\0')
            self.assertEqual(d.tick(5),0)
            self.assertEqual(d.calls,[3,1])
            self.assertEqual(d.reads,[])

    def test_reinstall_and_stale_connection(self):
        for wide in (False,True):
            d=Game(wide)
            d.string(VERSION,'C3410_CSR_GTR_'+REVISION)
            self.assertEqual(d.tick(),0)
            self.assertEqual(d.tick(2),1)
            self.assertEqual(d.tick(3),2)
            d.attach()
            self.assertEqual(d.tick(4),7)
            self.assertEqual(d.calls,[3,1])
            self.assertEqual(d.reads,[])
            self.assertEqual(d.tick(6),0)
            self.assertEqual(d.tick(1),1)
            self.assertEqual(d.tick(3),2)
            d.put(MAIL,0)
            self.assertEqual(d.tick(4),0)
            self.assertEqual(d.reads,[])

    def test_failure_and_different_board(self):
        for wide in (False,True):
            for fail in (True,False):
                d=Game(wide)
                self.assertEqual(d.tick(),0)
                self.assertEqual(d.tick(2),2)
                self.assertEqual(d.tick(4),3)
                if fail:
                    d.put(d.state,16)
                    self.assertEqual(d.tick(),4)
                    d.put(d.state,1)
                    d.event(d.revision)
                    self.assertEqual(d.tick(),6)
                else:
                    d.put(d.state,15)
                    self.assertEqual(d.tick(),4)
                    d.event(d.final)
                    self.assertEqual(d.transition(10),16)
                    d.put(d.state,1)
                    d.string(PEER,'synthetic-board-b')
                    d.attach()
                    self.assertEqual(d.tick(),4)
                    self.assertEqual(d.get(MAIL+116),1)
                    self.assertEqual(d.u.mem_read(MAIL+64,1),b'\0')
                    self.assertEqual(d.reads,['custom'])
                    d.string(PEER,'synthetic-board-a')
                    d.attach()
                    self.assertEqual(d.tick(),5)
                self.assertEqual(d.reads,['custom','stock'])

    def test_both_sources(self):
        for wide in (False,True):
            d=Game(wide)
            for source in (2,1):
                self.assertEqual(d.tick(),0)
                if source==2:
                    self.assertEqual(d.tick(source),2)
                else:
                    self.assertEqual(d.tick(source),1)
                    self.assertEqual(d.tick(3),2)
                self.assertEqual(d.tick(4),3)
                self.assertEqual(d.tick(4),3)
                self.assertEqual(d.reads[-1], 'custom' if source==2 else 'stock')
                d.put(d.state,14)
                d.put(OTA+d.addr(64,40),954)
                self.assertEqual(d.tick(),3)
                self.assertEqual((d.get(MAIL+52),d.get(MAIL+56)),(954,1909))
                d.put(d.state,15)
                d.put(d.canvas,3)
                self.assertEqual(d.tick(),4)
                if source==2: d.event(d.final)
                d.put(d.state,1)
                self.assertEqual(d.tick(),4)
                d.event(d.connect)
                self.assertEqual(d.tick(),4)  # revision from prior link
                d.string(VERSION,'C3410_CSR_GTR_'+(REVISION if source==2 else 'PR03'))
                d.event(d.revision)
                self.assertEqual(d.tick(),5 if source==2 else 6)
                self.assertEqual(d.tick(6),0)
            self.assertEqual(d.reads,['custom','stock','stock'])
            self.assertEqual(d.calls.count(4),2)


if __name__=='__main__':
    unittest.main()
