"""Maintainers only. Export a reviewed Golden APK's changes, never its key or content pack."""
from hashlib import sha256
from pathlib import Path, PureWindowsPath
from sys import argv
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from patches import patch_native
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "builder"
APK = ROOT / "input/DropMix_1.9.0_dbg-sig.apk"
CARDS = ROOT / "input/android/data/com.hasbro.dropmix/files/CardAssets"
NATIVE = ("lib/arm64-v8a/libunity.so", "lib/arm64-v8a/libfmod.so",
          "lib/arm64-v8a/libil2cpp.so", "lib/armeabi-v7a/libil2cpp.so")
EXPECTED = "28581557a6840c7f09770bab5d13b7c88326be7b0c7b7f22b4568e87e037eb5c"


def export(reference):
    if sha256(APK.read_bytes()).hexdigest() != EXPECTED:
        raise ValueError("Expected the original version 21 APK")
    cards = sorted((p.relative_to(CARDS).as_posix() for p in CARDS.rglob("*") if p.is_file()),
                   key=PureWindowsPath)
    if len(cards) != 9937:
        raise ValueError("Incomplete CardAssets tree")
    layout = []
    with TemporaryDirectory() as tmp, ZipFile(APK) as base, ZipFile(reference) as golden, \
            ZipFile(BUILD / "patch.zip", "w") as patch:
        for name in NATIVE:
            base.extract(name, tmp)
        patch_native(Path(tmp) / "lib")
        for entry in golden.infolist():
            name = entry.filename
            if name.startswith("META-INF/"):
                continue
            if name == "assets/dropmix.pack":
                if entry.compress_type != 0:
                    raise ValueError("Pack should be stored")
                continue
            data = golden.read(name)
            if name == "classes2.dex":
                source = "launcher"
            elif name in ("assets/firmware/custom.img", "assets/firmware/custom.sha256"):
                # Keep the generated board image out of the tracked compatibility patch.
                source = "firmware"
            elif name in NATIVE:
                if (Path(tmp) / name).read_bytes() != data:
                    raise ValueError("Native patch mismatch")
                source = "native"
            elif name in base.NameToInfo and base.read(name) == data:
                source = "base"
            else:
                source = "patch"
                patch.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
            digest = "firmware.sha256" if source == "firmware" else sha256(data).hexdigest()
            layout.append(f"{source}\t{entry.compress_type}\t{digest}\t{name}\n")
    (BUILD / "layout.tsv").write_text("".join(layout), encoding="utf-8", newline="\n")
    (BUILD / "cards.txt").write_text("\n".join(cards) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    if len(argv) != 2:
        raise SystemExit("Usage: python tools/make_patch.py path/to/reviewed.apk")
    export(argv[1])
