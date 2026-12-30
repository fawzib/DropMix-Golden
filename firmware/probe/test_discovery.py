"""Offline test of Bluetooth service callbacks in the two known Android builds.

The platform supplies a scan result and connection callbacks. Simulate discovery only.
No BLE library, device access, transfer, auth processing or modified APK.
"""
from hashlib import sha256
from pathlib import Path
import re
from struct import iter_unpack, pack, unpack_from
import sys
from uuid import UUID
from zipfile import ZipFile

from unicorn import Uc, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE
from unicorn.arm64_const import (UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP, UC_ARM64_REG_X0)
from check_pr03 import METADATA, verify
from test_versions import KNOWN


def check(condition, message):
    if not condition:
        raise AssertionError(message)


def load(path, profile=None, *, stock_text=None):
    verify(path, profile=profile, stock_text=stock_text)
    with ZipFile(path) as apk:
        code = apk.read("lib/arm64-v8a/libil2cpp.so")
        meta = apk.read(METADATA)
    check(KNOWN.get(sha256(code).hexdigest()) == sha256(meta).hexdigest(), "Unrecognized APK")
    rel = {p: v for p, kind, v in iter_unpack("<QQQ", code[0x9ad8:0x73a4b8]) if kind == 0x403}
    usage = {rel[0x29f5628+8*i]: v for i, v in iter_unpack("<II", meta[9372020:11099012])
             if v >> 29 in (3, 5)}
    mappings, text = {}, {}
    for ref in (0x2c24db8, 0x2c25540, 0x2be3510, 0x2c34a08, 0x2bba418, 0x2c12188,
                0x2bcf058, 0x2b9f358, 0x2c27f18, 0x2c40820, 0x2be1da8, 0x2c05b90):
        slot = rel[ref]
        ident = usage[slot]
        check(ident >> 29 == 3, "Missing delegate")
        index, = unpack_from("<i", meta, 1963264 + 56*(ident & 0x1fffffff) + 24)
        mappings[slot] = rel[rel[0x2b8df18] + index*8]
    # The app's own UUID literals and the image reader comment delimiter.
    for ref in (0x2bf4f70, 0x2c2f8a8, 0x2c2ff98, 0x2bd5540, 0x2bc5208, 0x2bbf010,
                0x2c40020, 0x2bed820, 0x2c34e00, 0x2bc07f8, 0x2be2840, 0x2bbcc30,
                0x2bc12b0, 0x2beaec8, 0x2c2fd28, 0x2bfa440, 0x2be2100, 0x2bf66c8, 0x2bf1e08,
                0x2bb32f8):
        slot = rel[ref]
        ident = usage[slot]
        check(ident >> 29 == 5, "Missing string literal")
        n, offset = unpack_from("<II", meta, 272 + 8*(ident & 0x1fffffff))
        text[slot] = meta[140648+offset:140648+offset+n].decode()
    # RuntimePlatform.Android as stored in the app, not the host OS.
    name, = unpack_from("<I", meta, 7758908+16*5824)
    check(meta.startswith(b"Android\0", 828756+name), "Unexpected platform enum")
    defaults = {field: offset for field, typ, offset in iter_unpack("<iii", meta[6626808:6694536])}
    platform, = unpack_from("<i", meta, 6694536+defaults[5824])
    check(platform == 11, "Unexpected platform value")
    return code, rel, mappings, text, platform


class Discovery:
    """Run ARM64 service, characteristic, readiness, update-loop and idle methods.

    Supply test doubles for managed objects, collections, UI and radio.
    Enter only the idle state. Halt on any request to leave it.
    """
    READER, UPDATER, GAME_LIST, PEER = 0x3050000, 0x3051000, 0x3052000, 0x3053000
    RETURN, COMPARE = 0x3060000, 0x3061000
    AWAKE_END, REGISTERED = 0x1a78f9c, {1, 3}

    def __init__(self, app, *, name="Dropmix OTA"):
        code, rel, self.targets, literals, platform = app
        self.text = {**literals, self.PEER: "synthetic-device"}
        self.u = u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        u.mem_map(0x730000, 0x2a00000)
        u.mem_write(0x730000, code[0x730000:0x22468d0])
        pointers = bytearray(0x2c456a0-0x2b8f4b0)
        for p, v in rel.items():
            if 0x2b8f4b0 <= p < 0x2c456a0:
                pointers[p-0x2b8f4b0:p-0x2b8f4b0+8] = pack("<Q", v)
        u.mem_write(0x2b8f4b0, bytes(pointers))
        for slot in self.targets.keys() | literals.keys():
            self.put(slot, slot)
        # Native singleton pointers. No game ready flag or version result.
        for i, (ptr, value) in enumerate(((0x2c16080, 0), (0x2c10df8, self.READER),
                                          (0x2bcb500, 0x3054000), (0x2b9f630, 0x3055000),
                                          (0x2bd1b78, 0x3058000), (0x2b979d0, 0x3059000))):
            obj = 0x3070000 + i*0x800
            self.put(rel[ptr], obj)
            self.put(obj+0xa0, obj+0x300)
            self.put(obj+0x300, value)
        for ref in (0x2bceab8, 0x2c15280, 0x2ba0aa0, 0x2c012d8, 0x2bab178, 0x2ba8380):
            self.put(rel[ref], 0x3080000)
        self.put(0x30800a0, 0x3080200)
        self.put(0x3080400, 0x3080600)
        self.put(0x3080600 + 0x1c0, self.COMPARE)
        self.put(self.READER + 0x68, self.GAME_LIST)
        # Bluetooth enabled, scanning eligible, no forced battery disconnect.
        # This illustrative scan threshold is not a measurement of the game.
        u.mem_write(self.READER+0x114, b"\1")
        # Exercise the reader's branch which actually requires game reports.
        u.mem_write(0x3055038, pack("<I", 4))
        u.mem_write(0x3058028, pack("<i", -70))
        self.scan_callback = None
        self.connection_callbacks = None
        self.heap = iter(range(0x3090000, 0x3120000, 0x80))
        self.lists = {self.GAME_LIST: []}
        self.bindings, self.pairs, self.states = {}, {}, {}
        self.requests, self.events = [], []
        self.pending = None
        self.stub = {
            0xeb4a88: lambda *_: 0, 0xeeba2c: lambda *_: next(self.heap),
            0xe74e9c: self.bind, 0x2186324: self.bind, 0x205ac8c: self.make_pair,
            0xc920c4: self.register, 0xc90f4c: lambda obj, state, _: self.states[state],
            0x1425f20: lambda *_: 0x3056000,  # UI battery monitor singleton
            0x141def0: lambda *_: 1, 0xb96d74: lambda *_: platform,
            0x1fdf7d8: self.bind, 0x1fe080c: self.bind,
            0x1fdc768: self.bind, 0x1fe03c8: self.bind,
            0xa82460: lambda a, b, _: self.text[a] == self.text[b],
            0xa86380: lambda a, b, _: self.text[a].startswith(self.text[b]),
            0xa86060: lambda a, b, _: self.text[b] in self.text[a],
            0xc38530: lambda _, a, b: a != b,
            0xa8607c: lambda _, a, b: not self.text.get(a),
            0xa8aba0: lambda *_: 0x3080400,  # OrdinalIgnoreCase
            self.COMPARE: lambda _, a, b: self.text[a].lower() == self.text[b].lower(),
            0xa870e4: lambda a, *_: self.string(self.text[a].lower()),
            0xa7cbe0: lambda _, a, b: self.text[a] == self.text[b],
            0xe33124: lambda a, *_: self.lists.update({a: []}),
            0xe348e0: lambda a, *_: self.lists[a].clear(),
            0xe34130: lambda a, b, _: self.lists[a].append(b),
            0xe360d8: lambda a, *_: len(self.lists[a]),
            0x1a77268: self.state,
        }
        # Object constructors, clock, logging, light and connection notifications.
        for addr in (0xc8fef0, 0x21ebd9c, 0x21f0f60, 0x204a1d0, 0x2050bc4, 0xc470e4,
                     0xbb1f5c, 0x16dce74, 0x1a584bc, 0x1441fb8, 0x142f250, 0x1c9d4a8,
                     0x1430180, 0xeeb98c, 0xa82cd0, 0x21d2150, 0x16dfb6c, 0x21cde58):
            self.stub[addr] = lambda *_: 0
        u.hook_add(UC_HOOK_CODE, self.hook)
        # Capture actual idle registration. Stop before any other startup work.
        self.run(0x1a78dd8, self.UPDATER, stop=self.AWAKE_END)
        check(set(self.states) == self.REGISTERED, self.states)
        self.put(self.UPDATER + 0x28, 0x3057000)  # managed dictionary
        # Idle is a precondition. No game connection, card traffic or Settings action.
        self.u.mem_write(self.UPDATER+24, pack("<I", 1))
        if name:
            self.scan(name, -40)
            self.connect()

    def put(self, p, v):
        self.u.mem_write(p, pack("<Q", v))

    def get(self, p):
        return unpack_from("<Q", self.u.mem_read(p, 8))[0]

    def string(self, value):
        ptr = next(self.heap)
        self.text[ptr] = value
        return ptr

    def bind(self, obj, owner, key):
        self.bindings[obj] = owner, self.targets[key]

    def make_pair(self, obj, start, tick):
        self.pairs[obj] = start, tick
        self.put(obj+24, tick)

    def register(self, _, state, pair):
        self.states[state] = pair

    def state(self, owner, state, _):
        check(owner == self.UPDATER, "unexpected state machine")
        self.requests.append(state)
        if state != 1:
            self.u.emu_stop()
            return
        self.u.mem_write(owner+24, pack("<I", state))

    def hook(self, u, pc, size, _):
        if pc == 0x1c9c598:  # Android scanner boundary
            check(not u.reg_read(UC_ARM64_REG_X0+1), "unexpected service filter")
            self.scan_callback = self.bindings[u.reg_read(UC_ARM64_REG_X0+3)]
            u.emu_stop()
            return
        if pc == 0x1c9bcd4:  # Android connection boundary
            check(u.reg_read(UC_ARM64_REG_X0+1) == self.PEER, "unexpected peer")
            self.connection_callbacks = [self.bindings[u.reg_read(UC_ARM64_REG_X0+i)]
                                         for i in range(2, 6)]
            u.emu_stop()
            return
        if pc in (0x1a80164, 0x1a807f0, 0x1a7fabc, 0x1a7dc30, 0x16de598):
            self.events.append(pc)
        if pc == 0xe74eac:  # Action.Invoke for idle update only
            obj, addr = self.bindings[u.reg_read(UC_ARM64_REG_X0)]
            check((obj, addr) == (self.UPDATER, 0x1a7dc30), "unexpected state delegate")
            u.reg_write(UC_ARM64_REG_X0, obj)
            u.reg_write(UC_ARM64_REG_PC, addr)
        elif pc == 0xe35868:  # List.RemoveAll uses the actual app predicate
            self.pending = (u.reg_read(UC_ARM64_REG_X0), u.reg_read(UC_ARM64_REG_X0+1))
            u.emu_stop()
        elif pc in self.stub:
            result = self.stub[pc](*(u.reg_read(UC_ARM64_REG_X0+i) for i in range(3)))
            if pc == 0x1a77268 and self.requests[-1] != 1:
                return
            u.reg_write(UC_ARM64_REG_X0, int(result or 0))
            u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))

    def run(self, entry, *args, stop=RETURN, limit=5000):
        u = self.u
        u.reg_write(UC_ARM64_REG_SP, 0x3040000 if entry not in (0x204b9f8, 0x21f622c) else 0x3020000)
        u.reg_write(UC_ARM64_REG_LR, self.RETURN)
        for i, x in enumerate(args):
            u.reg_write(UC_ARM64_REG_X0+i, x)
        while True:
            u.emu_start(entry, stop, count=limit)
            if self.pending is None:
                break
            seq, pred = self.pending
            self.pending = None
            ctx = u.context_save()
            obj, callback = self.bindings[pred]
            check(callback in (0x204b9f8, 0x21f622c), "unexpected predicate")
            old = self.lists[seq]
            self.lists[seq] = [v for v in old if not self.run(callback, obj, v)]
            u.context_restore(ctx)
            u.reg_write(UC_ARM64_REG_X0, len(old)-len(self.lists[seq]))
            entry = u.reg_read(UC_ARM64_REG_LR)
        pc = u.reg_read(UC_ARM64_REG_PC)
        check(pc in (stop, 0x1c9c598, 0x1c9bcd4) or (pc == 0x1a77268 and self.requests[-1] != 1),
              f"Unexpected stop at {pc:#x} from {entry:#x}")
        return u.reg_read(UC_ARM64_REG_X0)

    def scan(self, name, signal):
        self.run(0x16e662c, self.READER)
        check(self.scan_callback == (self.READER, 0x16e1994), "no Android scan callback")
        owner, addr = self.scan_callback
        self.run(addr, owner, self.PEER, self.string(name), signal & 0xffffffff)
        return self.connection_callbacks is not None

    def dispatch(self, index, *args):
        owner, addr = self.connection_callbacks[index]
        check(owner == self.READER, "unexpected receiver")
        self.run(addr, owner, self.PEER, *args)

    def connect(self):
        check(self.connection_callbacks is not None, "no connection request")
        self.dispatch(0)
        check(self.requests == [1] and self.events == [0x1a80164], self.requests)
        obj, addr = self.bindings[self.pairs[self.states[1]][0]]
        check((obj, addr) == (self.UPDATER, 0x1a7a1cc), "unexpected idle entry")
        self.run(addr, obj)
        check(not self.run(0x16de598, self.READER, 0), "game should not be ready")
        check(len(self.lists[self.GAME_LIST]) == 7, "unexpected game profile")

    def service(self, name):
        n = len(self.events)
        self.dispatch(1, self.string(name))
        check(self.events[n:] == [0x1a807f0], "missing OnService")

    def characteristic(self, service, name):
        n = len(self.events)
        self.dispatch(2, self.string(service), self.string(name))
        check(self.events[n:] == [0x1a7fabc], "missing OnCharacteristic")

    def tick(self):
        self.run(0x1a79d20, self.UPDATER)

    def ready(self):
        return tuple(self.run(addr, self.UPDATER) for addr in (0x1a77a00, 0x1a77988))

    def expected(self):
        return [self.text[x] for x in self.lists[self.get(self.UPDATER+0x58)]]


def check_stock(app, profile, updater, optional):
    """Feed all stock declarations to both app builds in firmware order.

    Compare discovery only. The game handshake and OTA transfer are separate.
    """
    last = max(max(c.value, c.cccd) for s in profile for c in s.fields)
    header = Path(__file__).resolve().parents[1] / "csr_runtime.h"
    bound, = re.findall(r"\bGOLDEN_PR03_LAST_HANDLE\s*=\s*(\d+)\b", header.read_text(encoding="ascii"))
    check(last == int(bound), "controller boundary disagrees with PR03")
    ids = {s.uuid for s in profile} | {c.uuid for s in profile for c in s.fields}
    check(not ids.intersection(optional), "Golden and PR03 UUID collision")
    game, ota = profile[-2:]
    check(ota.uuid == updater.lower(), "APK expects another updater")
    check(len(game.fields) == 7 and len(ota.fields) == 4, "unexpected native profile")
    for extended in (False, True):
        d = Discovery(app, name="DropMix")
        pending = {d.text[t].lower() for t in d.lists[d.GAME_LIST]}
        check(pending == {c.uuid for c in game.fields}, "APK and PR03 game fields disagree")
        for s in profile:
            d.service(s.uuid)
            if s == ota:
                check({t.lower() for t in d.expected()} == {c.uuid for c in ota.fields},
                      "APK and PR03 updater fields disagree")
            for field in s.fields:
                d.characteristic(s.uuid, field.uuid)
                pending.discard(field.uuid)
                check({d.text[t].lower() for t in d.lists[d.GAME_LIST]} == pending,
                      "game discovery diverged")
                check(d.ready() == (int(field.value == last), 0), "unexpected updater readiness")
        if extended:
            d.service(optional[0])
            for field in optional[1:]:
                d.characteristic(optional[0], field)
        check(not d.lists[d.GAME_LIST] and not d.expected() and d.ready() == (1, 0),
              "missing native characteristics")
        d.events.clear()
        d.tick()
        check(d.requests == [1] and d.events[0] == 0x1a7dc30, "unexpected OTA transition")


def run(path):
    profile = []
    app = load(path, profile)
    _, rel, _, text, _ = app
    db = Path(__file__).resolve().parents[1] / "golden_service.db"
    service, report, writer = [str(UUID(v)) for v in
                               re.findall(r"uuid\s*:\s*0x([0-9A-Fa-f]+)", db.read_text(encoding="ascii"))]
    application, loader = (text[rel[ref]] for ref in (0x2bf4f70, 0x2c2f8a8))
    check(len({application, loader, service, report, writer}) == 5, "service collision")
    check_stock(app, profile, application, (service, report, writer))
    print(Path(path).name, "matched the full Settings PR03 database before and after appending Golden.")
    for name, signal, expected in (("DropMix", -40, True), ("Dropmix OTA", -40, True),
                                   ("Unrelated", -40, False), ("Dropmix OTA", -71, False),
                                   ("Dropmix OTA", -70, False), ("Dropmix OTA", -69, True),
                                   ("Dropmix OTA", 127, False)):
        d = Discovery(app, name=None)
        check(d.scan(name, signal) == expected, (name, signal))

    def waiting(d, ready=(0, 0)):
        check(d.ready() == ready, (d.ready(), ready))
        d.events.clear()
        d.tick()
        check(d.requests == [1] and d.events[0] == 0x1a7dc30, "unexpected transition")

    # Service definitions come from the actual app. Isolate the Golden
    # extension from both lists and from the seven ordinary game fields.
    a = Discovery(app, name="DropMix")
    a.service(application)
    normal = a.expected()
    b = Discovery(app)
    b.service(loader)
    recovery = b.expected()
    check(len(set(normal)) == len(normal) == 4 and len(set(recovery)) == len(recovery) == 6,
          "unexpected profile")
    check(not {service, report, writer}.intersection(normal+recovery), "field collision")
    for d, profile, fields, final in ((a, application, normal, (1, 0)), (b, loader, recovery, (0, 1))):
        waiting(d)
        d.service(service)
        for item in (report, writer):
            d.characteristic(service, item)
        check(d.expected() == fields, "optional service changed expected fields")
        for item in fields[:-1]:
            d.characteristic(profile, item)
            waiting(d)
        d.characteristic(profile, fields[-1])
        check(d.ready() == final, "profile readiness")
        check(len(d.lists[d.GAME_LIST]) == 7, "game state changed")
        if d is a:
            waiting(d, final)
        else:
            d.events.clear()
            d.tick()
            check(d.requests == [1, 10] and d.events == [0x1a7dc30], "unexpected loader path")

    # Simulate an isolated loader. No Golden service, game profile or
    # preceding Settings transition. Check each omission independently.
    for missing in range(len(recovery)):
        d = Discovery(app)
        d.service(loader.upper())
        order = [field for i, field in enumerate(recovery) if i != missing][::-1]
        for item in order + order[:1]:
            d.characteristic(loader.upper(), item.upper())
        check(d.expected() == [recovery[missing]], "unexpected missing fields")
        waiting(d)
        d.characteristic(loader, recovery[missing])
        check(d.ready() == (0, 1), "missing final callback")
        d.events.clear()
        d.tick()
        check(d.requests == [1, 10] and d.events == [0x1a7dc30], "loader not recognized")
        check(len(d.lists[d.GAME_LIST]) == 7, "game reports unexpectedly present")

    d = Discovery(app)
    d.service(loader)
    for field in recovery:
        d.characteristic(loader, field)
    d.run(0x1a80130, d.UPDATER)  # OnDisconnect before the next Update
    waiting(d)
    check(not d.run(0x1a77748, d.UPDATER), "stale connection")
    print(Path(path).name, "passed Android scan callbacks, application service discovery, Golden coexistence,",
          "six incomplete loader lists, reordered fields, duplicates and disconnect.")
    print("Idle requested state 10 with a complete simulated loader. Stopped before state entry.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Supply original 1.9.0 or Golden 1.2.7/1.2.8 APK paths.")
    for filename in sys.argv[1:]:
        run(Path(filename))
