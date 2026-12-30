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

Use PowerShell from the NFC checkout. [The driver](../../../tools/build_firmware.ps1) checks the [lock](build.lock.json) and its [digest](build.lock.sha256), then runs the [stock verifier](../../../tools/pr03_match.py). All modes recompile PR03 and compare the complete file after each of 371 cumulative substitutions. Stock and Custom also run the pinned converter on the stock build. This takes longer than Compare.

```powershell
.\tools\build_firmware.ps1 -Mode Stock -CheckOnly
```

Omit `-CheckOnly` to save a fresh stock image. The original [standalone command](../../../tools/build_pr03_c.ps1) remains available for stock reproduction without any image input. Its pinned source, compiler settings and checks are unchanged. Use the driver above for locked comparisons and all new C variants.

## Make a variant

1. Leave [the XAP source](../../probe/stock_c/README.md), [peripheral source](../../probe/stock_8051/README.md), [original routines](../../probe/pr03_control.c), lock and reference image unchanged. Keep existing GD01 patch experiments separate.
2. In a new folder under `firmware/custom`, copy only the C or header files you intend to change. Mirror their paths relative to `firmware/probe`. Valid paths are `stock_c/<file>`, `stock_8051/<file>` and `pr03_control.c`. Unspecified files come from the verified originals. Other than `README.md` and `changes.json`, unknown files stop the build.
3. Compare your edits, review the source diff and check every affected function. The following example creates an unchanged copy to start from. Edit that copy before the comparison.

```powershell
$variant = '.\firmware\custom\my-change'
New-Item -ItemType Directory -Path "$variant\stock_c"
Copy-Item .\firmware\probe\stock_c\reader.c "$variant\stock_c\reader.c"
.\tools\build_firmware.ps1 -Mode Compare -Variant $variant
```

4. Record the actual purpose and expected set of changed functions in `changes.json` inside the variant folder. For example, an isolated timer regression test used the following declaration.

```json
{
  "purpose": "Check a one-tick timer change in an offline build",
  "functions": ["xap.arm_scan"]
}
```

Use the names in the [function manifest](../../../tools/pr03_functions.sha256). Prefixes are `xap.`, `aux.` and `io.`. Review unexpected effects before changing the declaration. Never edit a stock digest to make a custom build pass.

5. Run the packaging check. Omit `-CheckOnly` only when a local experimental file is wanted.

```powershell
.\tools\build_firmware.ps1 -Mode Custom -Variant $variant -CheckOnly
```

The [pipeline](../../../tools/pr03_pipeline.py) compiles the candidate in a temporary source tree with the same GCC flags, ABI transformations, fixed-address linker, peripheral compilers and XUV conversion. Custom requires a nonempty exact match between the declared and actual changed functions. The five non-program regions must remain byte-identical. The [SDK adapter](../../../tools/pr03_converter.py) regenerates the control tags for the changed data. It checks every address and word against the link and restores the canonical file layout. A future layout change will need a separate review of placement, jump tables and size constraints. This driver supports only the current function boundaries, SDK addresses, 12 switch tables and region sizes.

## Read the evidence

Each run prints its own directory under `%LOCALAPPDATA%\DropMix-Golden\firmware-builds`. Review `report.json`, `stock.log`, and, for variants, `source.diff` and `candidate.log`. Ranges use zero-based byte offsets into the **binary transfer**, with the end excluded. The report separates source changes, actual program bytes and packaging changes. Compare writes no image. Custom uses `C3410_CUSTOM_experimental.img` only after validation. A successful build establishes the byte differences for that input. It makes no hardware, recovery or installation claim.

## Reproduce the environment

The lock pins 93 files from the verified source archive, the three additional build scripts, compiler options, Python and dependency versions, and the hashes of the 205 external toolchain files on this PC. Source hashes normalize CRLF to LF. Binary hashes always use raw bytes. The lock is a regression check. Its trust anchor is the reviewed Git revision.

* Use Python 3.14.6 via uv with cached pycparser 3.0 and Unicorn 2.1.4. The driver runs offline with isolated Python imports.
* The private tool directory is `%LOCALAPPDATA%\DropMix-Golden\stock-rebuild\PR03-toolchain`. It contains the local XAP GCC 4.3.4 build, MSYS runtime, XAP binutils, A05 reference files and the hash-checked SDK converter. The converter runs in emulation using virtual files. The manifest lists relative paths and digests. Use `-XapRoot` for a relocated copy with the same content.
* Keep the current user's `matching-c\PR03-source-build\PR03-factory.dpapi` under `%LOCALAPPDATA%\DropMix-Golden\stock-rebuild`. The optional `-FactoryProfile` argument selects another location on this account. Protect the profile and keep it separate from the repository. The factory configuration is checked as part of the complete, independent stock reconstruction. A bare checkout on another PC does not include this profile or the toolchain.
* The specific stock image is the sole firmware binary tracked here. Keep tool binaries, profiles, private reports and custom images out of Git. Preserve the original [target-specific assumptions](../../probe/stock_c/README.md#before-changing-the-code), including the two reads of prior stack RAM.
