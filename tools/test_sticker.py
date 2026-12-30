"""Catalog and simulated Classic, Type 2 and Type 5 checks. No device or signing required."""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

from test_updates import JDK, ROOT, compile_launcher
from board_writer_sim import check_frames, check_writer


def check_restart(adapter, vectors):
    # The host restarts the unchanged executable. The simulated reader remains
    # fatal on both runs, so an accidental retry also kills the second run.
    app = [adapter, vectors, "F"]
    for events, code, replies in [("?nu", 73, ["idle"]), ("?d?u", 0, ["idle", "idle", "NFC stopped"])]:
        result = subprocess.run(app, input=events, stdout=subprocess.PIPE, text=True, timeout=10)
        if result.returncode != code or result.stdout.splitlines() != replies:
            raise AssertionError((events, result.returncode, result.stdout))
    print("Same executable after simulated reader failure and host restart reached handoff without NFC.", flush=True)


class StickerTest(unittest.TestCase):
    def test_no_device_nfc(self):
        # Apply the generated manifest edits exactly as consumed by Builder.
        with zipfile.ZipFile(ROOT / "builder/patch.zip") as patch:
            xml = bytearray(patch.read("AndroidManifest.xml"))
        lines = (ROOT / "builder/board.tsv").read_text(encoding="ascii").splitlines()
        name, digest = lines[1].split("\t")
        self.assertEqual(name, "AndroidManifest.xml")
        for row in lines[2:]:
            parts = row.split("\t")
            if len(parts) != 3:
                break
            pos = int(parts[0], 16)
            old = bytes.fromhex(parts[1].replace("-", ""))
            self.assertEqual(xml[pos:pos+len(old)], old)
            xml[pos:pos+len(old)] = bytes.fromhex(parts[2])
        self.assertEqual(hashlib.sha256(xml).hexdigest(), digest)
        self.assertEqual(struct.unpack_from("<I", xml, 4)[0], len(xml))
        _, count, _, flags, base = struct.unpack_from("<5I", xml, 12)
        self.assertEqual(flags, 0)
        strings = []
        for pos in struct.unpack_from(f"<{count}I", xml, 36):
            p = 8 + base + pos
            size = struct.unpack_from("<H", xml, p)[0]
            strings.append(xml[p+2:p+2+2*size].decode("utf-16le"))
        self.assertNotIn("android.permission.NFC", strings)
        self.assertNotIn("android.hardware.nfc", strings)

    def test_board_writer(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            classes, _ = compile_launcher(folder, "TestSticker.java")
            for compiled in classes.rglob("*.class"):
                self.assertNotIn(b"android/nfc/", compiled.read_bytes(), compiled.name)
            vectors = folder / "cards.bin"
            subprocess.run([JDK / "java", "-cp", classes,
                            "com.hasbro.dropmix.preservation.TestSticker",
                            ROOT / "builder/patch.zip", ROOT / "input/DropMix_1.9.0_dbg-sig.apk",
                            vectors], check=True)
            self.assertEqual(vectors.stat().st_size, 440 * 318)
            compiler = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
            if compiler:
                command = [compiler]
            elif shutil.which("zig"):
                command = ["zig", "cc"]
            elif os.environ.get("GOLDEN_TEST_ZIG") == "1":
                command = ["uv", "run", "--with", "ziglang==0.13.0", "python", "-m", "ziglang", "cc"]
            else:
                self.skipTest("Android passed. Set GOLDEN_TEST_ZIG=1 or install a C compiler for board simulation.")
            exe = folder / ("board.exe" if os.name == "nt" else "board")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror",
                                     ROOT / "firmware/golden.c", ROOT / "tools/test_golden.c",
                                     "-o", exe], check=True)
            subprocess.run([exe, vectors], check=True, timeout=30)
            probe = ROOT / "firmware/probe"
            firmware = [ROOT / "firmware/golden.c", ROOT / "firmware/board.c",
                        ROOT / "firmware/slrc610.c", probe / "inventory.c", probe / "classic_probe.c"]
            game = folder / ("game_report.exe" if os.name == "nt" else "game_report")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      ROOT / "tools/test_game_report.c", "-o", game], check=True)
            records = folder / "game.bin"
            subprocess.run([game, vectors, records], check=True, timeout=60)
            self.assertEqual(records.stat().st_size, 440 * (2 + 5 * 4 * 39))
            check_frames(command, folder, firmware, vectors, records, JDK / "java", JDK / "javac")
            if os.environ.get("GOLDEN_REPLAY_OUT"):
                from pr03_play import save_inputs
                save_inputs(Path(os.environ["GOLDEN_REPLAY_OUT"]), vectors, records)
            if os.environ.get("GOLDEN_GAME_APK"):
                from pr03_play import game_replay
                from pr03_bus import check_peripheral
                from pr03_antenna import check_antenna
                from pr03_update import check_update
                from pr03_recovery import check_connection
                from pr03_button import check_stock
                check_stock(Path(os.environ["GOLDEN_GAME_APK"]))
                check_connection(Path(os.environ["GOLDEN_GAME_APK"]))
                check_update(Path(os.environ["GOLDEN_GAME_APK"]))
                check_antenna(Path(os.environ["GOLDEN_GAME_APK"]), folder / "reader-cycle.bin")
                check_peripheral(Path(os.environ["GOLDEN_GAME_APK"]), folder / "register-pairs.bin",
                                 folder / "reader-cycle.bin")
                replay = game_replay(Path(os.environ["GOLDEN_GAME_APK"]), folder / "decoded.bin", records)
                records = folder / "pr03-outputs.bin"
                records.write_bytes(replay)
                for suite in ("test_discovery.py", "test_update_reconnect.py", "test_update_image.py"):
                    subprocess.run([sys.executable, "-B", probe / suite,
                                    ROOT / "input/DropMix_1.9.0_dbg-sig.apk",
                                    Path(os.environ["GOLDEN_GAME_APK"]).resolve(strict=True)],
                                   check=True, timeout=180)
                subprocess.run([sys.executable, "-B", ROOT / "tools/test_game_app.py", records,
                                ROOT / "input/DropMix_1.9.0_dbg-sig.apk",
                                Path(os.environ["GOLDEN_GAME_APK"]).resolve(strict=True)],
                               check=True, timeout=600)
            peer = folder / ("writer_link.exe" if os.name == "nt" else "writer_link")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      "-I", ROOT / "tools/csr_mock", ROOT / "firmware/csr_writer.c",
                                      ROOT / "firmware/csr_boot.c", ROOT / "firmware/csr_runtime.c",
                                      ROOT / "tools/test_writer_link.c",
                                      "-o", peer], check=True)
            check_writer(peer, JDK / "java", JDK / "javac")
            # Optional cross-check against a local CSR101x application include
            # directory. Use the host compiler, no SDK tools or binary libraries.
            if os.environ.get("GOLDEN_CSR_INCLUDE"):
                headers = Path(os.environ["GOLDEN_CSR_INCLUDE"]).resolve(strict=True)
                for name in ("gatt.h", "bt_event_types.h", "types.h", "att_prim.h", "panic.h",
                             "fault.h", "timer.h", "time.h"):
                    self.assertTrue((headers / name).is_file(), name)
                subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                          "-isystem", headers, ROOT / "firmware/csr_writer.c",
                                          ROOT / "firmware/csr_boot.c", ROOT / "firmware/csr_runtime.c",
                                          ROOT / "tools/test_writer_link.c",
                                          "-o", peer], check=True)
                check_writer(peer, JDK / "java", JDK / "javac")
            adapter = folder / ("adapter.exe" if os.name == "nt" else "adapter")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror",
                                     *firmware, ROOT / "tools/test_board.c", "-o", adapter], check=True)
            for mode in ("N", "R", "C", "M", "V", "A"):
                subprocess.run([adapter, vectors, mode], check=True, timeout=30)
            cuts = "B0123456KECSRLWTV"
            for cut in cuts:
                subprocess.run([adapter, vectors, "U"+cut], check=True, timeout=10)
            print(f"NFC stopped cleanly in {len(cuts)} update handoff scenarios.", flush=True)
            check_restart(adapter, vectors)
            slrc = folder / ("slrc610.exe" if os.name == "nt" else "slrc610")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      ROOT / "tools/test_slrc610.c", "-o", slrc], check=True)
            # A single-letter case includes a handoff inside write number 1.
            for mode in "N V M NP VP MP VR MR VS V2 V3 V4 M2 M3 M4 M5 M6 M7".split():
                subprocess.run([slrc, vectors, mode], check=True, timeout=30)
            print("SLRC610 host stopped safely in 18 update handoffs.", flush=True)
            native = folder / ("type5.exe" if os.name == "nt" else "type5")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      ROOT / "tools/test_type5.c", "-o", native], check=True)
            subprocess.run([native, vectors], check=True, timeout=30)
            for point in range(1,18):
                subprocess.run([native, vectors, str(point)], check=True, timeout=10)
            print("Direct Type 5 stopped in 17 update handoffs.", flush=True)
            subprocess.run([native, vectors, "staged"], check=True, timeout=10)
            pio = folder / ("pio.exe" if os.name == "nt" else "pio")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      "-DGOLDEN_TEST_PIO", "-I", ROOT / "tools/csr_mock",
                                      ROOT / "firmware/csr_pio.c", ROOT / "tools/test_type5.c",
                                      "-o", pio], check=True)
            for point in range(64):
                subprocess.run([pio, "pio", str(point)], check=True, timeout=10)
            print("58 PIO faults stopped all later transfers including bus loss on a write.", flush=True)
            reader = folder / ("reader.exe" if os.name == "nt" else "reader")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      ROOT / "tools/test_reader.c", "-o", reader], check=True)
            subprocess.run([reader, vectors], check=True, timeout=30)
            for point in range(1,60):
                subprocess.run([reader, vectors, str(point)], check=True, timeout=10)
            print("SLRC610 stopped at every single-read transfer and before a staged write.", flush=True)
            reports = folder / "reports.bin"
            inventory = folder / ("inventory.exe" if os.name == "nt" else "inventory")
            subprocess.run(command + ["-std=c11", "-Wall", "-Wextra", "-Werror", *firmware,
                                      probe / "test_inventory.c", "-o", inventory], check=True)
            subprocess.run([inventory, reports], check=True, timeout=10)
            subprocess.run([JDK / "javac", "-encoding", "UTF-8", "--release", "8",
                            "-cp", classes, "-d", classes, ROOT / "tools/TestBoardReport.java"], check=True)
            subprocess.run([JDK / "java", "-cp", classes,
                            "com.hasbro.dropmix.preservation.TestBoardReport", reports], check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
