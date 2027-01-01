"""Optional hardware-free ARM regressions for the DropMix 1.9 card lookup."""
import csv
import os
import posixpath
import re
import struct
import subprocess
import unittest
from hashlib import sha256
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import UnityPy
from unicorn import Uc, UC_ARCH_ARM, UC_ARCH_ARM64, UC_HOOK_CODE, UC_MODE_ARM
from unicorn.arm_const import (UC_ARM_REG_FP, UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2,
                               UC_ARM_REG_R3, UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_R9, UC_ARM_REG_SP)
from unicorn.arm64_const import (UC_ARM64_REG_FP, UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
                                 UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2, UC_ARM64_REG_X19,
                                 UC_ARM64_REG_X20, UC_ARM64_REG_X21, UC_ARM64_REG_X25, UC_ARM64_REG_X27)

from make_patch import APK, ROOT

LIB = "lib/arm64-v8a/libil2cpp.so"
RETURN = 0x3200000
SHARED = 0x3000000
LOCAL = Path(os.environ.get("GOLDEN_APK", ROOT / "output" / "DropMix-Golden.apk")).resolve()
LOAD_CARDS, GUID_TO_ID, GET_MIX_POWER, COUNT_POWER = 0x16B57D8, 0x16B1FE0, 0x1D1CA9C, 0x1D07DB8


class CardRuntime:
    """Execute the real CSV parser, card constructor, ID lookup and mix scoring.

    Stub the managed runtime, collections, inactive slots and unrelated side
    effects. The card database and slot array start empty for each launch.
    """
    def __init__(self, code, metadata):
        if sha256(code).hexdigest() not in {
            "3fe353cae0b87fa76e640cac8bdc261951b630e5375a544f47fffb951120bc99",  # Original
            "5ef96816671c8daa6e903d5d342f763689c821c8c16c5602fffde2066377d654",  # Golden
            "4613b85feaf290b1f4ffbe54449faf82244ba0e10e7ce849c6377619757cf6f7",
            "6771256e1414cc2eb94ca664abeb8055b9c51b777c4104c504a40a96f8de09bc",
            "c28503b99756626d0ae73763f347f497c0ca514a2b23f8128938e3db149e6f1e",  # Firmware menu and DG revision support
            "cf239a5b36c3f070bd98618f34c169b7f76a891efb7252ba6b774893ff79208b",  # Swaps input and Clone Card lights
        }:
            raise ValueError("Unexpected DropMix IL2CPP binary")
        self.u = u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        # The stub allocator retains every temporary for the entire test run.
        u.mem_map(0x730000, 0x5900000)
        u.mem_write(0x730000, code[0x730000:0x22468d0])
        u.mem_write(0x29e2070, code[0x29e2070:0x29e3000])
        self.heap = 0x3300000
        self.text, self.ids, self.tables = {}, {}, {}
        self.audio = {}
        self.db, self.slots = self.alloc(), self.alloc()
        self.cards = self.alloc(0x200)
        self.put(self.slots + 0x40, self.cards)
        self.put(self.cards + 0x18, 5)
        for offset in (0x38, 0x40, 0x48, 0x50, 0x68):
            table = self.alloc()
            self.put(self.db + offset, table)
            self.tables[table] = {}
        self.data = self.tables[self.word(self.db + 0x38)]

        # Restore the relevant GOT entries and IL2CPP literals directly from
        # this build's ELF RELA records and metadata usage table.
        rel = {p: target for p, kind, target in struct.iter_unpack("<QQQ", code[0x9ad8:0x73a4b8])
               if kind == 0x403}
        usage = {rel[0x29f5628 + 8 * i]: literal & 0x1fffffff
                 for i, literal in struct.iter_unpack("<II", metadata[9372020:11099012])
                 if literal >> 29 == 5}
        pointers = bytearray(0x2c456a0 - 0x2b8f4b0)
        for got, target in rel.items():
            if 0x2b8f4b0 <= got < 0x2c456a0:
                struct.pack_into("<Q", pointers, got - 0x2b8f4b0, target)
        u.mem_write(0x2b8f4b0, bytes(pointers))
        for got in (0x2c09c88, 0x2bbc950, 0x2be41e8, 0x2b9a050, 0x2bd6b60, 0x2bb0f00,
                    0x2c3aad8, 0x2be3310, 0x2bd5650, 0x2bf7458, 0x2c2e848):
            size, start = struct.unpack_from("<II", metadata, 272 + 8 * usage[rel[got]])
            self.put(rel[got], self.string(metadata[140648 + start:140648 + start + size].decode()))
        for got, value in ((0x2bab178, self.string("")), (0x2c3e670, self.db), (0x2c28668, 0)):
            klass, statics = self.alloc(), self.alloc()
            self.put(rel[got], klass)
            self.put(klass + 0xa0, statics)
            self.put(statics, value)

        s = self.text
        self.services = {
            0x73D1B0: self.getenv,
            0x73C890: lambda a, b, c: 42,  # open
            0x73D290: lambda a, b, c: 0,  # close
            0x73C830: lambda a, b, c: SHARED,  # mmap
            0xEB4A88: lambda a, b, c: 0,  # IL2CPP metadata initializer
            0xEEBA2C: lambda a, b, c: self.alloc(),
            0xEA8DDC: lambda a, b, c: 0,
            0xEF0D40: lambda a, b, c: self.array([0] * b),
            0xC45E40: lambda a, b, c: a,  # TextAsset.get_text
            0xA82940: lambda a, b, c: self.array([self.string(x) for x in s[a].split(chr(self.word(b + 32)))]),
            0xA83444: lambda a, b, c: self.string(s[a].strip()),
            0xA7E57C: lambda a, b, c: ord(s[a][b]),
            0xA7DFA4: lambda a, b, c: self.string(s[b] + s[c]),
            0xA7A8FC: lambda a, b, c: len(s[a]),
            0xA7A904: lambda a, b, c: self.string(s[a][b:b + c]),
            0xA7CBE0: lambda a, b, c: int(s[b] == s[c]),
            0xA7C554: lambda a, b, c: int(s[b] != s[c]),
            0x9E3C64: lambda a, b, c: int(s[b]),  # Convert.ToInt32
            0xA38240: lambda a, b, c: int(s[b]),  # Int32.Parse
            0xB8782C: lambda a, b, c: int(s[b]),  # UInt32.Parse
            0xCB5ADC: lambda a, b, c: int(b in self.tables[a]),
            0xCB4360: lambda a, b, c: self.tables[a][b],
            0xCB5540: self.add,
            0xCBD6C0: lambda a, b, c: int(b in self.tables[a]),
            0xCBBF44: lambda a, b, c: self.tables[a][b],
            0x17A5148: lambda a, b, c: 0,  # no async card cache
            0xD23144: lambda a, b, c: int(b in self.tables[a]),
            0xD21A60: lambda a, b, c: self.tables[a][b],
            0xD21D20: self.add,
            0xCBC234: self.add,
            0xE33124: lambda a, b, c: 0,  # list constructor
            0xE34130: lambda a, b, c: 0,  # list append
            0x1D07EBC: lambda a, b, c: 0,  # IsSlotSilenced
        }
        for pc in [*self.services, 0x16AF4D4]:
            u.hook_add(UC_HOOK_CODE, self.service, begin=pc, end=pc)

    def getenv(self, address, *_):
        if self.u.mem_read(address, 16) != b"GOLDEN_SCAN_MAP\0":
            raise ValueError("Unexpected mapping key")
        return address

    def service(self, u, pc, size, _):
        if pc == 0x16AF4D4:  # Skip nonessential bookkeeping after CTI mappings
            u.reg_write(UC_ARM64_REG_PC, 0x16AF6E0)
            return
        args = (u.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2))
        u.reg_write(UC_ARM64_REG_X0, self.services[pc](*args))
        u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))

    def alloc(self, size=0x120):
        addr = self.heap
        self.heap += (size + 15) & ~15
        return addr

    def put(self, address, value):
        self.u.mem_write(address, struct.pack("<Q", value))

    def word(self, address):
        return struct.unpack("<Q", self.u.mem_read(address, 8))[0]

    def array(self, values):
        address = self.alloc(32 + 8 * len(values))
        self.put(address + 24, len(values))
        for i, v in enumerate(values):
            self.put(address + 32 + 8 * i, v)
        return address

    def string(self, text):
        if text not in self.ids:
            pointer = self.alloc(16)
            self.text[pointer] = text
            self.ids[text] = pointer
        return self.ids[text]

    def add(self, table, key, value):
        if key in self.tables[table]:
            raise ValueError("Duplicate card mapping")
        self.tables[table][key] = value
        return 0

    def call(self, function, obj, arg=0):
        u = self.u
        u.reg_write(UC_ARM64_REG_SP, RETURN - 16)
        u.reg_write(UC_ARM64_REG_LR, RETURN)
        u.reg_write(UC_ARM64_REG_X0, obj)
        u.reg_write(UC_ARM64_REG_X1, arg)
        u.emu_start(function, RETURN, count=5_000_000)
        if u.reg_read(UC_ARM64_REG_PC) != RETURN:
            raise RuntimeError("Emulated function did not return")
        return u.reg_read(UC_ARM64_REG_X0)

    def source(self, source_cid, test_power, audio_key):
        record = self.alloc()
        self.put(record + 0x10, self.string(source_cid))
        self.put(record + 0x28, test_power)
        audio = self.alloc()
        self.put(audio + 0x20, self.string(audio_key))
        self.put(record + 0x68, audio)
        self.audio[source_cid] = audio_key
        self.data[self.string(source_cid)] = record

    def load(self, text):
        self.call(LOAD_CARDS, self.db, self.string(text))

    def scan(self, cti, uid=0x12345678):
        cid = self.call(GUID_TO_ID, self.db, (cti << 48) | uid)
        self.put(self.cards + 32, cid)
        record = self.data[cid]
        source = self.text[self.word(record + 0xb0)]
        power = self.call(GET_MIX_POWER, self.slots)
        if self.call(COUNT_POWER, self.slots, power) != 1:
            raise AssertionError("CountPowerInMix disagrees with GetMixPower")
        return self.text[cid], source, power

    def physical_scan(self, cti, with_guid):
        u = self.u
        # Build a List<CardTag> with one entry at slot zero. Exercise the actual
        # BluetoothBoardReader BL and constructor for both packet formats.
        stack, items = self.alloc(), self.alloc()
        self.put(self.cards + 0x58, stack)
        self.put(stack + 0x10, items)
        self.put(stack + 0x18, 1)
        self.put(items + 0x18, 1)
        u.reg_write(UC_ARM64_REG_X0, items + 0x20)
        u.reg_write(UC_ARM64_REG_X1, cti)
        u.reg_write(UC_ARM64_REG_X2, ((cti << 48) | 0x12345678) if with_guid else 0)
        site = 0x16E2578 if with_guid else 0x16E711C
        u.emu_start(site, site + 4, count=100)
        if u.reg_read(UC_ARM64_REG_PC) != site + 4 or self.word(items + 0x20) != cti:
            raise AssertionError("Bluetooth tag must retain its original CTI")
        return self.play_stack(stack)

    def play_stack(self, stack):
        """Run an already decoded managed List<CardTag> through the slot-zero fixture."""
        u = self.u
        self.put(self.cards + 0x58, stack)
        # SetStackOnlyMode(false) repopulates music slots from the board stack.
        # Run through GameAudio.AddToMix's load of the audio key, before FMOD.
        u.reg_write(UC_ARM64_REG_SP, RETURN - 16)
        u.reg_write(UC_ARM64_REG_X0, self.slots)
        u.reg_write(UC_ARM64_REG_X1, 0)
        u.emu_start(0x1D168AC, 0x11BA310, count=10000)
        if u.reg_read(UC_ARM64_REG_PC) != 0x11BA310:
            raise AssertionError("GameAudio.AddToMix did not read the audio key")
        audio_key = self.text[u.reg_read(UC_ARM64_REG_X25)]
        cid = self.text[self.word(self.cards + 0x20)]
        power = self.call(GET_MIX_POWER, self.slots)

        # Also follow SetSlotStack's normal live-play path from the point at
        # which the new stack is installed, up to the resolved top card.
        slot_index = self.alloc()
        self.put(slot_index, 0)
        u.reg_write(UC_ARM64_REG_SP, RETURN - 0x1000)
        u.reg_write(UC_ARM64_REG_X19, self.slots)
        u.reg_write(UC_ARM64_REG_X20, slot_index)
        u.reg_write(UC_ARM64_REG_X27, slot_index)
        u.emu_start(0x1D0C780, 0x1D0D8E8, count=10000)
        if u.reg_read(UC_ARM64_REG_PC) != 0x1D0D8E8 or self.text[u.reg_read(UC_ARM64_REG_X0)] != cid:
            raise AssertionError("Live slot and audio selected different cards")
        return cid, audio_key, power


def runtime(apk, level_ids=None):
    # The source content table in level0 contains a separate Test Power.
    # Supply the source ID, test power and the actual audio key selected by AddToMix.
    game = CardRuntime(apk.read(LIB), apk.read("assets/bin/Data/Managed/Metadata/global-metadata.dat"))
    level = apk.read("assets/bin/Data/level0.split4")
    pos = level.index(b"CID,Artist,Name,Audio,") - 4
    for i in range(struct.unpack_from("<I", level, pos - 4)[0]):
        length = struct.unpack_from("<I", level, pos)[0]
        if i:
            rec = next(csv.reader(StringIO(level[pos + 4:pos + 4 + length].decode())))
            cid = rec[0] if level_ids is None else level_ids.get(rec[0], rec[0])
            game.source(cid, int(rec[8]), rec[3])
        pos += (length + 7) & ~3
    # Provide empty GameAudio and cache instances to SetStackOnlyMode.
    for got in (0x2C115E0, 0x2C09F48):
        klass, statics = game.alloc(), game.alloc()
        game.put(game.word(got), klass)
        game.put(klass + 0xA0, statics)
        game.put(statics, game.alloc())
    return game


def golden_tables(apk, patch=None, symbols=None):
    """Read the complete Unity file independently of the Java object's offsets."""
    prefix = "assets/bin/Data/sharedassets0.assets.split"
    chunks = []
    for i in range(246):
        name = prefix + str(i)
        source = patch if patch and name in patch.NameToInfo else apk
        chunks.append(source.read(name))
    env = UnityPy.load(b"".join(chunks))
    tables, other = {}, {}
    for obj in env.objects:
        if symbols is not None and obj.type.name == "Texture2D" and (obj.peek_name() or "").startswith("i_"):
            tex = obj.read()
            if tex.m_Width == 512 and tex.m_TextureFormat == 34:
                symbols[tex.m_Name] = sha256(tex.image_data[131072:163840]).digest()
        if obj.type.name == "TextAsset":
            asset = obj.read()
            if asset.m_Name in ("cards", "cards_s02", "cards_p01"):
                tables[obj.path_id, asset.m_Name] = asset.m_Script
                continue
        other[obj.path_id] = sha256(obj.get_raw_data()).digest()
    return tables, other


class CardTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(APK) as apk, ZipFile(ROOT / "builder" / "patch.zip") as patch:
            cls.symbols = {}
            cls.tables, cls.other = golden_tables(apk, patch, cls.symbols)
        cls.original = {row["Print ID"]: row for text in cls.tables.values()
                        for row in csv.DictReader(StringIO(text))}

    def check_scans(self, apk, tables, swaps):
        game = runtime(apk)
        for text in tables.values():
            game.load(text)
        self.assertEqual(len(self.original), 440)
        for physical, row in self.original.items():
            target = self.original[swaps.get(physical, physical)]
            self.assertEqual(game.scan(int(row["CTI"])),
                             (target["CID"], target["Source CID"], int(target["Power"])), physical)

    def test_stock(self):
        with ZipFile(APK) as apk:
            self.check_scans(apk, self.tables, {})

    def test_source_only_keeps_original_power(self):
        # Reproduce the toolkit's main-branch Full Swap on two different powers.
        with ZipFile(APK) as apk:
            game = runtime(apk)
        left, right = self.original["S01 C004"], self.original["S02 C018"]
        for card, other in ((left, right), (right, left)):
            text = StringIO()
            writer = csv.DictWriter(text, fieldnames=card)
            writer.writeheader()
            writer.writerow({**card, "Source CID": other["Source CID"]})
            game.load(text.getvalue())
        self.assertEqual(game.scan(45134), (left["CID"], right["Source CID"], 1))
        self.assertEqual(game.scan(2084), (right["CID"], left["Source CID"], 3))

    def test_level_only_keeps_original_power(self):
        # Safe Swap reassigns the source records in level0. Even with a different
        # Test Power on those records, the scoring code uses the catalog Power.
        left, right = self.original["S01 C004"], self.original["S02 C018"]
        a, b = left["Source CID"], right["Source CID"]
        with ZipFile(APK) as apk:
            game = runtime(apk, {a: b, b: a})
        for source, power in ((a, 3), (b, 1)):
            self.assertEqual(game.word(game.data[game.ids[source]] + 0x28), power)
        for text in self.tables.values():
            game.load(text)
        self.assertEqual(game.scan(45134), (left["CID"], a, 1))
        self.assertEqual(game.scan(2084), (right["CID"], b, 3))

    def test_card_information_art(self):
        with ZipFile(LOCAL) as apk:
            game = runtime(apk)
            arm = self.start_arm32(apk.read("lib/armeabi-v7a/libil2cpp.so"))
        for text in self.tables.values():
            game.load(text)
        # The panel holds the resolved CID. Do not swap the card again.
        game.u.mem_write(SHARED + 4 + 2 * 45134, struct.pack("<H", 2084))
        cid = game.call(0x16B1D18, game.db, 45134)
        self.assertEqual(game.text[cid], self.original["S02 C018"]["CID"])
        record, key = game.data[cid], game.string("mvp7_lead")
        panel, thumbs, thumb, full = game.alloc(), game.alloc(), game.alloc(), game.alloc()
        for wide in (True, False):
            if wide:
                u, fmt = game.u, "<Q"
                obj, flag, ret, arg = UC_ARM64_REG_X19, UC_ARM64_REG_X21, UC_ARM64_REG_X0, UC_ARM64_REG_X1
                pc, lr, sp = UC_ARM64_REG_PC, UC_ARM64_REG_LR, UC_ARM64_REG_SP
                start, end, unknown = 0x129426C, 0x12942B8, 0x1294274
                image, borrowed, static, get = 0xc8, 0xd0, 0xa0, 0x1c93f3c
                game.put(record + 0x58, key)
                game.put(panel + 0xe0, cid)
                globals_ = [(game.word(0x2bc5088), thumbs)]
            else:
                u, fmt = arm, "<I"
                obj, flag, ret, arg = UC_ARM_REG_R4, UC_ARM_REG_R6, UC_ARM_REG_R0, UC_ARM_REG_R1
                pc, lr, sp = UC_ARM_REG_PC, UC_ARM_REG_LR, UC_ARM_REG_SP
                start, end, unknown = 0xF96E64, 0xF96EC4, 0xF96E6C
                image, borrowed, static, get = 0x64, 0x68, 0x50, 0x1b8732c
                u.mem_map(0x3300000, 0x2000000)
                u.mem_write(panel + 0x74, struct.pack(fmt, cid))
                u.mem_write(record + 0x30, struct.pack(fmt, key))
                globals_ = []
                for got, singleton in ((0x2786b6c, game.db), (0x274a044, thumbs)):
                    pointer = game.alloc()
                    u.mem_write(got, struct.pack(fmt, pointer))
                    globals_.append((pointer, singleton))

                def lookup(cpu, address, size, _):
                    self.assertEqual(cpu.reg_read(arg), cid)
                    cpu.reg_write(ret, record)
                    cpu.reg_write(pc, cpu.reg_read(lr))
                u.hook_add(UC_HOOK_CODE, lookup, begin=0x146acec, end=0x146acec)
            for pointer, singleton in globals_:
                klass, fields = game.alloc(), game.alloc()
                u.mem_write(pointer, struct.pack(fmt, klass))
                u.mem_write(klass + static, struct.pack(fmt, fields))
                u.mem_write(fields, struct.pack(fmt, singleton))

            # Exercise the native panel and image getter, stubbing Unity's texture lookup.
            def texture(cpu, address, size, _):
                self.assertEqual(cpu.reg_read(arg), key)
                calls.append(cpu.reg_read(ret))
                cpu.reg_write(ret, result)
                cpu.reg_write(pc, cpu.reg_read(lr))
            u.hook_add(UC_HOOK_CODE, texture, begin=get, end=get)
            for original, result in ((full, thumb), (0, thumb), (0, 0), (full, 0)):
                calls = []
                u.reg_write(obj, panel)
                u.reg_write(flag, 0)
                u.reg_write(ret, int(not original))
                u.reg_write(sp, RETURN - 16)
                u.mem_write(panel + image, struct.pack(fmt, original))
                stop = end if original or result else unknown
                u.emu_start(start, stop, count=1000)
                self.assertEqual(u.reg_read(pc), stop)
                self.assertEqual(calls, [] if original else [thumbs])
                self.assertEqual(u.mem_read(panel + image, struct.calcsize(fmt)), struct.pack(fmt, original or result))
                self.assertEqual(u.mem_read(panel + borrowed, 1)[0], int(not original and bool(result)))

    def test_audio_library(self):
        # Exercise the same installer against a scratch directory. Damage only
        # the test copy and check that the APK repairs exactly those entries.
        jdk = ROOT / ".cache" / ("java-win" if os.name == "nt" else "java-linux") / "bin"
        with TemporaryDirectory(dir=ROOT / ".cache") as tmp:
            config = Path(tmp) / "BuildConfig.java"
            paths = (ROOT / "builder/cards.txt").read_text(encoding="ascii").splitlines()
            entries = "\\n".join(sorted({"/".join(p.split("/")[:2]) for p in paths}))
            config.write_text('package com.hasbro.dropmix.preservation;\n'
                              'final class BuildConfig { static final String PACK_HASH = '
                              '"c285d280456f9f45835bf2cdeee09916f4b7c60940eb7b1713720ee12d0568ac"; '
                              f'static final String CARD_ENTRIES = "{entries}"; }}\n', encoding="ascii")
            stubs = ROOT / "vendor/android-stubs.jar"
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-classpath", stubs, "-d", tmp, config,
                            ROOT / "launcher/Library.java", ROOT / "launcher/CardStorage.java",
                            ROOT / "tools/TestLibrary.java", ROOT / "tools/TestStorage.java"], check=True)
            subprocess.run([jdk / "java", "-cp", tmp + os.pathsep + str(stubs),
                            "com.hasbro.dropmix.preservation.TestLibrary",
                            LOCAL, tmp], check=True)

    def test_audio_cache_and_paths(self):
        with ZipFile(LOCAL) as apk:
            game = runtime(apk)
            arm = self.start_arm32(apk.read("lib/armeabi-v7a/libil2cpp.so"))
        # The card cache must act offline even if Android sees a network.
        for cpu, reg, sites in ((game.u, UC_ARM64_REG_X0, (0x17A1300, 0x1E53CA8)),
                                (arm, UC_ARM_REG_R0, (0x15AB25C, 0x1DA43FC))):
            for site in sites:
                cpu.reg_write(reg, 1)
                cpu.emu_start(site, site + 4, count=1)
                self.assertEqual(cpu.reg_read(reg), 0)
        status = game.alloc()
        for value, usable in ((0, 0), (1, 1), (2, 1), (3, 0), (4, 0)):
            game.put(status + 0x18, value)
            self.assertEqual(game.call(0x1E53C30, status), usable, value)

        # Run GameAudio.GetMusicPath, including its check for the card_audio
        # prefix and the real cache manager getter. Model only managed strings
        # and the Android asset root. Exercise every catalog entry and song.
        game.services[0x17A5148] = lambda a, b, c: 1
        game.services[0xA86380] = lambda a, b, c: int(game.text[a].startswith(game.text[b]))
        game.services[0xA92FCC] = lambda a, b, c: game.string(posixpath.join(game.text[b], game.text[c]))
        for pc in (0xA86380, 0xA92FCC):
            game.u.hook_add(UC_HOOK_CODE, game.service, begin=pc, end=pc)
        game.put(game.word(0x2C35E30), game.alloc())  # System.IO.Path class
        manager = game.call(0x17A4848, 0)
        roots = ["/storage/" + volume + "/Android/data/com.hasbro.dropmix/files/CardAssets"
                 for volume in ("emulated/0", "1234-ABCD")]
        base = ROOT / "input/android/data/com.hasbro.dropmix/files/CardAssets/card_audio"
        paths = {p[11:] for p in (ROOT / "builder/cards.txt").read_text().splitlines()
                 if p.startswith("card_audio/")}
        keys = set(game.audio.values())
        self.assertEqual(len(keys), 440)
        self.assertEqual({k + ".arktoc" for k in keys}, {p for p in paths if p.endswith(".arktoc")})
        indexed = set()
        for key in keys:
            toc = (base / (key + ".arktoc")).read_bytes()
            offset = 4
            for _ in range(struct.unpack_from("<I", toc)[0]):
                size, length = struct.unpack_from("<IB", toc, offset)
                offset += 5
                name = toc[offset:offset + length].decode()
                offset += length
                self.assertIn(name, paths, key)
                self.assertEqual((base / name).stat().st_size, size, name)
                indexed.add(name)
            self.assertEqual(len(toc) - offset, 16)
            self.assertTrue(any(p.startswith(key + "/" + key) and p.endswith(".midisong") for p in indexed), key)
        self.assertEqual(indexed, {p for p in paths if not p.endswith(".arktoc")})
        for path in indexed:
            if path.endswith(".midisong"):
                relative = "card_audio/" + path
                for root in roots:
                    game.put(manager + 0x18, game.string(root))
                    actual = game.call(0x11ABE54, 0, game.string(relative))
                    self.assertEqual(game.text[actual], root + "/" + relative)
            if path.endswith((".midisong", ".fusion")):
                refs = re.findall(rb'"([^"\n]*\.(?:mogg|fusion|mid))"', (base / path).read_bytes(), re.I)
                self.assertTrue(refs, path)
                for ref in refs:
                    target = posixpath.normpath(posixpath.join(posixpath.dirname(path), ref.decode()))
                    self.assertIn(target, indexed, path)

    def test_splash_completion(self):
        # Run the exact call sites on both ABIs. SetActive(false) must run
        # before the readiness flag, without touching the catalog or swap bank.
        with ZipFile(LOCAL) as apk:
            game = runtime(apk)
            arm = self.start_arm32(apk.read("lib/armeabi-v7a/libil2cpp.so"))
        for text in self.tables.values():
            game.load(text)
        for cpu, site, hide, arg, lr, pc in (
                (game.u, 0x190D66C, 0xBA2D5C, UC_ARM64_REG_X1, UC_ARM64_REG_LR, UC_ARM64_REG_PC),
                (arm, 0x175AB54, 0x7A3B84, UC_ARM_REG_R1, UC_ARM_REG_LR, UC_ARM_REG_PC)):
            self.assertEqual(cpu.mem_read(SHARED, 2), b"G\0")
            cpu.mem_write(SHARED + 2, b"\1\0")
            seen = []

            def hide_splash(u, address, size, _):
                seen.append((u.reg_read(arg), bytes(u.mem_read(SHARED, 4))))
                u.reg_write(pc, u.reg_read(lr))

            cpu.hook_add(UC_HOOK_CODE, hide_splash, begin=hide, end=hide)
            cpu.reg_write(arg, 0)
            cpu.emu_start(site, site + 4, count=32)
            self.assertEqual(cpu.reg_read(pc), site + 4)
            self.assertEqual(seen, [(0, b"G\0\1\0")])
            self.assertEqual(cpu.mem_read(SHARED, 4), b"G\1\1\0")

    def test_storage_switch(self):
        # Run the actual tap handler. It must hand the request to setup without
        # entering the legacy file mover or changing collection and UI bytes.
        with ZipFile(LOCAL) as apk:
            game = runtime(apk)
            arm = self.start_arm32(apk.read("lib/armeabi-v7a/libil2cpp.so"))
        for text in self.tables.values():
            game.load(text)
        for cpu, site, lr, pc, mapping, ptr in (
                (game.u, 0x10EA694, UC_ARM64_REG_LR, UC_ARM64_REG_PC, 0x2D92460, "<Q"),
                (arm, 0xD926CC, UC_ARM_REG_LR, UC_ARM_REG_PC, 0x2824D08, "<I")):
            for address in (0, SHARED):
                cpu.mem_write(mapping, struct.pack(ptr, address))
                cpu.mem_write(SHARED + 0x40004, b"\1\2\1\0\2\1")
                cpu.reg_write(lr, RETURN)
                cpu.emu_start(site, RETURN, count=16)
                self.assertEqual(cpu.reg_read(pc), RETURN)
                self.assertEqual(cpu.mem_read(SHARED + 0x40004, 6),
                                 b"\1\2\1" + bytes([int(bool(address))]) + b"\2\1")

    def test_home_header(self):
        # Exercise the real MenuController.Update exit on each architecture.
        # Only the Unity canvas property needs a stand-in.
        with ZipFile(LOCAL) as apk:
            game = runtime(apk)
            arm = self.start_arm32(apk.read("lib/armeabi-v7a/libil2cpp.so"))
        for text in self.tables.values():
            game.load(text)
        menu, bar, popup, board, firmware, top_canvas, board_canvas = range(0x3100000, 0x3100700, 0x100)
        flag = SHARED + 4 + 2 * 0x20000
        for cpu, site, active, this, arg, lr, pc, fp, sp, frame in (
                (game.u, 0x121CEE4, 0xB991B0, UC_ARM64_REG_X19, UC_ARM64_REG_X0, UC_ARM64_REG_LR,
                 UC_ARM64_REG_PC, UC_ARM64_REG_FP, UC_ARM64_REG_SP, 0x80),
                (arm, 0xF0F3DC, 0x798694, UC_ARM_REG_R4, UC_ARM_REG_R0, UC_ARM_REG_LR,
                 UC_ARM_REG_PC, UC_ARM_REG_FP, UC_ARM_REG_SP, 0x30)):
            wide = cpu is game.u
            ptr = "<Q" if wide else "<I"
            state = menu + (0xf0 if wide else 0x7c)
            modal = popup + (0x98 if wide else 0x4c)
            updating = firmware + (0x30 if wide else 0x18)
            cpu.mem_write(menu + (0xc0 if wide else 0x64),
                          struct.pack("<4Q" if wide else "<4I", bar, popup, board, firmware))
            cpu.mem_write(bar + (0x40 if wide else 0x20), struct.pack(ptr, top_canvas))
            cpu.mem_write(board + (0x30 if wide else 0x18), struct.pack(ptr, board_canvas))
            canvases = {top_canvas: 1, board_canvas: 0}

            def is_active(u, address, size, _):
                u.reg_write(arg, canvases[u.reg_read(arg)])
                u.reg_write(pc, u.reg_read(lr))

            def check(visible):
                cpu.reg_write(this, menu)
                cpu.reg_write(fp, RETURN)
                cpu.emu_start(site, site + 4, count=64)
                self.assertEqual(cpu.reg_read(pc), site + 4)
                self.assertEqual(cpu.reg_read(sp), RETURN - frame)
                self.assertEqual(cpu.mem_read(flag, 1), bytes([visible]))

            cpu.hook_add(UC_HOOK_CODE, is_active, begin=active, end=active)
            cpu.mem_write(flag - 2, b"\x34\x12")
            check(False)  # splash
            cpu.mem_write(SHARED + 1, b"\1\1\0")
            check(True)
            for address, count in ((state, 24), (modal, 15), (updating, 3)):
                for value in range(1, count + 1):
                    with self.subTest(site=hex(site), field=hex(address), value=value):
                        cpu.mem_write(address, struct.pack("<I", value))
                        check(False)
                cpu.mem_write(address, bytes(4))
                check(True)
            canvases[board_canvas] = 1
            check(False)
            canvases[board_canvas] = canvases[top_canvas] = 0
            check(False)
            canvases[top_canvas] = 1
            check(True)
            cpu.mem_write(bar + (0x40 if wide else 0x20), struct.pack(ptr, 0))
            check(False)
            self.assertEqual(cpu.mem_read(SHARED, 4), b"G\1\1\0")
            self.assertEqual(cpu.mem_read(flag - 2, 2), b"\x34\x12")

    def test_player_backup(self):
        jdk = ROOT / ".cache" / ("java-win" if os.name == "nt" else "java-linux") / "bin"
        with TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp, ROOT / "launcher/Swaps.java",
                            ROOT / "launcher/SaveBackup.java", ROOT / "tools/TestBackup.java"], check=True)
            subprocess.run([jdk / "java", "-cp", tmp, "com.hasbro.dropmix.preservation.TestBackup", LOCAL],
                           cwd=tmp, check=True)

    def test_offline_collection(self):
        with ZipFile(LOCAL) as apk:
            game = runtime(apk)
            arm = self.start_arm32(apk.read("lib/armeabi-v7a/libil2cpp.so"))
        for text in self.tables.values():
            game.load(text)
        stack, items = 0x3100000, 0x3100100
        owned = SHARED + 0x40008
        for cpu, scan, resume, arg, pc, sp, lr, cti, raw, dest in (
                (game.u, 0x16e17bc, 0x1d0b058, UC_ARM64_REG_X2, UC_ARM64_REG_PC, UC_ARM64_REG_SP,
                 UC_ARM64_REG_LR, UC_ARM64_REG_X1, 0x179076c, UC_ARM64_REG_X21),
                (arm, 0x14c51a8, 0x1c14fa4, UC_ARM_REG_R2, UC_ARM_REG_PC, UC_ARM_REG_SP,
                 UC_ARM_REG_LR, UC_ARM_REG_R1, 0x1596858, UC_ARM_REG_R9)):
            wide = cpu is game.u
            ptr = 8 if wide else 4
            # Swap Sweets #4 with Energy #3. Only Sweets was scanned.
            cpu.mem_write(SHARED + 4 + 2 * 45134, struct.pack("<H", 2084))
            for card in (45134, 2084, 64664):
                cpu.mem_write(owned + card, b"\1")
            tags = (45134, 45134, 0, 0x10000 + 2084, 64664, 1)
            cpu.mem_write(stack + 2 * ptr, struct.pack("<QI" if wide else "<II", items, len(tags)))
            cpu.mem_write(items + 3 * ptr, struct.pack("<I", len(tags)))
            data = b"".join(struct.pack("<I4xQ8x", tag, i) for i, tag in enumerate(tags))
            cpu.mem_write(items + 4 * ptr, data)
            # Ignore a placement already queued at menu entry, then allow
            # the same physical stack to reach the game after dismissal.
            for overlay in (1, 2):
                cpu.mem_write(SHARED + 0x50088, bytes([overlay]))
                cpu.reg_write(sp, RETURN)
                cpu.reg_write(arg, stack)
                cpu.emu_start(scan, scan + 4, count=64)
                self.assertEqual(cpu.reg_read(pc), scan + 4)
                self.assertEqual(cpu.reg_read(sp), RETURN)
                self.assertEqual(cpu.mem_read(owned + 45134, 1), b"\1")
            cpu.mem_write(SHARED + 0x50088, b"\0")
            for dirty in (1, 0):
                cpu.mem_write(SHARED + 0x40005, b"\0")
                cpu.reg_write(sp, RETURN)
                cpu.reg_write(arg, stack)
                cpu.emu_start(scan, resume, count=300)
                self.assertEqual(cpu.reg_read(pc), resume)
                self.assertEqual(cpu.reg_read(lr), scan + 4)
                self.assertEqual(cpu.reg_read(sp), RETURN)
                self.assertEqual(cpu.reg_read(arg), stack)
                self.assertEqual(cpu.mem_read(items + 4 * ptr, len(data)), data)
                self.assertEqual(cpu.mem_read(SHARED + 0x40005, 1)[0], dirty)
                self.assertEqual([cpu.mem_read(owned + n, 1)[0] for n in (45134, 2084, 64664, 0, 1)],
                                 [2, 1, 2, 0, 0])
            # The original collection sees the printed ID. Play still swaps.
            for caller, expected in ((raw + 4, 45134), (RETURN, 2084)):
                cpu.reg_write(cti, 45134)
                cpu.reg_write(lr, caller)
                end = 0x16b1d3c if wide else 0x148a370
                cpu.emu_start(end - 4, end, count=64)
                self.assertEqual(cpu.reg_read(pc), end)
                self.assertEqual(cpu.reg_read(dest), expected)

            # Run the actual per-frame update through the original response
            # handler's prologue and epilogue. Stub just the managed containers.
            instance, owned_set = 0x3101000, 0x3102000
            cpu.mem_write(instance + 5 * ptr, owned_set.to_bytes(ptr, "little"))
            cpu.mem_write(0x2d05363 if wide else 0x159a7f8 + 0x1252cbf, b"\1")
            if not wide:
                cpu.mem_write(0x2733208, struct.pack("<I", 0x3103000))
            update, clear, add, displayed = ((0x179810c, 0x1799040, 0xbd4a1c, 0x1793c34) if wide else
                                              (0x15a0060, 0x15a13c8, 0x7d9c04, 0x159aab0))
            this = UC_ARM64_REG_X0 if wide else UC_ARM_REG_R0
            added, marked = [], []

            def container(u, address, size, _):
                self.assertEqual(u.reg_read(this), owned_set if address == add else instance)
                if address == add:
                    value = u.reg_read(UC_ARM64_REG_X1) if wide else (
                        u.reg_read(UC_ARM_REG_R2) | u.reg_read(UC_ARM_REG_R3) << 32)
                    added.append(value)
                elif address == displayed:
                    marked.append(len(added))
                u.reg_write(pc, u.reg_read(lr))

            for target in (clear, add, displayed):
                cpu.hook_add(UC_HOOK_CODE, container, begin=target, end=target)
            for dirty, count in ((1, 2), (0, 2), (1, 4)):
                cpu.mem_write(SHARED + 0x40005, bytes([dirty]))
                cpu.reg_write(this, instance)
                cpu.reg_write(lr, RETURN)
                cpu.emu_start(update, RETURN, count=600000)
                self.assertEqual(cpu.reg_read(pc), RETURN)
                self.assertEqual(cpu.reg_read(sp), RETURN)
                self.assertEqual(cpu.mem_read(instance + 9 * ptr, 4), struct.pack("<I", 2))
                self.assertEqual(cpu.mem_read(SHARED + 0x40005, 2), b"\0\1")
                self.assertEqual(added, [45134 << 48, 64664 << 48] * (count // 2))
                self.assertEqual(marked, [2])

    def test_in_game_swaps(self):
        # Read the signed APK. Use the same loaded game throughout, without
        # reloading a single card table between swap, undo and reset.
        with ZipFile(LOCAL) as apk:
            tables, other = golden_tables(apk)
            self.assertEqual(self.other, other)
            self.assertEqual(self.tables, tables)
            game = runtime(apk)
            arm = apk.read("lib/armeabi-v7a/libil2cpp.so")
        for text in tables.values():
            game.load(text)
        self.assertEqual(game.u.mem_read(SHARED, 2), b"G\0", "Build Golden 1.2 or later first")
        arm32 = self.start_arm32(arm)
        jdk = ROOT / ".cache" / ("java-win" if os.name == "nt" else "java-linux") / "bin"
        with TemporaryDirectory() as tmp:
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "-d", tmp,
                            ROOT / "launcher/Swaps.java", ROOT / "launcher/CardArt.java",
                            ROOT / "tools/TestSwaps.java"], check=True)
            art = ROOT / "input/android/data/com.hasbro.dropmix/files/CardAssets/card_art"
            subprocess.run([jdk / "java", "-cp", tmp, "TestSwaps", LOCAL, art], cwd=tmp, check=True)
            self.check_previews(Path(tmp), art)
            pairs = [("S01 C004", "S02 C018"), ("S01 C014", "S02 C030")]
            sweets_energy = [(f"S01 C{i:03}", f"S02 C{i+15:03}") for i in range(1, 16)]
            # Controller's extra red and blue power-1 cards fill Dapper's
            # yellow and green power-1 slots. All other colors match.
            controller_dapper = [(f"S01 C{i+46:03}", f"S01 C{j+180:03}") for i, j in
                                 enumerate([1, 3, 4, 5, 2, 6, 7, 8, 11, 9, 10, 12, 13, 14, 15])]
            promo = [("P01 C001", "P01 C004")]
            promo_set = [(f"P01 C{i:03}", f"S01 C{i:03}") for i in range(1, 5)]
            ids = list(self.original)
            for name, active in (("stock", []), ("bass", [("S01 C013", "S01 C027")]),
                                 ("paired", pairs), ("reopened", pairs),
                                 ("blocked", pairs), ("alternative", [("S01 C004", "S01 C014")]),
                                 ("set", sweets_energy), ("two_sets", sweets_energy + controller_dapper + promo),
                                 ("set_off", controller_dapper + promo), ("set_undo", sweets_energy + promo),
                                 ("set_reset", []), ("promo_set", promo_set),
                                 ("off", pairs[1:]), ("off_reopened", pairs[1:]),
                                 ("both_off", []), ("on", pairs[:1]),
                                 ("undo", pairs[1:]), ("reset", []), ("full", list(zip(ids[::2], ids[1::2])))):
                with self.subTest(state=name):
                    state = (Path(tmp) / name).read_bytes()
                    game.u.mem_write(SHARED + 2, state[2:])
                    arm32.mem_write(SHARED + 2, state[2:])
                    swaps = dict(active + [(b, a) for a, b in active])
                    for physical, row in self.original.items():
                        target = self.original[swaps.get(physical, physical)]
                        cti = int(row["CTI"])
                        self.assertEqual(game.scan(cti), (target["CID"], target["Source CID"],
                                                          int(target["Power"])), physical)
                        # Raw Bluetooth tags stay intact until the database lookup.
                        self.check_constructors(game, arm32, cti, cti)
                        self.check_arm32(arm32, cti, int(target["CTI"]))
                        for lookup in (0x16B72A0, 0x16B76EC):
                            self.assertEqual(game.call(lookup, game.db, game.ids[target["CID"]]), cti, physical)
                        if name in ("stock", "full") or physical in swaps or row["Series Icon"] == "sweets":
                            for with_guid in (False, True):
                                self.assertEqual(game.physical_scan(cti, with_guid),
                                                 (target["CID"], game.audio[target["Source CID"]],
                                                  int(target["Power"])), (physical, with_guid))
            # MixLink generates 32-bit values, including values with matching low bits.
            for extended in (0, 65536 + 45134, 0xFFFFFFFF):
                self.check_arm32(arm32, extended, extended)
                sentinel = game.string("test-" + str(extended))
                game.tables[game.word(game.db + 0x40)][extended] = sentinel
                self.assertEqual(game.call(0x16B1D18, game.db, extended), sentinel)

    def check_arm32(self, arm, cti, expected):
        # Start at the real CardSlots.SetStackOnlyMode call. Stop once the
        # lookup has copied the CTI for the dictionary, before IL2CPP setup.
        arm.reg_write(UC_ARM_REG_R1, cti)
        arm.reg_write(UC_ARM_REG_SP, RETURN)
        arm.emu_start(0x1C23D8C, 0x148A370, count=100)
        self.assertEqual(arm.reg_read(UC_ARM_REG_PC), 0x148A370)
        self.assertEqual(arm.reg_read(UC_ARM_REG_R9), expected)
        for site in (0x1491934, 0x1491E70):
            arm.reg_write(UC_ARM_REG_R0, expected)
            arm.reg_write(UC_ARM_REG_LR, RETURN)
            arm.emu_start(site, RETURN, count=100)
            self.assertEqual(arm.reg_read(UC_ARM_REG_PC), RETURN)
            self.assertEqual(arm.reg_read(UC_ARM_REG_R0), cti)

    def check_previews(self, tmp, art):
        # Compare each actual thumbnail with UnityPy's independent decoding
        # of the original Texture2D, including FX and both Baffler seasons.
        with ZipFile(LOCAL) as apk:
            level = apk.read("assets/bin/Data/level0.split4")
        pos = level.index(b"CID,Artist,Name,Audio,") - 4
        images = {}
        for _ in range(struct.unpack_from("<I", level, pos - 4)[0]):
            length = struct.unpack_from("<I", level, pos)[0]
            row = next(csv.reader(StringIO(level[pos + 4:pos + 4 + length].decode())))
            images[row[0]] = row[5]
            pos += (length + 7) & ~3
        entries = (tmp / "previews.tsv").read_text(encoding="utf-8").splitlines()
        self.assertEqual({e.split("\t")[0] for e in entries}, set(self.original))
        for icon in {"i_" + row["Series Icon"] for row in self.original.values()}:
            self.assertEqual(sha256((tmp / icon).read_bytes()).digest(), self.symbols[icon], icon)
        for entry in entries:
            card, playlist, image = entry.split("\t")
            row = self.original[card]
            self.assertEqual(playlist.lower().replace(" ", ""), row["Series Icon"])
            self.assertEqual(image, images[row["Source CID"]])
            texture = next(o for o in UnityPy.load(str(art / image)).objects if o.type.name == "Texture2D")
            mip = texture.read().image_data[655360:688128]
            self.assertEqual(sha256((tmp / image).read_bytes()).digest(), sha256(mip).digest(), image)

    def check_constructors(self, game, arm, cti, expected):
        # The boxed and unboxed constructors also decode the scan directly.
        ptr, guid = 0x3100000, (cti << 48) | 0x123456789abc
        for address, offset in ((0x1DB8EC8, 0), (0x1DB8EE0, 16)):
            game.call(address, ptr, guid)
            self.assertEqual(struct.unpack("<I4xQ", game.u.mem_read(ptr + offset, 16)), (expected, guid))
        for address, offset in ((0x1CEBD4C, 0), (0x1CEBD6C, 8)):
            arm.reg_write(UC_ARM_REG_R0, ptr)
            arm.reg_write(UC_ARM_REG_R2, guid & 0xffffffff)
            arm.reg_write(UC_ARM_REG_R3, guid >> 32)
            arm.reg_write(UC_ARM_REG_LR, RETURN)
            arm.emu_start(address, RETURN, count=100)
            self.assertEqual(arm.reg_read(UC_ARM_REG_PC), RETURN)
            self.assertEqual(struct.unpack("<I4xQ", arm.mem_read(ptr + offset, 16)), (expected, guid))

    def start_arm32(self, code):
        self.assertIn(sha256(code).hexdigest(), {
            "06607748432cd30a53dce95709721b0385a11ab98ebc2ff1f534f58167586829",
            "b19437e4e95955ff5a05565e1099d8c088b3d539d40e3046aeb77e47e3a5b0a6",  # Firmware menu and DG revision support
            "72619742124b53eab6bdcd2e25fdd4b22d7f2e3342762a10909d3dd9c2ec66eb",  # Swaps input and Clone Card lights
        })
        u = Uc(UC_ARCH_ARM, UC_MODE_ARM)
        u.mem_map(0x260000, 0x3000000)
        u.mem_write(0x260000, code[0x260000:0x2660000])
        u.reg_write(UC_ARM_REG_SP, RETURN)
        services = {0x784C84: 45134, 0x270254: 0, 0x26FA98: 42, 0x26FA2C: SHARED, 0x270344: 0,
                    0x8DCB88: None}  # the test supplies the dictionary result in r0

        def service(cpu, pc, size, _):
            if pc == 0x26FA98:
                path = b"/data/data/com.hasbro.dropmix/no_backup/scan.map\0"
                self.assertEqual(cpu.mem_read(cpu.reg_read(UC_ARM_REG_R0), len(path)), path)
            if services[pc] is not None:
                cpu.reg_write(UC_ARM_REG_R0, services[pc])
            cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

        for pc in services:
            u.hook_add(UC_HOOK_CODE, service, begin=pc, end=pc)
        u.emu_start(0x149010C, 0x1490110, count=100)
        self.assertEqual(u.reg_read(UC_ARM_REG_R0), 45134)
        self.assertEqual(u.mem_read(SHARED, 2), b"G\0")
        return u


if __name__ == "__main__":
    unittest.main()
