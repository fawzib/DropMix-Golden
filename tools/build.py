"""Build DropMix locally. All decoded game files live in a temporary directory."""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

from content import PACK, check_inputs, make_pack, verify_apk
from patches import bridge_code, patch_fonts, patch_java, patch_manifest, patch_native
from toolchain import Android, CACHE, ROOT, WIN, run, sha256, unpacker


def smoke_test(android, dex):
    """Exercise both SDKs, Apktool and signing without any game files or permanent key."""
    import UnityPy
    print("UnityPy", UnityPy.__version__)
    program = unpacker(android.work)[0]
    run(program, "--version" if WIN else "i", stdout=subprocess.DEVNULL)
    bridge_code(android.bridge)
    work = android.work
    manifest = work / "AndroidManifest.xml"
    manifest.write_text(
        '<manifest xmlns:android="http://schemas.android.com/apk/res/android" '
        'package="org.example.smoke" android:versionCode="1">'
        '<uses-sdk android:minSdkVersion="21" android:targetSdkVersion="28"/>'
        '<application android:label="@string/title" /></manifest>', encoding="utf-8")
    values = work / "res" / "values"
    values.mkdir(parents=True)
    (values / "strings.xml").write_text(
        '<resources><string name="title">Smoke</string></resources>', encoding="utf-8")
    resources = work / "compiled.zip"
    run(android.aapt, "compile", "--dir", work / "res", "-o", resources)
    sample = work / "test.apk"
    run(android.aapt, "link", "-I", android.jar, "-o", sample, "--manifest", manifest, resources)
    with zipfile.ZipFile(sample, "a") as z:
        z.write(dex, "classes.dex")
    rebuilt = rebuild(android, sample)
    android.sign(rebuilt, work / "temporary-key")
    print("Tool check passed. No game files used.")


def rebuild(android, source, launcher=None):
    work = android.work
    game = work / "game"
    framework = work / "framework"
    tool = [android.java, "-Xmx1536m", "-jar", android.apktool]
    run(*tool, "d", "-p", framework, "-o", game, source)
    if launcher:
        print("Applying DropMix and Unity compatibility changes...")
        patch_manifest(game / "AndroidManifest.xml")
        patch_java(game, android.bridge)
        patch_native(game / "lib/arm64-v8a")
        patch_fonts(game / "assets/bin/Data")
        shutil.copyfile(launcher, game / "classes2.dex")
    rebuilt = work / "base.apk"
    run(*tool, "b", "-p", framework, "-o", rebuilt, game)
    return rebuilt


def build(android, apk, archive, dex):
    pack = make_pack(archive, android.work)
    base = rebuild(android, apk, dex)
    with zipfile.ZipFile(base, "a") as z:
        z.write(pack, PACK, compress_type=zipfile.ZIP_STORED)
    print("Aligning, signing and checking the APK...")
    signed = android.sign(base, ROOT / "keys")
    verify_apk(signed)
    output = ROOT / "output" / "DropMix-Golden.apk"
    output.parent.mkdir(exist_ok=True)
    signed.replace(output)
    print(f"\nReady: {output}\nSHA-256: {sha256(output)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / "input", help="Folder with both original files")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-tools", action="store_true", help="Build a disposable test package")
    mode.add_argument("--check-inputs", action="store_true", help="Check the original files and stop")
    args = parser.parse_args()
    os.umask(0o077)
    if not args.check_tools:
        print("Checking the two local DropMix files...")
        apk, archive = check_inputs(args.input.resolve())
        if args.check_inputs:
            print("Both files match DropMix 1.9.0 (21).")
            return
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE.parent, prefix="build-") as tmp:
        android = Android(Path(tmp))
        print("Compiling the first-launch installer...")
        dex = android.compile_launcher()
        if args.check_tools:
            smoke_test(android, dex)
        else:
            build(android, apk, archive, dex)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        sys.exit(f"\nBuild stopped: {exc}")
