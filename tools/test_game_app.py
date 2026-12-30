"""Feed C game reports into local ARM64 app code. Offline only, no device or file changes.
The managed object model, previous slot state and Bluetooth transport are test fixtures.
"""
import csv
from hashlib import sha256
from io import StringIO
from pathlib import Path
import struct
import sys
from zipfile import ZipFile

import UnityPy
from unicorn import UC_HOOK_CODE
from unicorn.arm64_const import (UC_ARM64_REG_PC, UC_ARM64_REG_SP,
    UC_ARM64_REG_X2, UC_ARM64_REG_X3, UC_ARM64_REG_X8, UC_ARM64_REG_X19,
    UC_ARM64_REG_X20, UC_ARM64_REG_X21, UC_ARM64_REG_X22, UC_ARM64_REG_X23, UC_ARM64_REG_X26)
from test_cards import LIB, SHARED, RETURN, runtime


def load_app(path):
    with ZipFile(path) as apk:
        code = apk.read(LIB)
        # Only the original and the release whose dispatch addresses were inspected.
        digest = sha256(code).hexdigest()
        versions = {"3fe353cae0b87fa76e640cac8bdc261951b630e5375a544f47fffb951120bc99": 197,
                    "6771256e1414cc2eb94ca664abeb8055b9c51b777c4104c504a40a96f8de09bc": 246}
        count = versions[digest]
        game = runtime(apk)
        prefix = "assets/bin/Data/sharedassets0.assets.split"
        assets = UnityPy.load(b"".join(apk.read(prefix+str(i)) for i in range(count)))
        cards = {}
        for obj in assets.objects:
            if obj.type.name != "TextAsset":
                continue
            asset = obj.read()
            if asset.m_Name in ("cards", "cards_s02", "cards_p01"):
                game.load(asset.m_Script)
                for row in csv.DictReader(StringIO(asset.m_Script)):
                    cards[int(row["CTI"])] = row
        assert len(cards) == 440
        # CardRuntime loads text. This switch table lives in read-only data.
        game.u.mem_write(0x2415abc, code[0x2415abc:0x2415acc])
        return game, cards, count == 246


class Reader:
    def __init__(self, app, cards, golden):
        self.g, self.cards, self.golden = app, cards, golden
        self.reader = app.alloc(0x300)
        self.counts = app.array([0]*5)
        self.bytes = app.alloc()
        app.put(self.reader+0x38, self.counts)
        self.identities = {app.alloc():set() for _ in range(5)}
        app.put(self.reader+0x48, app.array(list(self.identities)))
        app.put(self.reader+0x90, self.bytes)
        self.last = [0]*5
        self.totals = [0]*5
        self.seen = {}
        self.received = {}
        self.requests = {}
        app.put(self.reader+0x28, app.alloc())  # queued reader events
        # Menu/connection fixture for ShouldIgnoreBoard.
        klass, statics, current = app.alloc(), app.alloc(), app.alloc()
        app.put(app.word(0x2bcc358), klass)
        app.put(klass+0xa0, statics)
        app.put(statics, current)
        app.put(current+0x18, 1)
        # No pending removals or menu error display in the host fixture.
        app.put(self.reader+0x170, app.array([app.alloc() for _ in range(5)]))
        app.put(app.word(0x2bceab8), app.alloc())
        for ptr, value in ((0x2bcce98,0),(0x2b9f630,app.slots)):
            k, s = app.alloc(), app.alloc()
            app.put(app.word(ptr),k)
            app.put(k+0xa0,s)
            app.put(s,value)

        def stub(address, function):
            assert address not in app.services
            app.services[address] = function
            app.u.hook_add(UC_HOOK_CODE, app.service, begin=address, end=address)
        # Managed event queue, debug text and external state.
        for pc in (0x16ec5c4, 0x2186324, 0xe35868, 0x16dce74, 0xbb1f5c, 0xbe315c,
                   0xabc3bc, 0xbe39bc, 0xbe39a4, 0xec7e24):
            stub(pc, lambda a,b,c: 0)
        stub(0xc38530, lambda a,b,c: int(a!=b))
        stub(0x16e924c, lambda a,b,c: self.size(self.last[b]))
        stub(0x16edfe4, lambda a,b,c: self.totals[b])
        stub(0x16eca70, lambda a,b,c: self.last[b])
        stub(0x16e1484, self.deliver)
        stub(0x16e1818, self.observe)
        stub(0x16e0080, self.request)
        stub(0xe202d0, lambda a,b,c: len(self.payload))
        stub(0xe202d8, self.payload_byte)
        stub(0xe446ac, lambda a,b,c: self.identities[a].clear() or 0)
        stub(0xe446f8, lambda a,b,c: int(b in self.identities[a]))
        stub(0xe43efc, lambda a,b,c: self.identities[a].add(b) or 0)
        stub(0xab33cc, lambda a,b,c: self.make_list(a,0))
        stub(0xab347c, lambda a,b,c: self.make_list(a,b))
        stub(0xab44c8, self.append)
        stub(0xab6790, lambda a,b,c: self.size(a))
        stub(0xab596c, self.iterator)
        stub(0xbe3174, self.advance)
        stub(0xbe324c, self.current)
        if golden:
            assert bytes(app.u.mem_read(SHARED,2)) == b"G\x00"

    def size(self, stack):
        return self.g.word(stack+0x18) if stack else 0

    def make_list(self, stack, source):
        n = self.size(source)
        items = self.g.alloc(0x20 + 24*(n+2))
        self.g.put(stack+0x10, items)
        self.g.put(stack+0x18, n)
        self.g.put(items+0x18, n+2)
        if n:
            self.g.u.mem_write(items+0x20, bytes(self.g.u.mem_read(self.g.word(source+0x10)+0x20, n*24)))
        return 0

    def append(self, stack, item, _):
        n = self.size(stack)
        items = self.g.word(stack+0x10)
        assert n < self.g.word(items+0x18)
        self.g.u.mem_write(items+0x20+n*24, bytes(self.g.u.mem_read(item,24)))
        self.g.put(stack+0x18, n+1)
        return 0

    def iterator(self, stack, _b, _c):
        dest = self.g.u.reg_read(UC_ARM64_REG_X8)
        self.g.u.mem_write(dest,bytes(40))
        self.g.put(dest,stack)
        return 0

    def advance(self, it, _b, _c):
        stack = self.g.word(it)
        i = self.g.word(it+8)
        self.g.put(it+8, i+1)
        return int(i < self.size(stack))

    def current(self, it, _b, _c):
        stack = self.g.word(it)
        i = self.g.word(it+8)-1
        dest = self.g.u.reg_read(UC_ARM64_REG_X8)
        self.g.u.mem_write(dest, bytes(self.g.u.mem_read(self.g.word(stack+0x10)+0x20+i*24,24)))
        return 0

    def observe(self, reader, slot, count):
        assert reader == self.reader
        self.seen[slot] = (count,self.g.u.reg_read(UC_ARM64_REG_X3))
        return 0

    def deliver(self, reader, slot, stack):
        assert reader == self.reader and slot not in self.received
        self.received[slot] = (stack,self.g.u.reg_read(UC_ARM64_REG_X3))
        return 0

    def request(self, reader, slot, option):
        assert reader == self.reader and slot not in self.requests
        self.requests[slot] = option
        return 0

    def scan_requests(self):
        """Run the original A3 packet builder after mode selection and allocation."""
        g,u=self.g,self.g.u
        packet=g.alloc()
        g.put(packet+0x18,8)
        for mode in range(4):
            u.mem_write(packet+0x20,bytes(8))
            u.reg_write(UC_ARM64_REG_X20,packet)
            u.reg_write(UC_ARM64_REG_X21,mode)
            u.emu_start(0x16e05b8,0x16e060c,count=32)
            assert u.reg_read(UC_ARM64_REG_PC)==0x16e060c
            yield bytes(u.mem_read(packet+0x20,8))

    def summary(self, body):
        # Transport supplies the frame header and dispatch context.
        g, u = self.g, self.g.u
        packet = g.alloc()
        g.put(packet+0x18,18)
        u.mem_write(packet+0x20, bytes([0,16,0xa3])+body)
        handle = g.alloc()
        g.put(handle,packet)
        self.requests.clear()
        self.received.clear()
        self.seen.clear()
        for reg,value in [(UC_ARM64_REG_X19,self.reader),(UC_ARM64_REG_X20,handle),
                          (UC_ARM64_REG_X22,packet),(UC_ARM64_REG_X23,g.alloc()),
                          (UC_ARM64_REG_X26,handle),(UC_ARM64_REG_SP,RETURN-0x800)]:
            u.reg_write(reg,value)
        u.emu_start(0x16e6ba4,0x16e7718,count=30000)
        assert u.reg_read(UC_ARM64_REG_PC) == 0x16e7718
        assert set(self.seen).isdisjoint(self.requests)
        assert set(self.seen) | set(self.requests) == set(range(5))

    def payload_byte(self, _list, index, _method):
        self.read_indices.add(index)
        return self.payload[index]

    def detail(self, slot, data, with_identity=False):
        self.payload = data
        self.read_indices = set()
        self.received.clear()
        self.seen.clear()
        self.g.put(self.reader+0x84, slot)
        self.g.call(0x16e2040,self.reader,int(with_identity))
        if with_identity:
            # Each 10-byte entry contributes exactly bytes 2..9. Require
            # this of both native and Golden reports, including stacks.
            assert len(data)%10==0
            assert self.read_indices=={i for i in range(len(data)) if i%10>=2}
            items = self.g.word(self.received[slot][0]+0x10)+0x20
            for i in range(len(data)//10):
                expected = int.from_bytes(data[10*i+2:10*i+10],"big")
                assert self.g.word(items+24*i+8)==expected

    def check(self, slot, ids, *, play=False):
        g = self.g
        assert set(self.received)=={slot}, self.received
        stack, combined = self.received[slot]
        expected_xor = 0
        for card in ids:
            expected_xor ^= card
        assert combined == expected_xor, (combined,expected_xor)
        assert self.size(stack)==len(ids)
        items = g.word(stack+0x10)+0x20
        assert [g.word(items+i*24) for i in range(len(ids))]==ids
        assert self.seen[slot]==(len(ids),combined), self.seen
        if play:
            row = self.cards[ids[-1]]
            expected = row["CID"],g.audio[row["Source CID"]],int(row["Power"])
            assert g.play_stack(stack)==expected
        return stack, combined

    def scan_collection(self, stack):
        # Use the exact Golden Bluetooth call into SetSlotStack, stopping
        # at the receiving method after the collection handler returns.
        u = self.g.u
        u.reg_write(UC_ARM64_REG_X2,stack)
        u.reg_write(UC_ARM64_REG_SP,RETURN)
        u.emu_start(0x16e17bc,0x1d0b058,count=500)
        assert u.reg_read(UC_ARM64_REG_PC)==0x1d0b058

    def collect(self, stack, printed, swapped):
        u = self.g.u
        owned = SHARED+0x40008
        for key in (printed,swapped):
            u.mem_write(owned+key,bytes([1]))
        for dirty in (1,0):
            u.mem_write(SHARED+0x40005,bytes([0]))
            self.scan_collection(stack)
            assert u.mem_read(owned+printed,1)[0]==2
            assert u.mem_read(owned+swapped,1)[0]==1
            assert u.mem_read(SHARED+0x40005,1)[0]==dirty


def survey_reports(path, reports):
    """Use actual A3, A4 and A5 bodies from independent post-write PR03 scans."""
    if not __debug__:
        raise RuntimeError("Playback checks require Python assertions")
    g,cards,golden=load_app(path)
    r=Reader(g,cards,golden)
    g.u.mem_map(0x6030000,0x8000000)
    assert list(r.scan_requests())==[bytes([0xa3,mask])+bytes(6) for mask in (0x9f,0xbf,0xdf,0xff)]
    assert [(slot,card) for slot,card,*_ in reports]==[
        (slot,card) for card in (22,189,210) for slot in range(5)]
    for slot,card,summary,details,prints in reports:
        assert 0<=slot<5 and len(summary)==15 and len(details)==10 and len(prints)==2
        assert card in cards and details[:2]==bytes(2)
        assert summary[:5]==bytes(pos==4-slot for pos in range(5))
        # A new physical placement, with no previous cards at this position.
        r.last[slot]=r.totals[slot]=0
        r.summary(summary)
        r.check(slot,[card],play=True)
        assert not r.requests
        r.detail(slot,prints)
        r.check(slot,[card],play=True)
        # Request the full identity as the collection screen does.
        g.u.mem_write(r.reader+0x54,struct.pack("<I",16))
        r.summary(summary)
        assert r.requests=={slot:1} and not r.received
        r.detail(slot,details,True)
        stack,_=r.check(slot,[card],play=True)
        if golden:
            r.collect(stack,card,189 if card==210 else 210)
        g.u.mem_write(r.reader+0x54,bytes(4))
    print(path.name,"ARM64 received 22, 189 and 210 in all five slots through PR03 summary, print and detail handlers.",
          "Golden printed collection passed." if golden else "Original application.",flush=True)


def run(path, records):
    g, cards, golden = load_app(path)
    r = Reader(g,cards,golden)
    # The host allocator deliberately never frees a managed list.
    g.u.mem_map(0x6030000,0x8000000)
    tested = set()
    for pos in range(0,len(records),782):
        card = int.from_bytes(records[pos:pos+2],"big")
        assert card in cards and card not in tested
        tested.add(card)
        base = 45134 if card==21211 else 21211
        for slot in range(5):
            start = pos+2+slot*156
            single,mixed,reverse,original = (records[i:i+39] for i in range(start,start+156,39))
            assert mixed[:15]==reverse[:15]  # Summary cannot encode order.
            r.last[slot] = r.totals[slot] = 0
            r.summary(single[:15])
            solo,_ = r.check(slot,[card],play=True)
            if golden:
                for a,b in ((card,base),(base,card)):
                    g.u.mem_write(SHARED+4+2*a,struct.pack("<H",b))
                r.collect(solo,card,base)
                row = cards[base]
                assert g.play_stack(solo)==(row["CID"],g.audio[row["Source CID"]],int(row["Power"]))
                for a in (card,base):
                    g.u.mem_write(SHARED+4+2*a,bytes(2))

            # One original, add a sticker, then lift it. Use the app's own
            # count and XOR logic to reconstruct the change both times.
            r.summary(original[:15])
            r.last[slot],r.totals[slot] = r.check(slot,[base])
            r.summary(mixed[:15])
            r.last[slot],r.totals[slot] = r.check(slot,[base,card],play=True)
            # Reordering the same two tags changes neither count nor XOR.
            r.summary(reverse[:15])
            assert not r.received and not r.requests
            r.summary(original[:15])
            r.check(slot,[base],play=True)
            r.last[slot] = r.totals[slot] = 0

            # Both tags newly present at once require a follow-up. Capture
            # the request independently of the CTI-only decoder test.
            r.summary(mixed[:15])
            assert r.requests == {slot:1} and not r.received
            assert g.u.mem_read(r.counts+0x20+4*slot,4)==struct.pack("<I",2)

            # Exercise both detail parsers, independent of the native transport.
            for case, ids in ((mixed,[base,card]),(reverse,[card,base])):
                r.detail(slot,case[15:19])
                r.check(slot,ids,play=True)
                r.detail(slot,case[19:],True)
                r.check(slot,ids,play=True)
                if golden:
                    g.u.mem_write(SHARED+0x40008+base,bytes([1]))
                    g.u.mem_write(SHARED+0x40008+card,bytes([1]))
                    r.scan_collection(r.received[slot][0])
                    assert all(g.u.mem_read(SHARED+0x40008+i,1)[0]==2 for i in ids)
            # Simulate the extra read reason used by the Collection screen.
            # A newly seen single card must request identity rather than
            # relying on the printed number alone.
            g.u.mem_write(r.reader+0x54,struct.pack("<I",16))
            # The portable fixture preserves its caller's prefix. The
            # standalone callback supplies zeroes for the same identity.
            for detail in (single[19:29], bytes(2)+single[21:29]):
                r.summary(single[:15])
                assert r.requests=={slot:1} and not r.received
                r.detail(slot,detail,True)
                identified,_ = r.check(slot,[card],play=True)
                if golden:
                    r.collect(identified,card,base)
            g.u.mem_write(r.reader+0x54,bytes(4))
    assert tested == set(cards)
    print(path.name, "ARM64 passed 440 IDs x 5 slots, CTI summaries, add, lift, CTI and game IDs in both orders.",
          "Printed collection and swapped playback passed." if golden else "Original app.",flush=True)


if __name__ == "__main__":
    if not __debug__ or len(sys.argv)<3:
        raise SystemExit("Run with assertions enabled and supply game.bin and local APK paths.")
    data = Path(sys.argv[1]).read_bytes()
    assert len(data)==440*782
    for arg in sys.argv[2:]:
        run(Path(arg),data)
