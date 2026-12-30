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
RAW = (ROOT / "firmware/custom/C3410_CSR_DG01_update.img").read_bytes()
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
        u.mem_write(MAIL+112,b'DG01')
        # ShowUpdatePrompt's IL2CPP metadata is initialized by the game.
        u.mem_write(a(0x2d06ffc,0x190def8+self.get(0x190e134)), b'\1')
        self.string(PEER,'synthetic-board-a')
        self.string(VERSION,'C3410_CSR_GTR_PR03')
        self.reads, self.calls = [], []
        self.stubs = {a(0x1a8029c,0x190ecec):OTA, a(0x1a77a00,0x190469c):1,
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

    def tick(self,action=0,size=len(RAW)):
        if action:
            self.u.mem_write(MAIL+4,struct.pack('<5I',self.get(MAIL+4)+1,action,
                             self.get(MAIL+36),self.get(MAIL+40),size))
        self.event(self.late)
        assert self.get(MAIL+4)==self.get(MAIL+28)
        assert self.get(MAIL+24)%2==0
        return self.get(MAIL+32)


class FirmwareTest(unittest.TestCase):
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
        for address, size in ((0x29e2070, 65536), (0x1a57f10, 4), (0x1a7c2f8, 4)):
            d.u.mem_write(address, bytes(code.u.mem_read(address, size)))
        mapping = 0x4300000
        d.u.mem_map(mapping, 0xb0000)
        d.u.mem_write(mapping+0x50100, RAW)
        d.put(0x2d92460, mapping)
        d.put(0x2d92470, 1 << 32)  # no final reply, loadingCustom set
        def string_at(address, size, _):
            self.assertEqual((address, size), (mapping+0x50100, len(RAW)))
            return d.string(bytes(d.u.mem_read(address, size)).decode('ascii'))
        d.stub[0xed6760] = string_at
        d.image(app, RAW.decode('ascii'), meta)
        d.put(0x2d92470, 0)
        self.assertEqual(d.run(0x1a562c8, d.IMAGE), 1909)
        d.begin(profile[-1])
        d.reopened()
        d.complete()
        received = d.transfer('normal')
        self.assertEqual(d.word(0x40), 1909)
        self.assertEqual(d.get(0x2d92470), 1)
        self.assertEqual(len(received), 38176)
        d.rediscover(profile)

    def test_reference(self):
        self.assertEqual(sha256(STOCK).hexdigest(),'05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78')
        self.assertEqual(sha256(RAW).hexdigest(),'419b387083ad15617368c2b9b1f3c8408b3fd9416af73d8cbb78b7567f897c06')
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
            self.assertEqual(d.tick(2),2)  # PR03 -> DG01 goes straight to confirmation
            self.assertEqual(d.u.mem_read(d.newer,1),b'\0')
            self.assertEqual(d.tick(5),0)
            self.assertEqual(d.calls,[3,1])
            self.assertEqual(d.reads,[])

    def test_reinstall_and_stale_connection(self):
        for wide in (False,True):
            d=Game(wide)
            d.string(VERSION,'C3410_CSR_GTR_DG01')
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
                    self.assertEqual(d.tick(),7)
                else:
                    d.put(d.state,15)
                    self.assertEqual(d.tick(),4)
                    d.event(d.final)
                    d.put(d.state,10)
                    self.assertEqual(d.tick(),3)
                    self.assertEqual(d.get(MAIL+60),0)
                    d.put(d.state,15)
                    self.assertEqual(d.tick(),4)
                    d.event(d.final)
                    d.put(d.state,1)
                    d.string(PEER,'synthetic-board-b')
                    d.attach()
                    self.assertEqual(d.tick(),6)
                    self.assertEqual(d.u.mem_read(MAIL+64,1),b'\0')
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
                d.string(VERSION,'C3410_CSR_GTR_'+('DG01' if source==2 else 'PR03'))
                d.event(d.revision)
                self.assertEqual(d.tick(),5 if source==2 else 6)
                self.assertEqual(d.tick(6),0)
            self.assertEqual(d.reads,['custom','stock','stock'])
            self.assertEqual(d.calls.count(4),2)


if __name__=='__main__':
    unittest.main()
