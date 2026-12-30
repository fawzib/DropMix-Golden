"""Offline Android Settings preflight. Stop before preparing the application selection.

Supply a confirmed update request and managed objects. Test service discovery,
registration, scheduling boundaries and radio request arguments only. No Java
or Bluetooth calls, loader, firmware transmission or device access.
"""
from pathlib import Path
from struct import iter_unpack, pack, unpack_from
import re
import sys
from uuid import UUID
from zipfile import ZipFile

from unicorn.arm64_const import UC_ARM64_REG_X0, UC_ARM64_REG_PC
from test_discovery import Discovery, check, load, METADATA


class Preflight(Discovery):
    AWAKE_END, REGISTERED = 0x1a79244, {1,2,3,4,5,6,7}
    READ = 0x1ca1020

    def prepare(self,app):
        rel = app[1]
        self.steps = []
        display = 0x3078000
        self.put(rel[0x2c15260],display)
        self.put(display+0xa0,display+0x300)
        self.put(display+0x300,display+0x400)
        self.stub.update({
            0xc36dd8:lambda _,a,b:a==b,
            0x11a2da8:lambda *_:self.steps.append("display"),
            0x16ec5c4:lambda reader,slot,flag:self.steps.append((reader,slot,flag)),
            0x1c9d4a8:lambda _,peer,priority:self.steps.append(("priority",peer,priority)),
            0x2070ed4:lambda *_:0,
            0x205deb0:lambda *_:0,
        })

    def entry(self,state,index=0):
        obj,entry = self.bindings[self.pairs[self.states[state]][index]]
        check(obj==self.UPDATER,"foreign state delegate")
        return entry

    def confirm(self,delay):
        # test_versions exercises the serialized UI and ends at this request.
        self.u.mem_write(self.UPDATER+24,pack("<I",3))
        self.run(0x1a79df0,self.UPDATER)
        check(self.requests[-1:]==[4],"confirmation failed")
        self.u.mem_write(self.UPDATER+24,pack("<I",4))
        self.run(self.entry(4),self.UPDATER)
        check(self.steps==["display"]+[(self.READER,i,1) for i in range(5)]+
              [("priority",self.PEER,1)],"unexpected preflight sequence")
        # Use a fresh scheduler for each path. A delay ends this case.
        items = 0x3078800
        self.put(self.UPDATER+0x68,items)
        self.lists[items] = [self.PEER] if delay else []
        if delay:
            self.run(self.entry(4,1),self.UPDATER,stop=0x1a75de8)
            check(self.u.reg_read(UC_ARM64_REG_PC)==0x1a75de8 and self.requests[-1]==4,
                  "advanced with a nonempty list")
            return
        self.run(self.entry(4,1),self.UPDATER)
        check(self.requests[-2:]==[4,5],"failed to request preflight state")
        self.u.mem_write(self.UPDATER+24,pack("<I",5))

    def read_check(self,ota,state,target,expected,entry,value):
        self.run(self.entry(state),self.UPDATER,stop=self.READ)
        check(self.u.reg_read(UC_ARM64_REG_PC)==self.READ,"no initial read")
        peer,service,field,callback = [self.u.reg_read(UC_ARM64_REG_X0+i) for i in range(1,5)]
        check(peer==self.PEER and self.text[service]==ota.uuid and
              self.text[field]==target.uuid and target in ota.fields and
              target.properties&2 and callback in self.bindings,
              "unexpected preflight read target")
        wrapper,dispatch = self.bindings[callback]
        check(dispatch==0x2071ab4,"unexpected read callback")
        self.stub[0x20497f0] = lambda *_:0
        array = 0x3079000
        self.u.mem_write(array+0x18,pack("<QB",1,value))
        self.run(dispatch,wrapper,self.PEER,array,stop=0x1fdc778)
        obj,reply = self.bindings[self.u.reg_read(UC_ARM64_REG_X0)]
        check((obj,reply)==(self.UPDATER,entry) and
              self.u.reg_read(UC_ARM64_REG_X0+1)==array,"unexpected read completion")
        before = len(self.requests)
        self.run(reply,obj,array)
        check(self.requests[before:]==[state+1 if value==expected else 16],"read gate changed")
        if value!=expected:
            return False
        self.u.mem_write(self.UPDATER+24,pack("<I",state+1))
        return True

    def check_selection(self,ota,service_version,application):
        current,version = ota.fields[0],ota.fields[-1]
        check((current.value,current.properties,version.value,version.properties)==(49,10,56,2),
              "unexpected stock declarations")
        if not self.read_check(ota,5,version,6,0x1a7800c,service_version):
            return False
        if not self.read_check(ota,6,current,1,0x1a7ea94,application):
            return False
        # Stop at the helper's entry. Do not construct or submit a write.
        stop = 0x1a7702c
        self.run(self.entry(7),self.UPDATER,stop=stop)
        owner,service,field = [self.u.reg_read(UC_ARM64_REG_X0+i) for i in range(3)]
        check(self.u.reg_read(UC_ARM64_REG_PC)==stop and owner==self.UPDATER and
              self.text[service].lower()==ota.uuid and self.text[field].lower()==current.uuid,
              "application selection targeted a different field")
        # Stop here. Check the explicit ARM64 zero argument and the
        # helper's use of it without executing the helper or allocator.
        # CSR v6 csr_application_id assigns zero to the updater.
        choice,completion = [self.u.reg_read(UC_ARM64_REG_X0+i) for i in (3,4)]
        check(self.entry(7)==0x1a7dff8 and choice==0 and
              self.bindings.get(completion)==(self.UPDATER,0x1a7db70),
              "unexpected v6 application choice or completion target")
        for address,word in ((0x1a7e0ec,0x2a1f03e3),  # mov w3,wzr
                             (0x1a7704c,0x2a0303f4),  # mov w20,w3
                             (0x1a7708c,0x320003e1),  # mov w1,#1
                             (0x1a770b8,0x39008314)): # strb w20,[x24,#32]
            check(self.u.mem_read(address,4)==pack("<I",word),
                  "changed application choice handling")
        return True


def setup(path,controller=Preflight,extra_refs=(),*,stock_text=None):
    profile = []
    app = load(path,profile,stock_text=stock_text)
    _,rel,actions,_,_ = app
    with ZipFile(path) as apk:
        meta = apk.read(METADATA)
    usage = {rel[0x29f5628+8*i]:v for i,v in iter_unpack("<II",meta[9372020:11099012])
             if v>>29 in (3,5)}
    for ref in (0x2bde590,0x2c33148,0x2be7780,0x2be3140,0x2bbb768,0x2c0af20,
                0x2c12648,0x2bff738,0x2c3ed70,0x2bd8820,0x2c19880,
                0x2bc1850,0x2be14b0,0x2c36190,*extra_refs):
        key = rel[ref]
        check(usage[key]>>29==3,"unknown state or callback")
        index, = unpack_from("<i",meta,1963264+56*(usage[key]&0x1fffffff)+24)
        actions[key] = rel[rel[0x2b8df18]+8*index]
    for ref,label in ((0x2c1ff00,b"androidRequestConnectionPriority"),
                      (0x2bb3128,b"androidReadCharacteristic"),
                      (0x2bf1d70,b"androidWriteCharacteristic")):
        key = usage[rel[ref]]
        check(key>>29==5,"missing Android boundary name")
        n,pos = unpack_from("<II",meta,272+8*(key&0x1fffffff))
        check(meta[140648+pos:140648+pos+n]==label,"unexpected Android request")
    def connection(extended):
        test = controller(app,name="DropMix")
        for service in profile:
            test.service(service.uuid)
            for field in service.fields:
                test.characteristic(service.uuid,field.uuid)
        if extended:
            db = Path(__file__).resolve().parents[1]/"golden_service.db"
            extra = [str(UUID(v)) for v in re.findall(r"uuid\s*:\s*0x([0-9A-Fa-f]+)",db.read_text(encoding="ascii"))]
            test.service(extra[0])
            for value in extra[1:]:
                test.characteristic(extra[0],value)
        check(test.ready()==(1,0) and not test.lists[test.GAME_LIST],"unexpected discovery")
        test.prepare(app)
        return test
    return app,profile,connection


def run(path):
    _,profile,connection = setup(path)
    for extended in (False,True):
        trials = [(6,1)]+[(v,1) for v in (0,5,7,255)]+[(6,a) for a in (0,2,6,255)]
        for version,application in trials:
            test = connection(extended)
            first = len(test.requests)
            test.confirm(delay=False)
            reached = test.check_selection(profile[-1],version,application)
            expected = [4,5,16] if version!=6 else [4,5,6,16] if application!=1 else [4,5,6,7]
            check(test.requests[first:]==expected and reached==((version,application)==(6,1)),
                  "unexpected preflight history")
        delayed = connection(extended)
        delayed.confirm(delay=True)
    print(Path(path).name,"checked version and current application on stock and extended profiles.")
    print("20 independent connections. Only version 6 and application 1 reached selection. No writes.")


if __name__=="__main__":
    if len(sys.argv)<2:
        sys.exit("Supply the path of an existing original or Golden APK.")
    for path in sys.argv[1:]:
        run(path)
