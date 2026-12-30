"""Rebuild factory PR03 first. Compare separately compiled, fixed-layout C variants.

Run through build_firmware.ps1. No hardware access. The immutable baseline
contains only distributed stock data. No per-board configuration is accepted.
"""

import argparse
import contextlib
import difflib
import json
import os
import shutil
import struct
import subprocess
import sys
from datetime import UTC, datetime
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
PROBE = ROOT / "firmware/probe"
BASE = ROOT / "firmware/baselines/PR03"
LOCK = BASE / "build.lock.json"
IMAGE = BASE / "C3410_CSR_PR03_update.img"
sys.path.insert(0, str(ROOT / "tools"))


def need(value, message):
    if not value:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def source_bytes(path):
    # Git and Windows may use different text endings. The image is always raw.
    return path.read_bytes().replace(b"\r\n", b"\n")


def verify_files(root, files, *, binary=False):
    for rel, expected in files.items():
        path = root / rel
        need(path.is_file(), f"Missing locked input {rel}")
        data = path.read_bytes() if binary else source_bytes(path)
        need(digest(data) == expected, f"Locked input changed: {rel}")


def code_files(lock):
    prefix = "firmware/probe/"
    return {
        name[len(prefix) :]
        for name in lock["sources"]
        if name.startswith(prefix) and name.endswith((".c", ".h"))
    }


def verify_lock(lock, tools):
    need(
        digest(IMAGE.read_bytes()) == lock["stock"]["image_sha256"],
        "Committed PR03 reference image changed",
    )
    verify_files(ROOT, lock["sources"])
    verify_files(ROOT, lock["pipeline"])
    verify_files(tools, lock["toolchain"], binary=True)
    actual = {"pr03_control.c"} | {
        p.relative_to(PROBE).as_posix()
        for sub in ("stock_c", "stock_8051")
        for p in (PROBE / sub).rglob("*")
        if p.suffix.lower() in {".h", ".c"}
    }
    need(actual == code_files(lock), "Unexpected stock C source set")
    need(sys.version.split()[0] == lock["python"], "Different Python version")
    for package, expected in lock["packages"].items():
        need(version(package) == expected, f"Different {package} version")
    need(__debug__, "Python assertions required")
    # Do not inherit include/search overrides from a developer shell.
    for name in (
        "CPATH",
        "C_INCLUDE_PATH",
        "GCC_EXEC_PREFIX",
        "LIBRARY_PATH",
        "COMPILER_PATH",
        "GCC_SPECS",
        "DEPENDENCIES_OUTPUT",
        "CPLUS_INCLUDE_PATH",
    ):
        need(not os.environ.get(name), f"Unset {name} to use the checked toolchain")


def prepare_variant(folder, stage, lock, report, output):
    allowed = code_files(lock)
    found = {}
    for p in sorted(folder.rglob("*")):
        need(
            not p.is_symlink() and not p.is_junction(),
            "Variant must use regular source files",
        )
        if not p.is_file():
            continue
        rel = p.relative_to(folder).as_posix()
        need(
            rel in allowed or rel in ("changes.json", "README.md"),
            f"Unexpected variant file {rel}",
        )
        if rel in allowed:
            found[rel] = p
    need(found, "Supply at least one replacement source file")
    changed = []
    diff = []
    for rel in sorted(allowed):
        old = PROBE / rel
        new = found.get(rel, old)
        a, b = source_bytes(old), source_bytes(new)
        dest = stage / rel
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(b)
        if a != b:
            changed.append({"file": rel, "original": digest(a), "candidate": digest(b)})
            diff.extend(
                difflib.unified_diff(
                    a.decode("ascii").splitlines(),
                    b.decode("ascii").splitlines(),
                    fromfile="stock/" + rel,
                    tofile="candidate/" + rel,
                    lineterm="",
                )
            )
    report["source_changes"] = changed
    (output / "source.diff").write_text(
        "\n".join(diff) + "\n", encoding="utf8", newline="\n"
    )
    plan = folder / "changes.json"
    if not plan.exists():
        return None
    spec = json.loads(plan.read_text(encoding="utf-8-sig"))
    need(
        isinstance(spec, dict)
        and set(spec) == {"purpose", "functions"}
        and isinstance(spec["purpose"], str)
        and spec["purpose"].strip(),
        "Invalid changes.json",
    )
    names = spec["functions"]
    need(
        isinstance(names, list)
        and all(isinstance(n, str) and n for n in names)
        and len(names) == len(set(names)),
        "Expected a unique list of function names",
    )
    report["intent"] = spec
    return set(names)


def compile_variant(stage, out, opts, match):
    """Use the frozen stock compiler, ABI passes, linker and 8051 compilers."""
    from pr03_aux_c import compile_aux
    from pr03_io_c import compile_io

    stock = match.stock
    folder = stage / "stock_c"
    symbols = match.declarations(folder)
    need(
        symbols == match.declarations(match.SOURCES),
        "Changing stock ABI addresses is unsupported",
    )
    ends = match.source_map(folder, symbols)
    run = stock.tools(out, opts.binutils)
    targets, objects = match.compile_c(out, opts.compiler, folder, symbols, ends)
    match.coverage(targets, ends)
    plan = sorted(
        [(pc, ends[pc], name) for pc, name in targets.items()]
        + [(a, b, name) for name, (a, b) in stock.FUNCTIONS.items()]
    )
    rom = {name: addr for addr, name in stock.rom_names(opts.reference, run).items()}
    external = {
        k: v for k, v in stock.EXTERNAL.items() if not stock.FIRST <= v < stock.END
    }
    external.update({"$XAP_AH": 0xFFE0, "$XAP_UXL": 0xFFE3})
    imports = {
        k: v
        for k, v in symbols.items()
        if k not in targets.values() and k not in stock.FUNCTIONS
    }
    shutil.copyfile(stage / "pr03_control.c", out / "control.c")
    subprocess.run(
        [opts.compiler, *stock.XAP, "-O0", "-c", "control.c", "-o", "control.o"],
        cwd=out,
        check=True,
        timeout=60,
    )
    tables = {}
    linked = match.link(
        out,
        run,
        plan,
        [*objects, "control.o"],
        rom | external | imports,
        targets,
        switches=tables,
    )
    need(sum(map(len, tables.values())) == 12, "Switch table count changed")
    small = stage / "stock_8051"
    images = compile_aux(small / "auxiliary.c"), compile_io(small)
    packed = match.verify_peripherals(None, None, images)
    return plan, linked, packed, tables


def changed_ranges(before, after, base=0):
    """Contiguous half-open byte ranges relative to the binary transfer."""
    need(len(before) == len(after), "Region length changed")
    ranges = []
    for i, (a, b) in enumerate(zip(before, after), base):
        if a == b:
            continue
        if ranges and ranges[-1][1] == i:
            ranges[-1][1] += 1
        else:
            ranges.append([i, i + 1])
    return ranges


def code_drift(ref, program, plan, match):
    """Use byte boundaries even where 8051 entries share an XAP word."""
    offset = next(r.offset for r in ref.layout if r.start == match.PROGRAM)
    before = struct.pack("<17589H", *ref.code)
    after = struct.pack("<17589H", *program)
    spans = []
    for title, pc, entries in (("aux", 0x10, match.AUX), ("io", 0x1D9, match.IO)):
        start = (pc - 8 + 1) * 2
        for name, length in entries:
            spans.append((title + "." + name, start, start + length))
            start += length
    spans.extend(("xap." + name, (lo - 8) * 2, (hi - 8) * 2) for lo, hi, name in plan)
    need(
        len(spans) == 371 and sum(b - a for _, a, b in spans) == 35158,
        "Unexpected function layout",
    )
    changes = []
    for name, start, stop in spans:
        old, new = before[start:stop], after[start:stop]
        if old != new:
            ranges = changed_ranges(old, new, offset + start)
            changes.append(
                {
                    "function": name,
                    "transfer_bytes": ranges,
                    "bytes_changed": sum(b - a for a, b in ranges),
                    "stock_sha256": digest(old),
                    "candidate_sha256": digest(new),
                }
            )
    total = sum(c["bytes_changed"] for c in changes)
    need(
        total == sum(a != b for a, b in zip(before, after)),
        "Unexpected drift outside function bodies",
    )
    return changes


def verify_intent(expected, actual):
    need(
        expected is not None,
        "Custom build requires changes.json. Review Compare results first.",
    )
    need(actual, "No compiled changes. Use the stock build.")
    need(
        actual == expected,
        "Function drift differs from changes.json. Unexpected: "
        + str(sorted(actual - expected))
        + " Missing: "
        + str(sorted(expected - actual)),
    )


def validate_package(raw, ref, parts, xuv):
    """Compare every output region with its linker input, including configuration."""
    rows = [line.split() for line in raw.splitlines() if line.startswith(b"@")]
    need(
        len(rows) == 19088 and all(len(row) == 2 for row in rows),
        "Unexpected SDK record count",
    )
    words = [int(row[1], 16) for row in rows]
    xuv.compare_update(raw, words)
    xuv.delivered_regions(words, parts)
    tags = {0, 6, 10, 14, 18, 22, 26}
    need(
        all(words[i] == v for i, v in enumerate(ref.header) if i not in tags),
        "SDK changed stock geometry",
    )
    # Only the SDK supplies these seven fields. Do not transplant stock tags.
    text = (
        "// Control Header\r\n"
        + "".join(f"@{2 * i:06X}   {v:04X}\r\n" for i, v in enumerate(words))
    ).encode("ascii")
    data = struct.pack("<19088H", *words)
    old = struct.pack("<19088H", *ref.words)
    need(len(text) == len(ref.raw), "Canonical image size changed")
    return text, {
        "image_sha256": digest(text),
        "transfer_sha256": digest(data),
        "changed_header_bytes": changed_ranges(old[:54], data[:54]),
        "changed_transfer_bytes": sum(a != b for a, b in zip(old, data)),
        "changed_file_bytes": sum(a != b for a, b in zip(ref.raw, text)),
    }


def variant_build(args, lock, opts, match, converter, report, output):
    import pr03_profile
    import pr03_xuv

    with TemporaryDirectory() as tmp:
        stage = Path(tmp) / "probe"
        out = Path(tmp) / "objects"
        out.mkdir()
        expected = prepare_variant(args.variant, stage, lock, report, output)
        with (
            (output / "candidate.log").open("x", encoding="utf8") as log,
            contextlib.redirect_stdout(log),
        ):
            plan, linked, packed, tables = compile_variant(stage, out, opts, match)
        definitions = match.stock.data.definitions(opts.reference)
        ref = match.Reference(IMAGE.read_bytes(), definitions)
        # Validate the SDK's original hardware patch while deriving the
        # invariant 8-word program header. Both new 8051 programs come from C.
        program = [*match.xap_header(opts.reference, ref.code[8:465]), *packed]
        for pc, stop, name in plan:
            need(
                len(program) == pc - 8 and len(linked[pc][1]) == stop - pc,
                "Incorrect section placement",
            )
            program.extend(linked[pc][1])
        parts = {base: list(row) for base, row in definitions.items()}
        pr03_profile._apply_profile(opts.profile, parts[match.stock.data.CONFIG])
        for entries in tables.values():
            for base, table in entries:
                start = base - match.stock.data.CONSTANTS
                parts[match.stock.data.CONSTANTS][start : start + len(table)] = table
        need(parts == ref.sections, "Non-program data changed")
        parts[match.PROGRAM] = program
        changes = code_drift(ref, program, plan, match)
        names = {entry["function"] for entry in changes}
        report["function_changes"] = changes
        report["changed_program_bytes"] = sum(c["bytes_changed"] for c in changes)
        report["program_sha256"] = digest(struct.pack(">17589H", *program))
        report["non_program_regions_identical"] = True
        report["intent_matches"] = expected == names
        print(
            f"Changed source files {len(report['source_changes'])}, "
            f"compiled functions {len(changes)}, program bytes {report['changed_program_bytes']}."
        )
        for entry in changes:
            print(entry["function"], "bytes changed", entry["bytes_changed"])
        if args.mode == "compare":
            return None
        verify_intent(expected, names)
        converted = []
        run = match.stock.tools(out, opts.binutils)
        parsed = pr03_xuv.convert(
            out,
            run,
            ref.layout,
            parts,
            stock_probe=lambda directory: converted.append(converter(directory)),
        )
        need(
            parsed == parts and len(converted) == 1,
            "Incomplete candidate XUV validation",
        )
        result, stats = validate_package(converted[0], ref, parts, pr03_xuv)
        report["package"] = stats
        need(result != ref.raw, "No difference from stock")
        return result


def read_lock(path=LOCK):
    raw = source_bytes(path)
    anchor = path.with_suffix(".sha256").read_text(encoding="ascii").strip()
    need(digest(raw) == anchor, "PR03 build lock changed")
    lock = json.loads(raw)
    need(lock["format"] == 1, "Unknown PR03 build lock format")
    return lock


def run(args, report, output):
    lock = read_lock()
    tools = args.toolchain.resolve(strict=True)
    verify_lock(lock, tools)
    report["build_lock_sha256"] = digest(source_bytes(LOCK))
    report["stock"] = lock["stock"]
    os.environ["PATH"] = str(tools / "msys/usr/bin") + os.pathsep + os.environ["PATH"]
    import pr03_converter
    import pr03_match as match

    opts = SimpleNamespace(
        compiler=tools / "msys/work/install/gcc/bin/xap-local-xap-gcc.exe",
        binutils=tools / "msys/work/install/binutils/bin",
        reference=tools / "ref-abi",
        image=IMAGE,
        profile=args.profile.resolve(strict=True),
        diagnose=False,
    )
    need(list(match.stock.XAP) == lock["xap_flags"], "Compiler flags changed")
    need(
        [s.decode("ascii") for s in pr03_converter.options]
        == lock["converter_arguments"],
        "SDK settings changed",
    )

    def converter(directory):
        return pr03_converter.convert(tools / "gennvsimage.sdk", directory)

    # Run the original stock verifier independently. Even a custom build
    # must first recreate the known image with the same SDK and profile.
    print("Checking the 371 stock functions and complete PR03 image...", flush=True)
    with (
        (output / "stock.log").open("x", encoding="utf8") as log,
        contextlib.redirect_stdout(log),
    ):
        if args.mode == "stock" and not args.check_only:
            opts.output = output / IMAGE.name
        need(
            match.run_check(
                opts, converter=converter if args.mode != "compare" else None
            ),
            "Stock reconstruction failed",
        )
    report["stock_verified"] = True
    report["stock_sdk_verified"] = args.mode != "compare"
    print("Verified stock PR03, 305,427 bytes.", flush=True)
    if args.mode != "stock":
        result = variant_build(args, lock, opts, match, converter, report, output)
        verify_lock(lock, tools)
        if result is not None and not args.check_only:
            target = output / "C3410_CUSTOM_experimental.img"
            with target.open("xb") as stream:
                stream.write(result)
            need(target.read_bytes() == result, "Candidate disk verification failed")
            print(
                "Experimental offline build verified. No hardware test or installation."
            )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("stock", "compare", "custom"), required=True)
    parser.add_argument("--toolchain", type=Path, required=True)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--variant", type=Path)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if (args.variant is None) != (args.mode == "stock"):
        parser.error("Compare and Custom require a variant folder. Stock takes none.")
    now = datetime.now(UTC)
    output = (
        Path(os.environ["LOCALAPPDATA"])
        / "DropMix-Golden"
        / "firmware-builds"
        / (now.strftime("%Y%m%dT%H%M%S.%fZ") + "-" + args.mode)
    )
    output.mkdir(parents=True, exist_ok=False)
    print("Build folder", output, flush=True)
    report = {
        "mode": args.mode,
        "created_utc": now.isoformat(),
        "check_only": args.check_only,
        "status": "failed",
        "stock_verified": False,
        "hardware_tested": False,
    }
    try:
        run(args, report, output)
        report["status"] = "compared" if args.mode == "compare" else "verified"
    except (
        OSError,
        RuntimeError,
        ValueError,
        subprocess.SubprocessError,
        AssertionError,
    ) as exc:
        report["error"] = str(exc) or type(exc).__name__
        raise SystemExit("Build stopped. " + report["error"]) from exc
    finally:
        (output / "report.json").write_text(
            json.dumps(report, indent=2) + "\n", encoding="utf8"
        )


if __name__ == "__main__":
    main()
