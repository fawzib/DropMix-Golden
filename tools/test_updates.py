"""Launcher layout checks and optional Android updater tests."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from export_release import CERT, ROOT

SERIAL = os.environ.get("GOLDEN_TEST_SERIAL")
JDK = ROOT / ".cache" / ("java-win" if os.name == "nt" else "java-linux") / "bin"
STUBS = ROOT / "vendor/android-stubs.jar"


def compile_launcher(folder, test):
    tag = (ROOT / "VERSION").read_text(encoding="ascii").strip()
    if not re.fullmatch(r"\d+\.\d+(\.\d+)?", tag):
        raise ValueError("Invalid release tag")
    config = folder / "BuildConfig.java"
    config.write_text("package com.hasbro.dropmix.preservation;\n"
                      f'final class BuildConfig {{ static final String RELEASE_TAG = "{tag}"; '
                      f'static final String RELEASE_CERT = "{CERT}"; '
                      'static final String PACK_HASH = "test", CARD_ENTRIES = ""; }\n', encoding="ascii")
    classes = folder / "classes"
    classes.mkdir()
    subprocess.run([JDK / "javac", "-encoding", "UTF-8", "--release", "8", "-classpath", STUBS,
                    "-d", classes, config, *sorted((ROOT / "launcher").glob("*.java")),
                    ROOT / "tools" / test], check=True)
    return classes, tag


class FirmwareTest(unittest.TestCase):
    def test_firmware_screen(self):
        with tempfile.TemporaryDirectory() as tmp:
            classes, _ = compile_launcher(Path(tmp), "TestFirmware.java")
            subprocess.run([JDK / "java", "-cp", f"{classes}{os.pathsep}{STUBS}",
                            "com.hasbro.dropmix.preservation.TestFirmware",
                            ROOT / "firmware/custom/C3410_CSR_DG01_update.img"], check=True)


class LayoutTest(unittest.TestCase):
    def test_phone_and_tablet_sizes(self):
        with tempfile.TemporaryDirectory() as tmp:
            classes, _ = compile_launcher(Path(tmp), "TestLayout.java")
            subprocess.run([JDK / "java", "-cp", f"{classes}{os.pathsep}{STUBS}",
                            "com.hasbro.dropmix.preservation.TestLayout"], check=True)


@unittest.skipUnless(SERIAL, "Set GOLDEN_TEST_SERIAL to a disposable Android emulator")
class UpdateTest(unittest.TestCase):
    def test_update_controls(self):
        self.assertRegex(SERIAL, r"^emulator-\d+$")

        def adb(*args):
            return subprocess.check_output(["adb", "-s", SERIAL, *args], text=True, timeout=60).strip()

        self.assertEqual(adb("shell", "getprop", "ro.kernel.qemu"), "1")
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            classes, tag = compile_launcher(folder, "TestUpdates.java")
            jar = folder / "cases.jar"
            subprocess.run([JDK / "jar", "cf", jar, "-C", classes, "."], check=True)
            subprocess.run([JDK / "java", "-Xmx512m", "-cp", ROOT / "vendor/d8.jar",
                            "com.android.tools.r8.D8", "--min-api", "21", "--lib", STUBS,
                            "--output", folder, jar], check=True)
            # About must ship the installed Golden tag, even when the latest release differs.
            dex = (folder / "classes.dex").read_bytes()
            self.assertIn(f"Version {tag}\0".encode("ascii"), dex)
            self.assertIn(f"https://github.com/fawzib/DropMix-Golden/releases/tag/{tag}\0".encode("ascii"), dex)
            remote = "/data/local/tmp/" + folder.name + ".dex"
            self.assertRegex(remote, r"^/data/local/tmp/tmp[a-z0-9_]+\.dex$")
            try:
                adb("push", str(folder / "classes.dex"), remote)
                adb("shell", "chmod", "444", remote)
                result = adb("shell", f"CLASSPATH={remote}", "app_process", "/",
                             "com.hasbro.dropmix.preservation.TestUpdates")
                self.assertIn("Update tests passed", result)
            finally:
                adb("shell", "rm", "-f", remote)


if __name__ == "__main__":
    unittest.main()
