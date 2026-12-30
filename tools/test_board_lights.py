"""Check the PR03 writer's indicator mapping against the two local ARM64 apps.

No Bluetooth API is invoked. Execute the app's SetLightColor, slot remap and
packet assembly. Supply test objects and array allocation. Stop before the
transport. Keep the per-output flag separate from the twelve color bits.
"""
from hashlib import sha256
from pathlib import Path
from struct import iter_unpack, pack, unpack, unpack_from
import sys
from zipfile import ZipFile

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
    UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X3,
    UC_ARM64_REG_S0, UC_ARM64_REG_S1, UC_ARM64_REG_S2, UC_ARM64_REG_S3)

from pr03_lights import paired
from pr03_play import require
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"firmware"/"probe"))
from test_versions import KNOWN, METADATA


class AppLights:
    SET, BUILD, SEND = 0x143eddc,0x143f180,0x16e0634
    CTRL, COLORS, OUTPUT, PEER = 0x3000000,0x3001000,0x3002000,0x3003000
    STOP, STACK = 0x3004000,0x3020000

    def __init__(self,path):
        with ZipFile(path) as z:
            code = z.read("lib/arm64-v8a/libil2cpp.so")
            meta = z.read(METADATA)
        require(KNOWN.get(sha256(code).hexdigest())==sha256(meta).hexdigest(),
                "unexpected app program or metadata")
        rel = {p:v for p,k,v in iter_unpack("<QQQ",code[0x9ad8:0x73a4b8]) if k==0x403}

        def name(offset):
            first = 828756+unpack_from("<I",meta,offset)[0]
            return meta[first:meta.index(b"\0",first)].decode("ascii")

        for idx,owner,method,entry in ((36982,"BoardLightController","SetLightColor",self.SET),
                (35070,"BluetoothBoardReader","RemapSlotForLights",0x16e198c),
                (35267,"BluetoothBoardReader","SendBytes",self.SEND)):
            row = 1963264+56*idx
            owner_id = unpack_from("<I",meta,row+4)[0]
            index = unpack_from("<i",meta,row+24)[0]
            require(name(8398260+104*owner_id)==owner and name(row)==method and
                    rel[rel[0x2b8df18]+8*index]==entry,"unexpected app entry point")
        color = 8398260+104*1526
        start = unpack_from("<i",meta,color+48)[0]
        require(name(color)=="Color" and [name(7758908+16*(start+i)) for i in range(4)]
                ==list("rgba"),"unexpected color field order")
        u = self.u = Uc(UC_ARCH_ARM64,UC_MODE_ARM)
        u.mem_map(0,0x3030000)
        for a,b in ((0x143e250,0x143e2f8),(self.SET,0x143ef1c),(self.BUILD,0x143f3f8),
                    (0x1664e08,0x1664eb0),(0x16654ec,0x1665618),(0x16e198c,0x16e1994),
                    (0xba86d4,0xba86dc),(0x2414494,0x24144d0)):
            u.mem_write(a,code[a:b])
        def put(p,value):
            u.mem_write(p,pack("<Q",value))

        # The class slots and serialized singletons are external inputs.
        for i,p in enumerate((0x2c10df8,0x2c07d20,0x2b979d0,0x2baf9c0,0x2beaec8)):
            obj = 0x3010000+0x400*i
            put(p,rel[p])
            put(rel[p],obj)
            put(obj+0xa0,obj+0x200)
            put(obj+0x200,self.PEER)
        put(self.CTRL+0x20,self.COLORS)
        put(self.COLORS+0x18,10)
        for p in (0x2d03550,0x2d03571,0x2d048a3):
            u.mem_write(p,b"\1")  # metadata initialized
        for pc in (0xea8ddc,0xef0d40):
            u.hook_add(UC_HOOK_CODE,self.alloc,begin=pc,end=pc)
        u.reg_write(UC_ARM64_REG_SP,self.STACK)

    def alloc(self,u,pc,size,data):
        if pc==0xef0d40:
            n = u.reg_read(UC_ARM64_REG_X1)
            require(n in (20,22),"unexpected light packet size")
            u.mem_write(self.OUTPUT+0x18,pack("<Q",n)+b"\xaa"*24)
            u.reg_write(UC_ARM64_REG_X0,self.OUTPUT)
        u.reg_write(UC_ARM64_REG_PC,u.reg_read(UC_ARM64_REG_LR))

    def packet(self,slot,rgb,prefix):
        u = self.u
        u.mem_write(self.PEER+0x1e5,bytes([prefix]))
        u.mem_write(self.COLORS+0x20,bytes(200))
        expected = bytearray(200)
        for side in (1,0):
            for reg,value in zip((UC_ARM64_REG_S0,UC_ARM64_REG_S1,UC_ARM64_REG_S2,
                                  UC_ARM64_REG_S3),(*rgb,15)):
                u.reg_write(reg,unpack("<I",pack("<f",value/15))[0])
            for reg,value in zip((UC_ARM64_REG_X0,UC_ARM64_REG_X1,UC_ARM64_REG_X2,
                                  UC_ARM64_REG_X3),(self.CTRL,slot,side,0)):
                u.reg_write(reg,value)
            u.reg_write(UC_ARM64_REG_LR,self.STOP)
            u.emu_start(self.SET,self.STOP,count=250)
            require(u.reg_read(UC_ARM64_REG_PC)==self.STOP and
                    u.reg_read(UC_ARM64_REG_SP)==self.STACK,"setter did not return")
            start = 20*(slot+5*(1-side))
            expected[start:start+20] = pack("<4fI",*(value/15 for value in rgb),1,1)
            require(u.mem_read(self.COLORS+0x20,200)==expected,
                    f"setter changed the wrong side for slot {slot} side {side}")
        u.reg_write(UC_ARM64_REG_X0,self.CTRL)
        u.emu_start(self.BUILD,self.SEND,count=4000)
        require(u.reg_read(UC_ARM64_REG_PC)==self.SEND and
                u.reg_read(UC_ARM64_REG_X0)==self.PEER and
                u.reg_read(UC_ARM64_REG_X2)==self.OUTPUT,"unexpected light transport")
        u.reg_write(UC_ARM64_REG_SP,self.STACK)
        return bytes(u.mem_read(self.OUTPUT+0x20,20+prefix*2))


def check(path):
    app = AppLights(path)
    for prefix in (0,1):
        for slot in range(5):
            for v in range(16):
                for rgb in ((0,0,0),(0,0,v),(v,v//2,0),(v,0,v),(0,v,0),(v,0,0)):
                    raw = app.packet(slot,rgb,prefix)
                    r,g,b = rgb
                    expected = paired(1<<slot,0x10|r|(g<<12)|(b<<8))
                    actual = unpack("<11H",raw if prefix else b"\x80\x14"+raw)
                    require(actual==expected,f"unexpected channel order {slot} {rgb}")
    print(path.name,"960 ARM64 light packets matched both paired positions, RGB and flag.")


if __name__=="__main__":
    if len(sys.argv)<2:
        raise SystemExit("Supply a local original or Golden APK.")
    for arg in sys.argv[1:]:
        check(Path(arg))
