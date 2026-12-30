"""Run the Android updater after a simulated PR03 disconnect or from idle.

All connections, managed objects, clocks and replies are local test doubles.
The original ARM64 routines decide when to wait, retry, read or leave a state.
Stop after the first loader status decision. No update write, authentication,
device access, loader program, image processing or Android platform calls.
"""
from pathlib import Path
from struct import pack, unpack_from
import sys

from unicorn.arm64_const import UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_S0, UC_ARM64_REG_X0
from test_update_close import CLOSE_REFS, Close, check, setup


REFS = CLOSE_REFS + (0x2c3cfe8, 0x2bf23a0, 0x2c36240, 0x2bd5b60, 0x2b9a9d0,
                     0x2bc37f8)


class Reconnect(Close):
    AWAKE_END, REGISTERED = 0x1a793dc, set(range(1, 11))
    SWITCH = 0x1a77268
    ACTION = 0xe74eac
    RETRY_SCAN = 0x1a7d908
    RESCAN = 0x16e7904
    QUERY = 0x1a7ac28
    COMPLETE = 0x1a7845c

    def make_pair(self, obj, start, tick):
        super().make_pair(obj, start, tick)
        self.put(obj + 16, start)

    def prepare(self, app):
        super().prepare(app)
        _, rel, _, literals, _ = app
        self.loader = literals[rel[0x2c2f8a8]]
        self.field = literals[rel[0x2c40020]]
        # Compare against the SDK's public service and transfer control IDs.
        suffix = "-d102-11e1-9b23-00025b00a5a5"
        check((self.loader, self.field) == ("00001010" + suffix, "00001015" + suffix),
              "unexpected updater service or transfer control field")
        self.now = 0.0
        self.initial = False
        self.searches = []
        self.reads = []
        self.timeouts = []
        self.callbacks = []
        self.transitions = False
        device = 0x307a000
        self.put(rel[0x2bd5018], device)
        self.put(device + 0xa0, device + 0x300)
        self.put(device + 0x300, device + 0x400)
        del self.stub[0x16dfb6c]  # run the real stop-scan path
        self.stub.update({
            0x2048e10: lambda *_: 0,  # state object
            0xc92630: lambda _, state, unused: state in self.states,
            0xc470e4: self.clock,
            0x1a8d320: lambda *_: self.initial,
            0x16e7b00: lambda *_: self.searches.append("initial"),
            0x205658c: lambda *_: 0,
            0x1ca13d0: lambda *_: self.timeouts.append(self.now),
            0x1c997e4: lambda *_: None,  # stop Android scan
            0x1c9bba4: lambda *_: 0,
            0x20497f0: lambda *_: 0,
            0x206b414: lambda *_: 0,
        })

    def clock(self, *_):
        self.u.reg_write(UC_ARM64_REG_S0, unpack_from("<I", pack("<f", self.now))[0])

    def word(self, offset):
        return unpack_from("<I", self.u.mem_read(self.UPDATER + offset, 4))[0]

    def hook(self, u, pc, size, data):
        if getattr(self, "transitions", False):
            reg = lambda i: u.reg_read(UC_ARM64_REG_X0 + i)
            if pc == self.SWITCH and reg(1) in (9, 10):
                check(reg(0) == self.UPDATER, "unexpected state owner")
                check((self.requests[-1], reg(1)) in ((8, 9), (9, 10), (1, 10)),
                      "unexpected state change")
                self.requests.append(reg(1))
                return  # Use the actual state setter and its registration lookup.
            if pc == self.RESCAN:
                self.searches.append("retry")
            if pc == self.ACTION:
                owner, action = self.bindings[reg(0)]
                check(owner == self.UPDATER and action in (
                    self.entry(1, 1), self.entry(9), self.entry(9, 1),
                    self.entry(10), self.entry(10, 1), self.RETRY_SCAN),
                    "unexpected action during reconnect")
                u.reg_write(UC_ARM64_REG_X0, owner)
                u.reg_write(UC_ARM64_REG_PC, action)
                return
            if pc == self.READ:
                check(reg(1) == self.PEER and self.text[reg(2)] == self.loader and
                      self.text[reg(3)] == self.field and self.field in self.fields,
                      "unexpected first loader read")
                self.reads.append(self.now)
                wrapper, callback = self.bindings[reg(4)]
                check(callback == 0x2071ab4, "unexpected read wrapper")
                self.callbacks.append((wrapper, callback))
                u.reg_write(UC_ARM64_REG_X0, 0)
                u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))
                return
        super().hook(u, pc, size, data)

    def begin(self, ota, order="prompt", initial=False):
        self.confirm(delay=False)
        check(self.check_selection(ota, 6, 1), "missing updater selection")
        self.initial = initial
        self.transitions = True
        self.finish(order)
        check(self.word(24) == 9 and not self.word(0x78) and
              self.searches == (["initial"] if initial else []), "unexpected switch")
        if order == "late":
            self.observed_close()
        check(self.requests[-1] == 9 and self.ready() == (0, 0) and
              not self.get(self.UPDATER + 0x48), "stale application session")

    def observed_close(self):
        self.scan_callback = None
        self.dispatch(3)
        check(self.scan_callback == (self.READER, 0x16e1994),
              "disconnect did not restart scanning")

    def offer(self, name):
        self.connection_callbacks = None
        owner, scan = self.scan_callback
        self.run(scan, owner, self.PEER, self.string(name), (-40) & 0xffffffff)
        return self.connection_callbacks is not None

    def reopened(self, service=None):
        check(self.offer("Dropmix OTA"), "no reconnect request")
        self.dispatch(0)
        check(self.get(self.UPDATER + 0x48) == self.PEER and self.word(24) == 9
              and self.requests[-1] == 9, "reconnect discarded update state")
        self.service(service or self.loader)
        self.fields = self.expected()
        check(len(set(self.fields)) == (4 if service else 6), "wrong reconnect list")

    def report(self, value):
        wrapper, callback = self.callbacks[-1]
        array = 0x3079000
        self.u.mem_write(array + 0x18, pack("<QB", 1, value))
        self.run(callback, wrapper, self.PEER, array, stop=0x1fdc778)
        owner, reply = self.bindings[self.u.reg_read(UC_ARM64_REG_X0)]
        check((owner, reply) == (self.UPDATER, self.COMPLETE) and
              self.u.reg_read(UC_ARM64_REG_X0 + 1) == array, "wrong loader callback")
        self.run(reply, owner, array)
        check(self.word(0x3c) == value, "loader result not recorded")

    def wait(self, state, seconds, attempts):
        # Run Update, including both timer calculations. Equal to the limit
        # must not expire. Use exactly representable binary fractions.
        before = len(self.timeouts)
        for attempt in range(1, attempts + 1):
            self.now += seconds
            self.tick()
            check(self.requests[-1] == state and len(self.timeouts) == before + attempt - 1,
                  "timeout at or before the threshold")
            self.now += 0.125
            self.tick()
            check(self.requests[-1] == (16 if attempt == 5 else state) and
                  self.word(0x78) == attempt and len(self.timeouts) == before + attempt,
                  "unexpected timeout count or terminal state")
            if state == 9:
                check(self.searches.count("retry") == min(attempt, 4) and not self.reads,
                      "wrong loader search retry")
            else:
                check(len(self.reads) == min(attempt + 1, 5), "wrong loader read retry")

    def complete(self):
        for field in reversed(self.fields):
            self.characteristic(self.loader, field)
        check(self.ready() == (0, 1), "loader still missing")
        self.tick()
        check(self.word(24) == 10 and self.requests[-1] == 10 and self.reads == [self.now]
              and self.word(0x78) == 0 and self.word(0x3c) == 0xffffffff,
              "expected a fresh loader read")

    def decision(self, value):
        self.report(value)
        self.tick()
        check(self.requests[-2:] == [10, 11 + value], "unexpected loader status branch")


def run(path):
    app, profile, connection = setup(path, Reconnect, REFS)
    ota = profile[-1]

    def start(order="prompt", initial=False):
        d = connection(extended)
        d.begin(ota, order, initial)
        check(d.requests == [1, 4, 5, 6, 7, 8, 9], "unexpected switch history")
        return d

    for extended in (False, True):
        for order in ("early", "prompt", "late"):
            for initial in (False, True):
                d = start(order, initial)
                check(not d.offer("DropMix") and not d.offer("Unrelated"),
                      "normal scan selected a peer while waiting for loader")
                d.wait(9, 12, 4 if initial else 0)
                d.reopened()
                d.complete()
                d.decision(int(initial))

        # No matching advertisement or a loader name with the game profile.
        for normal in (False, True):
            d = start()
            if normal:
                d.reopened(ota.uuid)
                for field in d.fields:
                    d.characteristic(ota.uuid, field)
                check(d.ready() == (1, 0), "incorrect game profile")
            d.wait(9, 12, 5)

        # Losing a partial service must clear the list. On reconnection
        # just the field that was absent cannot complete the next session.
        for missing in range(6):
            d = start()
            d.reopened()
            field = d.fields[missing]
            for other in d.fields:
                if other != field:
                    d.characteristic(d.loader, other)
            d.tick()
            check(d.expected() == [field] and not d.reads, "accepted partial loader")
            d.observed_close()
            d.reopened()
            d.characteristic(d.loader, field)
            d.tick()
            check(len(d.expected()) == 5 and not d.reads, "stale loader discovery")
            d.complete()
            d.decision(missing % 2)

        for outcome in ("disconnect", "silent", "unexpected", "delayed"):
            d = start()
            d.reopened()
            d.complete()
            if outcome == "disconnect":
                d.dispatch(3)
                check(d.requests[-2:] == [10, 16] and not d.get(d.UPDATER + 0x48),
                      "accepted disconnect during status read")
            elif outcome == "delayed":
                d.wait(10, 2, 4)
                d.decision(1)
            else:
                if outcome == "unexpected":
                    d.report(255)
                d.wait(10, 2, 5)

    for value in (0, 1):
        d = Reconnect(app)
        d.prepare(app)
        d.transitions = True
        d.service(d.loader)
        d.fields = d.expected()
        d.complete()
        d.decision(value)
        check(d.requests == [1, 10, 11 + value] and len(d.lists[d.GAME_LIST]) == 7,
              "idle loader required game discovery")
    print(path.name, "passed 36 post-selection cases on stock and extended profiles and two idle cases.")
    print("Checked disconnect, rescanning, incomplete services, retries and first status decisions.")
    print("Simulated replies only. No selection write, loader execution, update or board access.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Supply the path of an existing original or Golden APK.")
    for path in sys.argv[1:]:
        run(Path(path))
