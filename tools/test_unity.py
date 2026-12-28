"""Optional ARM64 regression tests for the version 21 Unity allocator (Unicorn 2)."""
import random
import struct
import unittest
from hashlib import sha256
from zipfile import ZipFile

from unicorn import (Uc, UcError, UC_ARCH_ARM64, UC_MODE_ARM, UC_HOOK_CODE,
                     UC_ERR_EXCEPTION, UC_ERR_READ_UNMAPPED)
from unicorn.arm64_const import (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2,
                                 UC_ARM64_REG_LR, UC_ARM64_REG_PC, UC_ARM64_REG_SP)

from make_patch import APK, BUILD
from patches import patch_unity

LIB = "lib/arm64-v8a/libunity.so"
POOL = 0xDB1670
CURSOR = 0xD660B0
RETURN = 0x3000000
CONSTRUCT, CONTAINS, INSERT, REMOVE = 0x16D540, 0x16D940, 0x16DA5C, 0x16DD08


class UnityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with ZipFile(APK) as apk:
            cls.original = apk.read(LIB)
        cls.patched = bytearray(cls.original)
        patch_unity(cls.patched)
        rows = (BUILD / "layout.tsv").read_text(encoding="utf-8").splitlines()
        expected, = (s.split("\t")[2] for s in rows if s.endswith("\t" + LIB))
        if sha256(cls.patched).hexdigest() != expected:
            raise ValueError("Unity patch differs from the APK layout")

    def start(self, code):
        # Run the real constructor, table walks and cleanup. Stub only external
        # services and unrelated allocators. Keep the stack and heap separate.
        self.cpu = u = Uc(UC_ARCH_ARM64, UC_MODE_ARM)
        u.mem_map(0x160000, 0x10000)
        u.mem_write(0x160000, bytes(code[0x160000:0x170000]))
        u.mem_map(0xD60000, 0x60000)
        u.mem_map(0xB33000, 4096)
        u.mem_map(RETURN - 0x3000, 0x4000)
        self.heap = 0x1000000
        u.mem_map(self.heap, 0x200000)
        u.mem_write(CURSOR, struct.pack("<Q", POOL))
        u.mem_write(0xD612B8, struct.pack("<Q", 0xD62000))  # stack guard
        u.mem_write(POOL, b"\x7e" * 0x3AF8)
        self.live, self.fatals, self.objects = {}, [], []
        for page in (0x87000, 0x545000, 0x3F3000, 0xA1000, 0x56D000):
            u.mem_map(page, 4096)
        for pc in (0x87E90, 0x87EB0, 0x87E40, 0x3F3F94, 0x545CFC, 0x545D0C, 0x545D14,
                   0xA1030, 0x56D0AC, 0x16E320, 0x16C69C, 0x16D058, CONSTRUCT):
            u.hook_add(UC_HOOK_CODE, self.service, begin=pc, end=pc)
        self.call(0x16A794, 0)  # Memory manager and fallback allocator
        self.call(0x16B4D8, POOL)  # Normal startup, no debug allocator
        self.obj = self.objects[0]

    def word(self, address):
        return struct.unpack("<Q", self.cpu.mem_read(address, 8))[0]

    def service(self, u, pc, size, context):
        a, b, c = (u.reg_read(r) for r in (UC_ARM64_REG_X0, UC_ARM64_REG_X1, UC_ARM64_REG_X2))
        if pc == CONSTRUCT:
            self.objects.append(a)
            return  # Execute the constructor
        if pc == 0x87E90:  # malloc
            u.reg_write(UC_ARM64_REG_X0, self.heap)
            self.live[self.heap] = a
            self.heap += (a + 15) & ~15
        elif pc == 0x87EB0:
            self.live.pop(a)
        elif pc == 0x87E40:
            u.mem_write(a, bytes([b]) * c)
        elif pc == 0x3F3F94:
            self.fatals.append(u.reg_read(UC_ARM64_REG_LR))
        elif pc == 0x56D0AC:
            u.reg_write(UC_ARM64_REG_X0, 0)
        elif pc == 0x545CFC and u.reg_read(UC_ARM64_REG_LR) == 0x16D5C4:
            # Other startup objects also call this mutex initializer.
            self.assertEqual(a, self.objects[-1] + 0x88)
        elif pc in (0x545D0C, 0x545D14):
            self.assertEqual(a, self.expected_lock)
        u.reg_write(UC_ARM64_REG_PC, u.reg_read(UC_ARM64_REG_LR))

    def call(self, function, obj, pointer=0):
        u = self.cpu
        self.expected_lock = obj + 0x88
        u.reg_write(UC_ARM64_REG_SP, RETURN - 16)
        u.reg_write(UC_ARM64_REG_LR, RETURN)
        u.reg_write(UC_ARM64_REG_X0, obj)
        u.reg_write(UC_ARM64_REG_X1, pointer)
        u.emu_start(function, RETURN, count=20000)
        self.assertEqual(u.reg_read(UC_ARM64_REG_PC), RETURN)
        return u.reg_read(UC_ARM64_REG_X0)

    def test_startup_pool(self):
        self.start(self.patched)
        self.assertEqual([p - POOL for p in self.objects], [0x2860, 0x2B60, 0x2D20, 0x2EE0])
        for p in self.objects:
            self.assertEqual(self.cpu.mem_read(p + 0xC0, 256), bytes(256))
        self.assertEqual(self.word(CURSOR), POOL + 0x34E0)
        self.assertEqual(self.cpu.mem_read(POOL + 0x34E0, 0x618), b"\x7e" * 0x618)

    def test_sixth_region(self):
        # Golden 1.0 replaced two branches taken only after a free slot was found.
        old = bytearray(self.original)
        for pc in (0x16DAE8, 0x16DD8C):
            old[pc:pc + 4] = bytes.fromhex("0d000014")
        for version, code in (("original", self.original), ("1.0", old), ("expanded", self.patched)):
            with self.subTest(version=version):
                self.start(code)
                for high in range(0x7319, 0x731E):
                    self.call(INSERT, self.obj, (high << 32) | 0xF181AFE0)
                # In the failing trace, index -1 read the accounting field as a pointer.
                self.cpu.mem_write(self.obj + 0x30, struct.pack("<Q", 0x439140))
                if version == "expanded":
                    self.call(INSERT, self.obj, 0x7318F181AFE0)
                    self.assertTrue(self.call(CONTAINS, self.obj, 0x7318F181AFE0))
                    self.assertFalse(self.call(CONTAINS, self.obj, 0xF181AFE0))
                    self.assertFalse(self.fatals)
                else:
                    with self.assertRaises(UcError) as failure:
                        self.call(INSERT, self.obj, 0x7318F181AFE0)
                    self.assertEqual(failure.exception.errno, UC_ERR_READ_UNMAPPED)
                    self.assertEqual(self.fatals, [0x16DB18])
                    self.assertEqual(self.cpu.reg_read(UC_ARM64_REG_PC), 0x16DB70)

    def test_independent_regions_and_reuse(self):
        self.start(self.patched)
        rng = random.Random(21)
        # Include identical low words, neighboring bits and disjoint tree nodes.
        for _ in range(10):
            keys = [0, 0x7318] + rng.sample(range(0x10000, 1 << 32), 14)
            addresses = [(k << 32) | low for k in keys for low in
                         (0x100, 0xA900, 0xF181AFE0, 0xF181AFD0, 0xF181AAE0, 0xF141AFE0, 0xFFFFFFF0)]
            rng.shuffle(addresses)
            for p in addresses:
                self.assertFalse(self.call(CONTAINS, self.obj, p))
                self.assertTrue(self.call(INSERT, self.obj, p))
            self.assertTrue(all(self.call(CONTAINS, self.obj, p) for p in addresses))
            self.assertFalse(self.call(CONTAINS, self.obj, 0x7319F181AFE0))
            rng.shuffle(addresses)
            for p in addresses:
                self.assertTrue(self.call(CONTAINS, self.obj, p))
                self.assertTrue(self.call(REMOVE, self.obj, p))
                self.assertFalse(self.call(CONTAINS, self.obj, p))
            self.assertFalse(self.live)
            self.assertFalse(self.fatals)
            self.assertEqual(self.word(self.obj + 0x30), 0)

    def test_all_four_allocators(self):
        # Enter through the synchronized registration and release routines.
        self.start(self.patched)
        p = 0x7318F181AFE0
        self.cpu.mem_map(p & ~4095, 4096)
        self.cpu.mem_write(p - 8, struct.pack("<Q", 64 << 1))
        for obj in self.objects:
            self.assertFalse(self.call(CONTAINS, obj, p))
            self.call(0x16D698, obj, p)
            self.assertEqual(self.word(obj + 0x18), 64)
        for obj in reversed(self.objects):
            self.assertTrue(self.call(CONTAINS, obj, p))
            self.call(0x16D880, obj, p)
            self.assertFalse(self.call(CONTAINS, obj, p))
            for offset in (0x18, 0x20, 0x30):
                self.assertEqual(self.word(obj + offset), 0)
        self.assertFalse(self.live)
        self.assertFalse(self.fatals)

    def test_exhaustion_stops_before_invalid_index(self):
        self.start(self.patched)
        for high in range(1, 16):
            self.call(INSERT, self.obj, high << 32)
        for action, stop in ((INSERT, 0x16DB18), (REMOVE, 0x16DDBC)):
            with self.assertRaises(UcError) as failure:
                self.call(action, self.obj, 16 << 32)
            self.assertEqual(failure.exception.errno, UC_ERR_EXCEPTION)
            self.assertEqual(self.fatals.pop(), stop)
            self.assertEqual(self.cpu.reg_read(UC_ARM64_REG_PC), stop)


if __name__ == "__main__":
    unittest.main()
