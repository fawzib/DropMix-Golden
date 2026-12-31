# Locked C3410 PR03 firmware build

[The saved image](C3410_CSR_PR03_update.img) is the result of the verified C build. All 305,427 bytes match the factory asset distributed with the game, including the original line endings. The original firmware in the tracked game input was compared separately. No bytes from a user board were used.

| Control | Expected |
| --- | --- |
| PR03 image SHA-256 | `05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78` |
| Transfer SHA-256 | `710eed051e7cef219bea16a089b33a377326d6018e57ba8a7a84c2b9ba0cdb45` |
| Executable coverage | 355 XAP functions, 10 auxiliary and 6 I/O entries |
| Program | 17,589 words with the program header and both 8051 lengths |
| Application file | 19,088 records and 38,176 transfer bytes |
| Configuration | CSR build 84, 48 reconstructed words and 27 protected factory inputs |

## Start a build

From the NFC checkout, run [build.py](../../build.py) with uv. It maps filenames in the two flat source folders to the original paths in a temporary directory. Those paths still appear in the lock, source diffs and reports. Use the same filename in `firmware/custom/` to override a file in `firmware/stock_c/`. The locked tools and compiler settings stay unchanged.

[The driver](../../../tools/build_firmware.ps1) checks the [lock](build.lock.json) and its [digest](build.lock.sha256), then runs the [stock verifier](../../../tools/pr03_match.py). All modes recompile PR03 and compare the complete file after each of 371 cumulative substitutions. Stock and Custom also run the pinned converter on the stock build. This takes longer than Compare.

```powershell
uv run --offline firmware/build.py Stock -CheckOnly
```

Omit `-CheckOnly` to save a fresh stock image. Use `uv run --offline firmware/build.py Standalone` to run the [original standalone driver](../../../tools/build_pr03_c.ps1) for stock reproduction without any image input. Its pinned source, compiler settings and checks are unchanged. Use the driver above for locked comparisons and all new C variants.

## Make a variant

1. Leave [the XAP source](../../stock_c/README.md), [peripheral source](../../stock_c/8051.md), [original routines](../../stock_c/pr03_control.c), lock and reference image unchanged. Keep existing GD01 patch experiments separate.
2. Edit only the affected files in [the active custom folder](../../custom/README.md). Place each replacement directly in that folder. Unspecified files come from the verified originals.
3. For DG builds, follow the [custom workflow](../../custom/README.md#rebuild-offline). The layout driver stages sources automatically. For a fixed-size stock-layout experiment, pass a separate flat source-only folder as `$variant` to `uv run --offline firmware/build.py Compare -Fixed -Variant $variant`. Review the source diff and each affected function.

4. Record the actual purpose and expected set of changed functions in `changes.json` in the variant folder. For example, an isolated timer regression test used the following declaration.

```json
{
  "purpose": "Check a one-tick timer change in an offline build",
  "functions": ["xap.arm_scan"]
}
```

Use the names in the [function manifest](../../../tools/pr03_functions.sha256). Prefixes are `xap.`, `aux.` and `io.`. Review unexpected effects before changing the declaration. Never edit a stock digest to make a custom build pass.

5. Run the packaging check. Omit `-CheckOnly` only when a local experimental file is wanted.

```powershell
uv run --offline firmware/build.py Custom -Fixed -Variant $variant -CheckOnly
```

The [pipeline](../../../tools/pr03_pipeline.py) compiles the candidate in a temporary source tree with the same GCC flags, ABI transformations, fixed-address linker, peripheral compilers and XUV conversion. Custom requires a nonempty exact match between the declared and actual changed functions. The five non-program regions must remain byte-identical. The [SDK adapter](../../../tools/pr03_converter.py) regenerates the control tags for the changed data. It checks every address and word against the link and restores the canonical file layout. This driver keeps all original function boundaries, SDK addresses, 12 switch tables and region sizes.

## New or larger XAP functions

Use the [layout driver](../../../tools/build_layout.ps1) through `firmware/build.py Compare` and `Custom` when a change needs more room than its original XAP function. It runs the locked stock build first and reuses the verified compiler settings, ABI passes, switch checks and SDK packager. It uses the default local toolchain and profile paths listed below. For separate fixed-size experiments and 8051 work, pass `-Fixed -Variant $variant`.

**Stock has zero unassigned XAP words.** The application occupies 16,856 words from `0x02e5` through `0x44bc`. Free space by shortening existing C in the variant. Keep each addition small. The installed EEPROM's spare capacity is unknown. The build keeps all six region boundaries, the 17,589-word program, 38,176-byte transfer and 305,427-byte file fixed. It adds no section for RAM, constants or storage.

1. Copy only the affected `stock_c` files into your variant. Keep existing names and addresses. Declare new functions with ordinary C prototypes and a `custom_` prefix, without an address comment. Define each on a single signature line with the opening brace on the next line. A small helper in `firmware/custom/opt_extra.c` uses the locked size optimization. Declare it in the caller too, or share a header.
2. Run Compare and inspect the printed folder. Review `source.diff` and the `layout` section of `report.json`. Address ranges in that section use XAP words with the end excluded. `function_changes` uses the original physical ranges, including every shortened function whose space was reused.
3. Put those **stock** names in `changes.json` with the purpose of the change. The review ID separately covers the new functions, placements, source hashes, program, layout scripts and stock lock. Copy it from the inspected report. Repeat Compare after any change to those inputs.

```powershell
uv run --offline firmware/build.py Compare
# After reviewing the report and recording the expected stock ranges
uv run --offline firmware/build.py Custom -Review 'paste-the-reviewed-ID-here' -CheckOnly
```

Omit `-CheckOnly` to retain a verified experimental image locally. An unreviewed change stops packaging. This workflow has no board operations.

The [linker driver](../../../tools/pr03_layout.py) keeps all original entry addresses. A larger function gets a branch at its old address. Its complete body must fit in one gap. The linker places the largest bodies first and picks the smallest suitable gaps. It measures branch sizes again and requires a strict final link. Unused words become zero padding. Fragmented space may be unusable even when the total looks sufficient.

New helpers must be leaf functions with no stack frame. Changed routines cannot grow their frames or add calls except to those helpers. The checker rejects indirect calls in changed code. It preserves the control routines, switch owners, two sensitive event frames and both 8051 programs. These checks cover placement and ordinary compiler frames. Review pointer bounds, RAM use through existing interfaces, timing and interrupt behavior separately. Hardware recovery remains unproven.

[The offline regression](../../../tools/test_pr03_layout.py) shows an example with two shorter memory fills, a larger timer function and a two-word helper. Its one-tick timer change exists only in temporary test inputs.

## Read the evidence

Each run prints its own directory under `%LOCALAPPDATA%\DropMix-Golden\firmware-builds`. Review `report.json`, `stock.log`, and, for variants, `source.diff` and `candidate.log`. Ranges use zero-based byte offsets into the **binary transfer**, with the end excluded. The report separates source changes, actual program bytes and packaging changes. Compare writes no image. After validation, DG layout builds use `C3410_CSR_DGxx_update.img`. Unversioned experiments use `C3410_CUSTOM_experimental.img`. A successful build establishes the byte differences for that input. It makes no hardware, recovery or installation claim.

## Reproduce the environment

The lock pins 93 files from the verified source archive, the three additional build scripts, compiler options, Python and dependency versions, and the hashes of the 205 external toolchain files on this PC. Source hashes normalize CRLF to LF. Binary hashes always use raw bytes. The lock is a regression check. Its trust anchor is the reviewed Git revision.

* Use Python 3.14.6 via uv with cached pycparser 3.0 and Unicorn 2.1.4. The driver runs offline with isolated Python imports.
* The private tool directory is `%LOCALAPPDATA%\DropMix-Golden\stock-rebuild\PR03-toolchain`. It contains the local XAP GCC 4.3.4 build, MSYS runtime, XAP binutils, A05 reference files and the hash-checked SDK converter. The converter runs in emulation using virtual files. The manifest lists relative paths and digests. Use `-XapRoot` for a relocated copy with the same content.
* Keep the current user's `matching-c\PR03-source-build\PR03-factory.dpapi` under `%LOCALAPPDATA%\DropMix-Golden\stock-rebuild`. The optional `-FactoryProfile` argument selects another location on this account. Protect the profile and keep it separate from the repository. The factory configuration is checked as part of the complete, independent stock reconstruction. A bare checkout on another PC does not include this profile or the toolchain.
* The specific stock image is the sole firmware binary tracked here. Keep tool binaries, profiles, private reports and custom images out of Git. Preserve the original [target-specific assumptions](../../stock_c/README.md#before-changing-the-code), including the two reads of prior stack RAM.
