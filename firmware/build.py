# /// script
# requires-python = "==3.14.6"
# dependencies = ["pycparser==3.0", "unicorn==2.1.4"]
# ///
"""Run the original PR03 drivers with their locked paths in a temporary tree."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
BASE = Path("firmware/baselines/PR03")
CUSTOM = HERE / "custom"
sys.path.insert(0, str(ROOT / "tools"))
import pr03_pipeline as pipeline


def copy(src, dest):
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)


def stage(root, mode):
    lock = pipeline.read_lock()
    code = pipeline.code_files(lock)
    paths = {Path(rel).name: Path(rel) for rel in code}
    stock = HERE / "stock_c"
    actual = {f.relative_to(stock).as_posix() for f in stock.rglob("*")
              if f.suffix.lower() in (".c", ".h")}
    if actual != paths.keys() or len(paths) != len(code):
        raise ValueError("Missing, extra or ambiguous PR03 source in firmware/stock_c")
    for rel in (*lock["sources"], *lock["pipeline"]):
        src = ROOT / rel
        if src.suffix in (".c", ".h"):
            src = stock / src.name
        copy(src, root / rel)
    for name in ("build.lock.json", "build.lock.sha256", pipeline.IMAGE.name):
        if mode != "Standalone" or name != pipeline.IMAGE.name:
            copy(ROOT / BASE / name, root / BASE / name)
    for name in ("pr03_layout.py", "build_layout.ps1"):
        copy(ROOT / "tools" / name, root / "tools" / name)
    return paths


def variant(folder, dest, paths):
    for src in folder.iterdir():
        if src.is_symlink() or src.is_junction() or not src.is_file():
            raise ValueError(f"Use regular files directly in {folder}: {src.name}")
        # Only the final publisher owns the previous DG image. Staging it
        # here archives it twice to the same Windows destination.
        if folder == CUSTOM and src.match("C3410_CSR_DG[0-9][0-9]_update.img"):
            continue
        copy(src, dest / paths.get(src.name, src.name))


def tests(root):
    for name in ("test_pr03_pipeline.py", "test_pr03_layout.py"):
        copy(ROOT / "tools" / name, root / "tools" / name)
    listing = Path(".cache/pr03-stock/stock.s")
    if (ROOT / listing).exists():
        copy(ROOT / listing, root / listing)
    rebuild = Path(os.environ["LOCALAPPDATA"]) / "DropMix-Golden/stock-rebuild"
    tc = rebuild / "PR03-toolchain"
    os.environ.update(
        PR03_LOCKED_ROOT=str(tc), PR03_SDK=str(tc / "ref-abi"),
        PR03_CC=str(tc / "msys/work/install/gcc/bin/xap-local-xap-gcc.exe"),
        PR03_BINS=str(tc / "msys/work/install/binutils/bin"),
        PR03_FACTORY_PROFILE=str(rebuild / "matching-c/PR03-source-build/PR03-factory.dpapi"),
        PR03_REFERENCE=str(root / BASE / pipeline.IMAGE.name),
        PATH=str(tc / "msys/usr/bin") + os.pathsep + os.environ["PATH"],
    )
    subprocess.run([sys.executable, "-E", "-B", "-m", "unittest", "discover",
                    "-p", "test_pr03_*.py"], cwd=root / "tools", check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("mode", choices=("Stock", "Compare", "Custom", "Standalone", "Test"))
    parser.add_argument("-Variant", type=Path, help="Separate flat source-only experiment")
    parser.add_argument("-Fixed", action="store_true", help="Use the original fixed-size linker")
    parser.add_argument("-CheckOnly", action="store_true")
    parser.add_argument("-Review", help="ID from the reviewed layout comparison")
    args, options = parser.parse_known_args()
    if args.CheckOnly:
        options.append("-CheckOnly")
    if args.Review:
        options.extend(["-Review", args.Review])
    if (args.Fixed and not args.Variant) or (args.Variant and args.mode not in ("Compare", "Custom")):
        parser.error("Use -Fixed with a separate Compare or Custom -Variant")
    with TemporaryDirectory(prefix="pr03-") as tmp:
        root = Path(tmp)
        paths = stage(root, args.mode)
        if args.mode == "Test":
            return tests(root)
        driver = "build_firmware.ps1" if args.Fixed or args.mode == "Stock" else "build_layout.ps1"
        if args.mode == "Standalone":
            driver = "build_pr03_c.ps1"
        else:
            options = ["-Mode", args.mode, *options]
        if args.mode in ("Compare", "Custom"):
            target = root / ("experiment" if args.Variant else "firmware/custom")
            if args.Variant and (args.Variant / "VERSION").exists():
                parser.error("Omit -Variant to build DG firmware. Separate experiments are source-only.")
            variant(args.Variant or CUSTOM, target, paths)
            options.extend(["-Variant", str(target)])
        cmd = ["pwsh", "-NoProfile", "-File", str(root / "tools" / driver), *options]
        if args.mode != "Custom" or args.Variant or args.CheckOnly:
            return subprocess.run(cmd, check=True)

        # Only a saved DG build can update the checkout. Reuse the layout driver's
        # verified output and archive the old version in the same permanent run.
        output = None
        with subprocess.Popen(cmd, text=True, stdout=subprocess.PIPE) as process:
            for line in process.stdout:
                print(line, end="", flush=True)
                if line.startswith("Build folder "):
                    output = Path(line.removeprefix("Build folder ").strip())
        if process.returncode:
            raise SystemExit(process.returncode)
        if not output:
            raise RuntimeError("No build folder reported")
        report = json.loads((output / "report.json").read_text("utf8"))
        if report["status"] != "verified" or report["check_only"] or report["review"] != args.Review:
            raise RuntimeError("Missing verified Custom build")
        import pr03_layout
        version = report["firmware_version"]
        image = output / f"C3410_CSR_{version}_update.img"
        checksum = report["package"]["image_sha256"]
        if pipeline.digest(image.read_bytes()) != checksum:
            raise RuntimeError("Saved image differs from the reviewed package")
        pr03_layout.publish(CUSTOM, version, image, checksum)


if __name__ == "__main__":
    main()
