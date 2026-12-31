"""Link small XAP C changes within PR03. Use build_layout.ps1 for offline runs."""

import argparse
import json
import os
import re
import struct
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pr03_match as match
import pr03_pipeline as pipeline
from pr03_pipeline import need
from pr03_play import Y, instructions

FIRST, END = match.stock.FIRST, match.stock.END


def allocate(plan, sizes, helpers, moved):
    """Use the smallest available tail for each body, largest body first."""
    free, placed = [], []
    for lo, hi, name in plan:
        key = "entry_" + name if name in moved else name
        n = sizes.get(key, 2) if name in moved else sizes[key]
        need(0 < n <= hi - lo, f"{name} has no room for its entry")
        placed.append((lo, lo + n, key))
        if lo + n < hi:
            free.append((hi - lo - n, lo + n))
    for name in sorted(helpers | moved, key=lambda k: (-sizes[k], k)):
        n = sizes[name]
        available, start = min((f for f in free if f[0] >= n), default=(0, 0))
        need(
            available and n > 0,
            f"{name} needs {n} contiguous words. Largest tail is {max(free, default=(0, 0))[0]}. Shorten existing code.",
        )
        free.remove((available, start))
        placed.append((start, start + n, name))
        if available > n:
            free.append((available - n, start + n))
    return sorted(placed)


def decode(pc, words):
    return instructions(struct.pack(f">{len(words)}H", *words), pc, [(pc, pc + len(words))])


LOCAL = (0xE0, 0xE8, 0xEC, 0xF0, 0xF4, 0xF8, 0xFC, 0x2C)


def fragments(linked, helpers):
    """Split only helper bodies and only at decoded instruction boundaries."""
    free, fixed, work = [], [], []
    start = FIRST
    for pc, (name, words) in sorted(linked.items()):
        if name in helpers:
            resources(pc, words, name)
            work.append((len(words), name, list(decode(pc, words).items())))
        else:
            if start < pc:
                free.append((pc - start, start))
            start = pc + len(words)
            fixed.append((pc, start, name))
    if start < END:
        free.append((END - start, start))

    def take(gap, size):
        n, at = gap
        free.remove(gap)
        if n > size:
            free.append((n - size, at + size))
        return at

    parts = {}
    for _, name, code in sorted(work, reverse=True):
        parts[name] = []
        while code:
            # Allow two words for each cross-section branch, including
            # a continuation only where the compiler used fall-through.
            candidates = []
            for count in range(1, len(code)+1):
                end, op, *_ = code[count-1][1]
                bridge = count < len(code) and op not in (0x0F, 0xE2, 0xE0)
                size = end - code[0][0]
                extra = 2 * bridge + sum(
                    2 - (b - pc) for pc, (b, o, _, _, t, _) in code[:count]
                    if o == 0x9C or o in LOCAL and not code[0][0] <= t < end
                )
                gap = min((g for g in free if g[0] >= size+extra), default=None)
                if gap:
                    # Prefer natural block boundaries. Tiny remainders
                    # normally cannot hold an instruction and a branch.
                    waste = min(3, gap[0] - size - extra)
                    score = size - 20 * (extra + waste)
                    candidates.append((score, count, gap, size+extra, bridge))
            need(candidates, f"No space for {name}, {len(code)} instructions left")
            _, count, gap, size, bridge = max(candidates)
            at = take(gap, size)
            key = name if not parts[name] else f"part_{len(parts[name])}_{name}"
            parts[name].append((at, at+size, key, count, bridge))
            code = code[count:]
    return fixed, parts


def split_assembly(source, parts):
    """Reassemble the compiler's instructions. Leave relaxation to the SDK."""
    for name, group in parts.items():
        if len(group) == 1:
            continue
        start = source.index(f"\n{name}:\n") + len(name) + 3
        end = source.index(f"\t.size\t{name},", start)
        stop = source.index("\n", source.index(f"\t.equ\t__size_of_{name},", end)) + 1
        lines = source[start:end].splitlines(keepends=True)
        output = []
        for i, (_, _, key, count, bridge) in enumerate(group):
            if i:
                output.extend([f'\t.section\t.text.{key},"ax",@progbits\n', f"{key}:\n"])
            while count and lines:
                line = lines.pop(0)
                output.append(line)
                if not line.strip().endswith(":"):
                    count -= 1
            need(not count, f"Missing compiler instructions in {key}")
            if bridge:
                output.append(f"\tbra\t{group[i+1][2]}\n")
            if not i:
                output.append(source[end:stop])
        need(not lines, f"Unexpected compiler instructions in {name}")
        source = source[:start] + "".join(output) + source[stop:]
    return source


def check_fragments(original, linked, parts):
    """Prove instruction identity and all edges, including new fall-through branches."""
    by_name = {n: (a, w) for a, (n, w) in original.items()}
    starts = {by_name[n][0]: group[0][0] for n, group in parts.items()}
    checked = {}
    for name, group in parts.items():
        pc, before = by_name[name]
        frame, calls = resources(pc, before, name)
        source = decode(pc, before)
        actual, raw, ranges = {}, {}, []
        for i, (at, _, key, count, bridge) in enumerate(group):
            label, words = linked[at]
            code = decode(at, words)
            need(label == key and len(code) == count + bridge, f"Bad fragment {key}")
            if bridge:
                _, (_, op, _, _, dest, _) = code.popitem()
                need(op == 0xE0 and dest == group[i+1][0], f"Wrong continuation in {key}")
            elif i+1 < len(group):
                need(code[next(reversed(code))][1] in (0xE0, 0xE2, 0x0F), f"Fall-through in {key}")
            raw.update((a, words[a-at:b-at]) for a, (b, *_) in code.items())
            actual.update(code)
            ranges.append([at, at + len(words)])
        mapping = dict(zip(source, actual, strict=True))
        for old, new in mapping.items():
            stop, op, _, _, target, _ = source[old]
            _, inst, _, _, dest, _ = actual[new]
            if op in LOCAL:
                same = dest == mapping[target]
            elif op == 0x9C:
                same = dest == starts.get(target, target)
            else:
                same = raw[new] == before[old-pc:stop-pc]
            need(inst == op and same, f"Instruction mismatch in {name} at {new:#x}")
        checked[name] = (frame, {starts.get(t, t) for t in calls}, ranges)
    return checked


def resources(pc, words, name):
    """Accept ordinary fixed frames and direct calls with local control flow."""
    code = decode(pc, words)
    frame, calls = 0, set()
    for at, (_, op, reg, n, target, _) in code.items():
        if op == 0x0B:
            need(at == pc, f"{name} has a split frame")
            frame = n
        elif op == 0x9C:
            calls.add(target)
        elif op in (0xE0, 0xE8, 0xEC, 0xF0, 0xF4, 0xF8, 0xFC, 0x2C):
            need(target in code, f"{name} branches outside its body")
        elif op == 0x0F:
            need(n == frame, f"{name} changes the stack on exit")
        elif op == 0xE2 and not n and not frame:
            continue
        else:
            need(
                (op < 0xE0 and op not in (9, 0x9D, 0x9E, 0x9F))
                or op in (0x190, 0x191, 0x194, 0x197),
                f"{name} uses unsupported control flow",
            )
            need(
                not (reg == Y and op & 0xF0 in (0x10, 0x30, 0x40, 0x50, 0x60, 0xB0, 0xC0, 0xD0)),
                f"{name} changes Y",
            )
    need(op in (0x0F, 0xE2, 0xE0), f"{name} may fall through")
    return frame, calls


def check_helper_paths(changes, entries, stock):
    """Charge every helper frame to its caller. Only scan_slot can lend its
    original register paths to the radio helpers. Prove those paths from PR03."""
    by_pc = {c["body"]: c for c in changes if c["entry"] is None}
    visited, paths = set(), []

    def budget(names):
        depth = 0
        for src, dst in zip(names, names[1:]):
            lo, hi = entries[src]
            frame, calls = resources(lo, stock[lo - 8 : hi - 8], src)
            need(entries[dst][0] in calls, f"Missing stock edge {src} to {dst}")
            depth += frame
        return depth

    def walk(root, pc, path, depth, limits):
        if pc not in by_pc:
            need(pc in limits, f"New call path in {path[-1]}")
            name, limit = limits[pc]
        else:
            helper = by_pc[pc]
            name = helper["name"]
            need(name not in path, f"Recursive helper {name}")
            visited.add(pc)
            depth += helper["frame"]
            if helper["calls"]:
                for target in helper["calls"]:
                    walk(root, target, path + [name], depth, limits)
                return
            limit = max((v[1] for v in limits.values()), default=root["stock_frame"])
        need(depth <= limit, f"Stack frame grew on {path + [name]} from {limit} to {depth}")
        paths.append({"path": path + [name], "words": depth, "limit": limit})

    for root in changes:
        if root["entry"] is None:
            continue
        for pc in sorted(by_pc.keys() & set(root["calls"])):
            if root["name"] not in ("scan_slot", "incoming"):
                need(not by_pc[pc]["frame"], f"Stack frame grew in {by_pc[pc]['name']}")
                need(not by_pc[pc]["calls"], f"New call path in {by_pc[pc]['name']}")
            limits = {}
            if root["name"] == "scan_slot":
                for name in ("read_reg", "write_reg"):
                    route = ["scan_slot", "detail_if_selected", "read_detail", "enable_bit", name]
                    limits[entries[name][0]] = (name, budget(route))
            walk(root, pc, [root["name"]], root["frame"], limits)
    need(visited == by_pc.keys(), "Unreachable custom helper")
    return paths


def audit(plan, linked, moved, helpers, stock, report, checked=None):
    """Check the final link and map every word back to its original drift interval."""
    entries = {name: (lo, hi) for lo, hi, name in plan}
    starts = {name: pc for pc, (name, _) in linked.items()}
    helper_pcs = {starts[name] for name in helpers}
    checked = checked or {}
    continuations = {a for _, _, ranges in checked.values() for a, _ in ranges[1:]}
    changes, gaps = [], []
    image = [0] * (END - FIRST)
    cursor, used = FIRST, 0
    for pc, (name, words) in sorted(linked.items()):
        need(cursor <= pc < pc + len(words) <= END, f"Overlap or overflow at {name}")
        if cursor < pc:
            gaps.append([cursor, pc])
        cursor = pc + len(words)
        image[pc - FIRST : cursor - FIRST] = words
        used += len(words)
        if pc in continuations:
            continue
        if name.removeprefix("entry_") in moved and name.startswith("entry_"):
            body = name.removeprefix("entry_")
            branch = decode(pc, words)
            need(
                len(branch) == 1 and branch[pc][1] == 0xE0 and branch[pc][4] == starts[body],
                f"Wrong entry branch for {body}",
            )
            continue
        lo, hi = entries.get(name, (None, None))
        if name in helpers:
            old_frame, old_calls = 0, set()
        else:
            old = stock[lo - 8 : hi - 8]
            if old == words and lo == pc:
                continue
            need(
                name not in match.stock.FUNCTIONS
                and name not in ("init_settings", "link_connected")
                and not any(lo <= jump < hi for jump, _ in match.stock.data.SWITCH.values()),
                f"Reserved control or switch function {name}",
            )
            old_frame, old_calls = resources(lo, old, name)
        spans = {}
        if name in checked:
            frame, calls, ranges = checked[name]
            spans = {"fragments": ranges}
            words = [word for a, _ in ranges for word in linked[a][1]]
        else:
            frame, calls = resources(pc, words, name)
        if name not in helpers:
            need(frame <= old_frame, f"Stack frame grew in {name} from {old_frame} to {frame} words")
            need(calls <= old_calls | helper_pcs, f"New call path in {name}")
        changes.append(
            {
                **spans,
                "name": name,
                "entry": lo,
                "body": pc,
                "stock_words": hi - lo if lo is not None else 0,
                "words": len(words),
                "entry_branch_words": len(linked[lo][1]) if name in moved else 0,
                "stock_frame": old_frame,
                "frame": frame,
                "calls": sorted(calls),
                "sha256": pipeline.digest(struct.pack(f">{len(words)}H", *words)),
            }
        )
    if helpers:
        report["helper_paths"] = check_helper_paths(changes, entries, stock)
    if cursor < END:
        gaps.append([cursor, END])
    report["layout"] = {
        "padding_ranges": gaps,
        "capacity_words": END - FIRST,
        "used_words": used,
        "padding_words": END - FIRST - used,
        "changes": changes,
        "helpers": sorted(helpers),
        "moved": sorted(moved),
    }
    return {lo: (name, image[lo - FIRST : hi - FIRST]) for lo, hi, name in plan}


class Layout:
    """Supply a variant link to the locked pipeline. Never change the stock link."""

    def __init__(self, report, reference):
        self.reference = reference
        self.report = report

    def __getattr__(self, name):
        return getattr(match, name)

    def source_map(self, folder, symbols):
        return match.source_map(match.SOURCES, symbols)

    def compile_c(self, out, compiler, folder, symbols, ends):
        need(
            all(f["file"].startswith("stock_c/") for f in self.report.get("source_changes", [])),
            "Layout mode accepts XAP stock_c changes only",
        )
        names = {
            n
            for path in folder.glob("*.c")
            for n in match.FUNCTION.findall(path.read_text(encoding="ascii"))
        }
        self.helpers = names - symbols.keys()
        need(
            all(re.fullmatch(r"custom_\w+", n) for n in self.helpers),
            "Prefix new XAP functions with custom_",
        )
        # Temporary IDs for the sizing link only. Never package that link.
        ids = {n: END + i for i, n in enumerate(sorted(self.helpers))}
        targets, objects = match.compile_c(
            out, compiler, folder, symbols | ids, ends | {v: v + 1 for v in ids.values()}
        )
        self.probe = [(pc, pc + 1, n) for n, pc in ids.items()]
        return {pc: n for pc, n in targets.items() if pc < END}, objects

    def split_link(self, out, run, placed, objects, bindings, targets, switches):
        # Keep a strictly linked, unsplit reference for every instruction.
        # The temporary addresses are never included in the package.
        virtual = placed + [(END+128*i, END+128*i+1, n)
                            for i, n in enumerate(sorted(self.helpers))]
        probe = match.link(out, run, virtual, objects, bindings, targets, diagnostic=True)
        measured = [(a, a+len(w), n) for a, (n, w) in sorted(probe.items())]
        original = match.link(out, run, measured, objects, bindings, targets)
        fixed, parts = fragments(original, self.helpers)
        source = split_assembly((out/"opt.s").read_text(encoding="ascii"), parts)
        (out/"parts.s").write_text(source, encoding="ascii", newline="\n")
        run("as", "-Axap2+", "-o", "parts.o", "parts.s")
        objects = ["parts.o" if obj == "opt.o" else obj for obj in objects]
        plan = sorted(fixed + [p[:3] for group in parts.values() for p in group])
        result = match.link(out, run, plan, objects, bindings, targets, diagnostic=True)
        placed = []
        for a, b, n in plan:
            end = a + len(result[a][1])
            need(end <= b, f"Section grew at {n}")
            placed.append((a, end, n))
        linked = match.link(out, run, placed, objects, bindings, targets, switches=switches)
        return placed, linked, check_fragments(original, linked, parts)

    def link(self, out, run, plan, objects, symbols, targets, switches):
        def measure(sections, bindings):
            result = match.link(out, run, sections, objects, bindings, targets, diagnostic=True)
            return {name: len(words) for name, words in result.values()}

        sizes = measure(plan + self.probe, symbols)
        moved = {name for a, b, name in plan if sizes[name] > b - a}
        entries = {name: a for a, _, name in plan if name in moved}
        if moved:
            # Keep pointers and direct calls bound to the original entry.
            asm = [".variant xap2+", ".small"]
            for name in sorted(moved):
                asm.extend([f'.section .text.entry_{name},"ax",@progbits', f"    bra dest_{name}"])
            (out / "entry.s").write_text("\n".join(asm) + "\n", encoding="ascii")
            run("as", "-Axap2+", "-o", "entry.o", "entry.s")
            objects = [*objects, "entry.o"]
        # XAP relaxes relative branches. Size again at the actual addresses.
        checked = None
        for _ in range(10):
            try:
                placed = allocate(plan, sizes, self.helpers, moved)
            except ValueError as error:
                if not self.helpers or "contiguous words" not in str(error):
                    raise
                placed = allocate(plan, sizes, set(), moved)
                bindings = symbols | entries | {"dest_" + n: pc for pc, _, n in placed if n in moved}
                placed, linked, checked = self.split_link(
                    out, run, placed, objects, bindings, targets, switches
                )
                break
            bindings = symbols | entries | {"dest_" + n: pc for pc, _, n in placed if n in moved}
            actual = measure(placed, bindings)
            if all(actual[n] <= hi - lo for lo, hi, n in placed):
                placed = [(lo, lo + actual[n], n) for lo, _, n in placed]
                break
            # Two near branches can alternate between short and long forms.
            # Preserve their largest measured reservations. The audit checks the
            # actual final link and accounts for every unused tail as padding.
            sizes = {n: max(hi - lo, actual[n]) for lo, hi, n in placed}
        else:
            raise ValueError("XAP branch sizes did not stabilize")
        if checked is None:
            linked = match.link(out, run, placed, objects, bindings, targets, switches=switches)
        labels = {
            n: int(pc, 16)
            for pc, n in re.findall(
                r"^([0-9a-fA-F]+) \w (\w+)$", run("nm", "match.elf"), re.MULTILINE
            )
        }
        need(all(labels.get(n) == lo for lo, _, n in plan), "Changed stock entry address")
        need(
            all(labels.get(n) == pc for pc, _, n in placed if n in self.helpers),
            "Wrong helper address",
        )
        ref = match.Reference(
            pipeline.IMAGE.read_bytes(), match.stock.data.definitions(self.reference)
        )
        return audit(plan, linked, moved, self.helpers, ref.code, self.report, checked)


def revision(folder):
    path = folder / "VERSION"
    if not path.exists() and folder.resolve() != pipeline.ROOT / "firmware/custom":
        return None  # Existing standalone layout variants are source-only.
    value = path.read_text(encoding="ascii").strip()
    need(re.fullmatch(r"DG[0-9]{2}", value), f"Expected DG and two digits in {path}")
    return value


def stage_custom(folder, stage, version):
    """Keep generated files out of the locked source-only compiler input."""
    for path in folder.rglob("*"):
        need(not path.is_symlink() and not path.is_junction(), "Use regular variant files")
        rel = path.relative_to(folder)
        if path.is_dir() or str(rel) in ("VERSION", "firmware.sha256"):
            continue
        if re.fullmatch(r"C3410_CSR_DG[0-9]{2}_update\.img", str(rel)):
            continue
        data = path.read_bytes()
        if rel == Path("stock_c/link.c"):
            for token, pair in ((b"DG_FAMILY", version[:2]), (b"DG_DIGITS", version[2:])):
                need(data.count(token) == 1, f"Missing or duplicate {token.decode()} in {rel}")
                data = data.replace(token, ("0x" + pair.encode().hex()).encode())
        dest = stage / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
    need((stage / "stock_c/link.c").is_file(), "Missing custom Bluetooth revision source")


def publish(folder, version, image, checksum):
    """Archive only a previously verified image, never an unrelated file."""
    need(revision(folder) == version, "VERSION changed during the build")
    manifest = folder / "firmware.sha256"
    target = folder / image.name
    old = None
    if manifest.exists():
        previous = manifest.read_text(encoding="ascii").strip()
        need(re.fullmatch(r"[0-9a-f]{64}  C3410_CSR_DG[0-9]{2}_update\.img", previous),
             "Invalid firmware.sha256")
        digest, name = previous.split()
        old = folder / name
        if old.exists():
            need(pipeline.digest(old.read_bytes()) == digest, "Previous image was modified")
    data = image.read_bytes()
    if target != old and target.exists():
        need(target.read_bytes() == data, "Refusing to replace an unrecognized image")
    target.write_bytes(data)
    need(pipeline.digest(target.read_bytes()) == checksum, "Custom image copy failed")
    if old and old != target and old.exists():
        old.rename(image.parent / old.name)
    manifest.write_text(f"{checksum}  {image.name}\n", encoding="ascii", newline="\n")
    print("Verified", target, checksum)


def build(args, report, output):
    version = revision(args.variant)
    pipeline.run(
        SimpleNamespace(**(vars(args) | {"mode": "stock", "variant": None, "check_only": True})),
        report,
        output,
    )
    import pr03_converter

    tools = args.toolchain.resolve()
    opts = SimpleNamespace(
        compiler=tools / "msys/work/install/gcc/bin/xap-local-xap-gcc.exe",
        binutils=tools / "msys/work/install/binutils/bin",
        reference=tools / "ref-abi",
        profile=args.profile.resolve(),
    )
    lock = pipeline.read_lock()

    def convert(directory):
        need(
            args.review == review_id(report), "Review ID differs. Inspect the Compare report first."
        )
        return pr03_converter.convert(tools / "gennvsimage.sdk", directory)

    with TemporaryDirectory() as tmp:
        variant = args
        if version:
            report["firmware_version"] = version
            stage_custom(args.variant, Path(tmp), version)
            variant = argparse.Namespace(**(vars(args) | {"variant": Path(tmp)}))
        result = pipeline.variant_build(
            variant, lock, opts, Layout(report, opts.reference), convert, report, output
        )
    pipeline.verify_lock(lock, tools)
    usage = report["layout"]
    print(
        f"XAP {usage['used_words']} of {usage['capacity_words']} words, {usage['padding_words']} padding."
    )
    report["review"] = review_id(report)
    print("Review ID", report["review"])
    if result is not None and not args.check_only:
        dest = output / (f"C3410_CSR_{version}_update.img" if version else "C3410_CUSTOM_experimental.img")
        with dest.open("xb") as f:
            f.write(result)
        need(dest.read_bytes() == result, "Candidate disk verification failed")
        if version:
            publish(args.variant, version, dest, report["package"]["image_sha256"])


def review_id(report):
    stamp = {
        k: report[k]
        for k in ("build_lock_sha256", "driver", "source_changes", "layout", "program_sha256")
    }
    return pipeline.digest(json.dumps(stamp, sort_keys=True).encode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("compare", "custom"), required=True)
    parser.add_argument("--variant", type=Path, required=True)
    parser.add_argument("--review")
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    root = Path(os.environ["LOCALAPPDATA"]) / "DropMix-Golden"
    args.toolchain = root / "stock-rebuild/PR03-toolchain"
    args.profile = root / "stock-rebuild/matching-c/PR03-source-build/PR03-factory.dpapi"
    now = datetime.now(UTC)
    out = root / "firmware-builds" / (now.strftime("%Y%m%dT%H%M%S.%fZ-layout-") + args.mode)
    out.mkdir(parents=True)
    print("Build folder", out, flush=True)
    report = {
        "status": "failed",
        "mode": args.mode,
        "created_utc": now.isoformat(),
        "check_only": args.check_only,
        "hardware_tested": False,
        "driver": {
            f: pipeline.digest(pipeline.source_bytes(Path(__file__).with_name(f)))
            for f in ("pr03_layout.py", "build_layout.ps1")
        },
    }
    try:
        build(args, report, out)
        report["status"] = "compared" if args.mode == "compare" else "verified"
    except (OSError, RuntimeError, ValueError, subprocess.SubprocessError, AssertionError) as exc:
        report["error"] = str(exc)
        raise SystemExit("Layout stopped. " + str(exc)) from exc
    finally:
        (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")


if __name__ == "__main__":
    main()
