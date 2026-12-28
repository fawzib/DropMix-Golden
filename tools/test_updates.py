"""Optional on-device checks of the Android JSON reader and updater state."""
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from export_release import CERT, ROOT

SERIAL = os.environ.get("GOLDEN_TEST_SERIAL")


@unittest.skipUnless(SERIAL, "Set GOLDEN_TEST_SERIAL to a disposable Android emulator")
class UpdateTest(unittest.TestCase):
    def test_update_controls(self):
        self.assertRegex(SERIAL, r"^emulator-\d+$")

        def adb(*args):
            return subprocess.check_output(["adb", "-s", SERIAL, *args], text=True, timeout=60).strip()

        self.assertEqual(adb("shell", "getprop", "ro.kernel.qemu"), "1")
        jdk = ROOT / ".cache" / ("java-win" if os.name == "nt" else "java-linux") / "bin"
        tag = (ROOT / "VERSION").read_text(encoding="ascii").strip()
        self.assertIsNotNone(re.fullmatch(r"\d+\.\d+(\.\d+)?", tag))
        stubs = ROOT / "vendor/android-stubs.jar"
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            config = folder / "BuildConfig.java"
            config.write_text("package com.hasbro.dropmix.preservation;\n"
                              f'final class BuildConfig {{ static final String RELEASE_TAG = "{tag}"; '
                              f'static final String RELEASE_CERT = "{CERT}"; }}\n', encoding="ascii")
            classes = folder / "classes"
            classes.mkdir()
            subprocess.run([jdk / "javac", "-encoding", "UTF-8", "--release", "8", "-classpath", stubs,
                            "-d", classes, config, *sorted((ROOT / "launcher").glob("*.java")),
                            ROOT / "tools/TestUpdates.java"], check=True)
            jar = folder / "cases.jar"
            subprocess.run([jdk / "jar", "cf", jar, "-C", classes, "."], check=True)
            subprocess.run([jdk / "java", "-Xmx512m", "-cp", ROOT / "vendor/d8.jar",
                            "com.android.tools.r8.D8", "--min-api", "21", "--lib", stubs,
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
