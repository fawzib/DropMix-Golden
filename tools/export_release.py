"""Export only public ZIP/signature metadata from a verified Golden release."""
import hashlib
import struct
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "builder"
CERT = "351533df78c5c88abe4ee5d0ceba0eeb6d67ed827d9e6b82d40fbb5fc9645ef7"
PACK = "assets/dropmix.pack"


def export(apk):
    exe = "java-win/bin/java.exe" if sys.platform == "win32" else "java-linux/bin/java"
    report = subprocess.check_output([
        ROOT / ".cache" / exe, "-jar", ROOT / "vendor/apksigner.jar",
        "verify", "--verbose", "--print-certs", apk
    ], text=True).splitlines()
    if "Number of signers: 1" not in report or f"Signer #1 certificate SHA-256 digest: {CERT}" not in report:
        raise ValueError("Expected the DropMix Golden release certificate")

    with apk.open("rb") as f, ZipFile(f) as z:
        pack = z.getinfo(PACK)
        if pack.compress_type != ZIP_STORED or pack.flag_bits & 8:
            raise ValueError("Expected a stored content pack with a known size")
        if z.namelist()[-4:] != [PACK, "META-INF/PRESERVA.SF", "META-INF/PRESERVA.RSA", "META-INF/MANIFEST.MF"]:
            raise ValueError("Unexpected entries after the content pack")
        # Only the local header has the correct length for the alignment field.
        f.seek(pack.header_offset + 26)
        name_len, extra_len = struct.unpack("<HH", f.read(4))
        if f.read(name_len) != PACK.encode("ascii"):
            raise ValueError("Content pack header mismatch")
        f.seek(extra_len + pack.file_size, 1)
        if not 0 < apk.stat().st_size - f.tell() < 1024 * 1024:
            raise ValueError("Unexpected release metadata size")
        tail = f.read()
    with apk.open("rb") as f:
        digest = hashlib.file_digest(f, "sha256").hexdigest()
    (BUILD / "release-tail.bin").write_bytes(tail)
    (BUILD / "release.sha256").write_text(f"{digest}  DropMix-Golden.apk\n", encoding="ascii", newline="\n")
    print(f"Exported {len(tail)} public bytes for APK SHA-256 {digest}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python tools/export_release.py path/to/DropMix-Golden.apk")
    export(Path(sys.argv[1]))
