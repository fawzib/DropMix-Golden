"""Offline tests for the PC stock menu. No BLE or device calls."""
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import pr03_pc as pc


class Peer:
    def __init__(self, payload, *, state=1, lost=0, short=False, fail_final=False):
        self.state, self.lost, self.short, self.fail_final = state, lost, short, fail_final
        self.start = self.final = False
        self.is_connected = True
        self.services = self
        self.characteristics = [self.get_characteristic(x) for x in pc.FIELDS]
        self.reference = {n:payload[pc.START+2*i:pc.START+2*(i+w)] for n,i,w in pc.CONFIG}
        self.reference[2] = (33).to_bytes(2,"little")
        self.requests = []
        self.result = bytearray()
        self.payload = payload

    def get_service(self, uuid):
        return self if uuid == pc.LOADER else None

    def get_characteristic(self, uuid):
        return SimpleNamespace(uuid=uuid,properties={"read","write"})

    async def read_gatt_char(self, char, use_cached):
        assert not use_cached
        if char.uuid == pc.REV:
            return b"\6"
        if char.uuid == pc.CONTROL:
            if self.state is None:
                raise asyncio.TimeoutError
            return bytes([self.state])
        assert char.uuid == pc.DATA and not self.start
        return self.reference[self.requests[-1]][int(self.short):]

    async def write_gatt_char(self, char, data, response):
        assert response and not self.final
        if char.uuid == pc.CONFIGURE:
            assert not self.start
            self.requests.append(data[0])
        elif char.uuid == pc.CONTROL and data == b"\2":
            assert self.requests == [1,2,17,18] and not self.start
            self.start = True
        elif char.uuid == pc.DATA:
            assert self.start and len(data) == (16 if len(self.result)==38160 else 20)
            if self.lost == 1+len(self.result)//20:
                raise asyncio.TimeoutError
            self.result.extend(data)
        elif char.uuid == pc.CONTROL and data == b"\4":
            assert self.start and len(self.result)==38176
            if self.fail_final:
                raise asyncio.TimeoutError
            self.final = True
        else:
            raise AssertionError("Unexpected operation")


class Game:
    """PR03 game channel uses indications. Never let a game check select the loader."""
    def __init__(self, occupied):
        self.services = self
        self.occupied = occupied
        self.calls = 0

    def get_service(self, uuid):
        return self if uuid in (pc.APP,pc.game(1),pc.info(0x180a),pc.info(0x180f)) else None

    def get_characteristic(self, uuid):
        if uuid == pc.game(3):
            return SimpleNamespace(uuid=uuid,properties={"indicate"})
        return SimpleNamespace(uuid=uuid,properties={"read","write"})

    async def read_gatt_char(self, char, use_cached):
        assert not use_cached
        return {pc.REV:b"\6",pc.SELECT:b"\1",pc.info(0x2a26):pc.VERSION,
                pc.info(0x2a19):bytes([86])}[char.uuid]

    async def start_notify(self, char, notify):
        self.notify = notify

    async def stop_notify(self, char):
        self.notify = None

    async def write_gatt_char(self, char, value, response):
        assert (response and char.uuid == pc.game(2) and value == b"\xa3\x9f"+bytes(6))
        self.calls += 1
        self.notify(None,bytes([0,0,0xa3,0,0,int(self.occupied)])+bytes(12))


async def fast(delay):
    assert delay == .375


async def main():
    raw,payload = pc.verify()
    for occupied in (True,False):
        g=Game(occupied)
        try:
            await pc.verify_game(g, lambda _:None, empty=True)
            assert not occupied and g.calls==3
        except pc.Stop as exc:
            assert occupied and "Clear the five" in str(exc) and g.calls==1
        assert g.notify is None
    print("Normal profile checked three fresh indications, blocked an occupied slot, no mode selection.")
    with TemporaryDirectory() as d:
        target=Path(d)/"changed.img"
        target.write_bytes(raw[:-1]+b"!")  # disposable negative control
        with patch.object(pc,"FILE",target):
            try:
                pc.verify()
            except pc.Stop:
                pass
            else:
                raise AssertionError("Changed image accepted")
    dev = SimpleNamespace(address="target")
    ad = SimpleNamespace(local_name="Dropmix OTA",service_uuids=[])
    assert not pc.advertised("OTHER",dev,ad) and pc.advertised("TARGET",dev,ad)
    for state in (0,2,255,None):
        c=Peer(payload,state=state)
        try:
            await pc.install(c,None,print,fast)
        except (pc.Stop,asyncio.TimeoutError):
            assert not c.requests and not c.start and not c.result
        else:
            raise AssertionError("Status did not stop")
    c=Peer(payload,short=True)
    try:
        await pc.install(c,None,print,fast)
    except pc.Stop:
        assert not c.start and not c.result
    else:
        raise AssertionError("Short input accepted")
    print("Different file, wrong peer, four unready statuses and short input blocked.")
    # Run the verified ARM64 parser and merge once. Use the resulting packet
    # list for transport fault cases without repeating the lengthy generation.
    peer=Peer(payload)
    await pc.install(peer,pc.StockImage(),lambda _:None,fast)
    assert peer.start and peer.final
    delta=[i for i,(a,b) in enumerate(zip(payload,peer.result)) if a!=b]
    assert delta==[0,1,12,13,62] and peer.result[62:64]==peer.reference[2]
    print("1,909 packets and final control acknowledged. Synthetic trim preserved.")
    class Image:
        def prepare(self,values):
            assert values == list(peer.reference.values())
            return [bytes(peer.result[i:i+20]) for i in range(0,len(peer.result),20)]
    for number in (1,953,1909,0):
        c=Peer(payload,lost=number,fail_final=not number)
        try:
            await pc.install(c,Image(),lambda _:None,fast)
        except pc.Stop as exc:
            assert "unverified" in str(exc) and not c.final
            assert len(c.result) == (20*(number-1) if number else 38176)
        else:
            raise AssertionError("Missing acknowledgment ignored")
    print("First, middle, last and final-control interruptions all stopped unverified.")

if __name__=="__main__":
    asyncio.run(main())
