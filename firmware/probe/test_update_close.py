"""Offline Android game disconnect after a simulated application choice.

No selection write, loader entry, Java, radio, storage or firmware transport.
The helper's completion and the connection close event are supplied separately.
"""
from pathlib import Path
from struct import iter_unpack, pack, unpack_from
import sys
from zipfile import ZipFile

from unicorn.arm64_const import UC_ARM64_REG_X0
from test_preflight import METADATA, Preflight, check, setup


CLOSE_REFS = (0x2bb5788,0x2b9e708,0x2c32320,0x2c0c040,0x2c0d020)


class Close(Preflight):
    AWAKE_END, REGISTERED = 0x1a792cc, set(range(1,9))
    DISCONNECT, CLOSED = 0x1ca08f8, 0x1a80130

    def lost_during_preflight(self,ota):
        # Losing the game connection while checking the current application
        # must not be mistaken for a successful selection.
        check(self.read_check(ota,5,ota.fields[-1],6,0x1a7800c,6),"version read failed")
        check(self.requests[-1]==6 and self.get(self.UPDATER+0x48)==self.PEER,
              "missing current application state")
        self.run(self.CLOSED,self.UPDATER)
        check(not self.get(self.UPDATER+0x48) and self.requests[-2:]==[6,16],
              "lost connection during preflight was accepted")

    def observed_close(self):
        self.run(self.CLOSED,self.UPDATER)

    def selection_callback(self):
        # The close test stops at the helper. The stock transfer test also
        # checks which callback reaches the managed Android write boundary.
        return self.bindings[self.u.reg_read(UC_ARM64_REG_X0+4)]

    def finish(self,order):
        owner,completion = self.selection_callback()
        check(self.requests[-1]==7 and owner==self.UPDATER and
              self.get(owner+0x48)==self.PEER,"not at application selection")
        first = len(self.requests)
        closes = []

        def request(_,peer,callback):
            check(self.bindings[callback]==(0,0x1a78554),"unexpected close callback")
            closes.append(peer)

        self.stub[self.DISCONNECT] = request
        if order=="early":
            self.observed_close()
            check(not self.get(owner+0x48) and len(self.requests)==first,
                  "close while waiting for completion was rejected")
        self.run(completion,owner)
        check(self.requests[first:]==[8],"completion did not request wait state")
        self.u.mem_write(owner+24,pack("<I",8))
        self.run(self.entry(8),owner)
        tick = self.entry(8,1)
        if order!="early":
            for elapsed in (0.0,1.99,2.0):
                self.u.mem_write(owner+32,pack("<f",elapsed))
                self.run(tick,owner)
                check(not closes and self.requests[first:]==[8],"premature close")
        if order=="prompt":
            self.observed_close()
            check(not self.get(owner+0x48) and self.requests[first:]==[8],
                  "close during wait was rejected")
        self.u.mem_write(owner+32,pack("<f",2.01 if order=="late" else 0.0))
        self.run(tick,owner)
        check(self.requests[first:]==[8,9] and closes==([self.PEER] if order=="late" else []),
              "unexpected close target or state transition")
        # This test ends here. The reconnect test also runs the next state.


def run(path):
    app,profile,connection = setup(path,Close,CLOSE_REFS)
    code,rel = app[:2]
    with ZipFile(path) as apk:
        meta = apk.read(METADATA)
    usage = {rel[0x29f5628+8*i]:v for i,v in iter_unpack("<II",meta[9372020:11099012])
             if v>>29==5}
    name = usage[rel[0x2bfc7e8]]
    size,offset = unpack_from("<II",meta,272+8*(name&0x1fffffff))
    check(meta[140648+offset:140648+offset+size]==b"androidBluetoothDisconnectPeripheral"
          and unpack_from("<II",code,0x1ca0a94)==(0x90007ae8,0xf943f508),
          "unexpected platform operation")
    for extended in (False,True):
        control = connection(extended)
        control.confirm(delay=False)
        control.lost_during_preflight(profile[-1])
        for order in ("early","prompt","late"):
            test = connection(extended)
            test.confirm(delay=False)
            check(test.check_selection(profile[-1],6,1),"did not reach helper")
            test.finish(order)
    print(Path(path).name,"passed early, prompt and delayed close with simulated completion.")
    print("Six state 9 requests, two state 16 controls. No selection writes or Java calls.")


if __name__=="__main__":
    if len(sys.argv)<2:
        sys.exit("Supply an original or Golden APK.")
    for path in sys.argv[1:]:
        run(path)
