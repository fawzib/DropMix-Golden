"""Regression checks for signing failures. Never access the maintainer's keys."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import export_release


class ReleaseTest(unittest.TestCase):
    def test_other_valid_signer_is_rejected(self):
        # This APK has a valid Android debug signature, but no Golden certificate.
        base = export_release.ROOT / "input/DropMix_1.9.0_dbg-sig.apk"
        with self.assertRaisesRegex(ValueError, "Expected the DropMix Golden release certificate"):
            export_release.verify_signer(base)

    def test_local_build_does_not_create_or_replace_keys(self):
        root = export_release.ROOT
        exe = "java-win/bin/java.exe" if sys.platform == "win32" else "java-linux/bin/java"
        command = [root / ".cache" / exe, root / "builder/Builder.java"]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / ".cache").mkdir()
            keys = folder / "keys"
            missing = subprocess.run([*command, "--local"], cwd=tmp, capture_output=True, text=True)
            self.assertNotEqual(missing.returncode, 0)
            self.assertIn("Restore both original signing files", missing.stderr)
            self.assertFalse(keys.exists())
            keys.mkdir()
            marker = keys / "signing.password"
            marker.write_bytes(b"test marker")
            existing = subprocess.run([*command, "--init-key"], cwd=tmp, capture_output=True, text=True)
            self.assertNotEqual(existing.returncode, 0)
            self.assertIn("Refusing to replace", existing.stderr)
            self.assertEqual(marker.read_bytes(), b"test marker")
            self.assertFalse((keys / "preservation.p12").exists())
            self.assertFalse((folder / "output").exists())


if __name__ == "__main__":
    unittest.main()
