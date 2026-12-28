"""Only the two known local inputs are accepted. Never follow arbitrary archive paths."""
import hashlib
import struct
import zipfile
import zlib
from pathlib import PureWindowsPath

from patches import PACKAGE
from toolchain import unpacker, run, sha256

APK_NAME = "DropMix_1.9.0_dbg-sig.apk"
INPUTS = {
    APK_NAME: "28581557a6840c7f09770bab5d13b7c88326be7b0c7b7f22b4568e87e037eb5c",
    "android.7z": "2ad3394a37a3a381d3b8a4f1133d0a31cfbe4be3cfe7b4fd528d879658b5092f",
}
MAIN = f"main.21.{PACKAGE}.obb"
PACK = "assets/dropmix.pack"
PACK_SHA = "c285d280456f9f45835bf2cdeee09916f4b7c60940eb7b1713720ee12d0568ac"


def check_inputs(folder):
    files = [folder / name for name in INPUTS]
    missing = [p.name for p in files if not p.is_file()]
    if missing:
        raise ValueError(f"Missing in {folder}: {', '.join(missing)}. See input/README.md.")
    for path in files:
        actual = sha256(path)
        if actual != INPUTS[path.name]:
            raise ValueError(f"Unsupported {path.name}. Expected SHA-256 {INPUTS[path.name]}, got {actual}.")
    return files


def entry(out, name, data):
    if (not name.isascii() or ".." in name or "\\" in name or ":" in name
            or name.startswith("/") or "\0" in name or not name or not data):
        raise ValueError("Invalid local content entry.")
    out.write(struct.pack(">H", len(name)))
    out.write(name.encode("ascii"))
    out.write(struct.pack(">II", len(data), zlib.crc32(data)))
    out.write(data)


def make_pack(archive, work):
    extracted = work / "content"
    extracted.mkdir()
    obb = extracted / "android/obb" / PACKAGE / MAIN
    cards = extracted / "android/data" / PACKAGE / "files/CardAssets"
    print("Extracting android.7z...")
    run(*unpacker(work), archive, cwd=extracted)
    # Use the same case-insensitive component order as the reference Windows build.
    entries = sorted((p for p in cards.rglob("*") if p.is_file()),
                     key=lambda p: PureWindowsPath(p.relative_to(cards).as_posix()))
    if len(entries) != 9937 or obb.stat().st_size != 132034776:
        raise ValueError("Expansion or card library is incomplete.")
    with zipfile.ZipFile(obb) as z:
        if z.testzip() is not None:
            raise ValueError("Expansion file failed its integrity check.")
    pack = work / "content.pack"
    with pack.open("wb") as out:
        out.write(struct.pack(">I", 1 + len(entries)))
        entry(out, MAIN, obb.read_bytes())
        for p in entries:
            entry(out, p.relative_to(cards).as_posix(), p.read_bytes())
    if sha256(pack) != PACK_SHA:
        raise ValueError("Packed content does not match the verified reference.")
    print("Verified expansion and 9,937 card files.")
    return pack


def verify_apk(path):
    with zipfile.ZipFile(path) as apk:
        names = apk.namelist()
        if len(names) != len(set(names)) or not {"classes.dex", "classes2.dex", PACK}.issubset(names):
            raise ValueError("Missing or duplicate APK entries.")
        if apk.getinfo(PACK).compress_type != zipfile.ZIP_STORED:
            raise ValueError("Content must be stored uncompressed.")
        with apk.open(PACK) as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != PACK_SHA:
                raise ValueError("Content verification failed after signing.")
