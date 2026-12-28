"""Checks that require neither the game nor network access."""
import hashlib
import io
import struct
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import content
import patches


class BuilderTests(unittest.TestCase):
    def test_input_guard(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            with self.assertRaisesRegex(ValueError, "Missing"):
                content.check_inputs(folder)
            for name in content.INPUTS:
                (folder / name).write_bytes(b"other build")
            with self.assertRaisesRegex(ValueError, "Unsupported"):
                content.check_inputs(folder)
            with mock.patch.object(content, "INPUTS", {"android.7z": hashlib.sha256(b"other build").hexdigest()}):
                self.assertEqual(content.check_inputs(folder), [folder / "android.7z"])

    def test_payload_record_matches_java_reader(self):
        out = io.BytesIO()
        content.entry(out, "dir/item", b"xyz")
        self.assertEqual(out.getvalue(), b"\x00\x08dir/item" +
                         struct.pack(">II", 3, zlib.crc32(b"xyz")) + b"xyz")

    def test_bad_record(self):
        for name in ("../bad", "/absolute", r"dir\bad", "D:/bad", "a\0b", ""):
            with self.subTest(name=name), self.assertRaises(ValueError):
                content.entry(io.BytesIO(), name, b"abc")

    def test_binary_edit_requires_exact_match(self):
        buf = bytearray.fromhex("aabbccdd")
        patches.replace_bytes(buf, 1, "bbcc", "1234")
        self.assertEqual(buf.hex(), "aa1234dd")
        with self.assertRaises(ValueError):
            patches.replace_bytes(buf, 1, "bbcc", "1234")

    def test_ambiguous_patch_is_rejected(self):
        for source in ("nothing", "dup dup"):
            with self.assertRaises(ValueError):
                patches.replace_once(source, "dup", "replacement")

    def test_deep_links_stay_on_original_activity(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "manifest.xml"
            path.write_text(f"""<manifest xmlns:android="{patches.NS}" package="{patches.PACKAGE}">
                <uses-permission android:name="android.permission.READ_PHONE_STATE"/>
                <uses-permission android:name="android.permission.BLUETOOTH"/>
                <application><activity android:name="{patches.ACTIVITY}" android:configChanges="orientation">
                <intent-filter><action android:name="android.intent.action.MAIN"/></intent-filter>
                <intent-filter><action android:name="android.intent.action.VIEW"/></intent-filter>
                </activity></application></manifest>""", encoding="utf-8")
            patches.patch_manifest(path)
            root = patches.ET.parse(path)
            name = patches.attr("name")
            self.assertEqual([p.get(name) for p in root.findall("uses-permission")],
                             ["android.permission.BLUETOOTH"])
            activities = {a.get(name): a.find("intent-filter/action").get(name)
                          for a in root.findall("application/activity")}
            self.assertEqual(activities, {patches.LAUNCHER: "android.intent.action.MAIN",
                                         patches.ACTIVITY: "android.intent.action.VIEW"})


if __name__ == "__main__":
    unittest.main()
