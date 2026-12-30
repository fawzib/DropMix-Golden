# Rebuild the C3410 PR03 firmware from C

**Result on 2026-12-30** - All 355 XAP functions and all 16 entries on the two 8051s compile to the original instructions. The rebuilt factory image matches all 305,427 bytes. This is an offline stock control. No custom features are enabled.

## Locked firmware workflow

Use [the PR03 baseline and variant guide](../../baselines/PR03/README.md) for the checked Git workflow. Run `./tools/build_firmware.ps1 -Mode Stock -CheckOnly` to compile against the repository reference and validate the toolchain. Make all new firmware edits in a separate source variant. The standalone command below retains the original image-independent stock reconstruction.

## Build on this PC

From the NFC worktree or the root of the extracted source archive, run this in PowerShell.

```powershell
.\tools\build_pr03_c.ps1
```

[The build script](../../../tools/build_pr03_c.ps1) writes a new verified `C3410_CSR_PR03_update.img` in a dated subdirectory of `%LOCALAPPDATA%\DropMix-Golden\stock-rebuild\matching-c`. It prints the path and SHA-256. Use `-CheckOnly` to skip writing the file or `-OutputFile` to choose a new file in an existing directory. A mismatch stops the build. Existing files are never overwritten.

**No original firmware image is needed to build.** The inputs are the C sources, the local XAP GCC 4.3.4 toolchain, A05 reference files, Python with pycparser 3.0 in the uv cache, and a private Windows-protected factory configuration. `XAP-root.txt` in the matching-c folder identifies the toolchain on this PC. To select another copy, pass `-XapRoot` with the directory containing `msys` and `ref-abi`.

The protected file is `%LOCALAPPDATA%\DropMix-Golden\stock-rebuild\matching-c\PR03-source-build\PR03-factory.dpapi`. It holds 27 factory words from the verified stock package, preserved once under the current Windows account. It contains no executable instructions or live board data. The [profile loader](../../../tools/pr03_profile.py) restores the four fields at their CSR build 84 offsets. They are a three-word Bluetooth address, eight application words and two eight-word Bluetooth roots. The public SDK defaults differ for all four groups.

Keep this private input with the Windows account that protected it. The ZIP excludes it, all binaries, the SDK and the assembly listings. The ZIP alone on a different machine cannot reproduce the file. The build fails if the profile is missing, damaged or inaccessible. `-FactoryProfile` selects another location for the same protected file. No generated substitutes are used.

For an additional byte-by-byte comparison after every function, use the optional audit command with a verified firmware path.

```powershell
.\tools\build_pr03_c.ps1 -CheckOnly -ReferenceImage $image
```

## Coverage

XAP addresses below are inclusive. One word is 16 bits.

| Location | Purpose | Compiled from C |
| --- | --- | ---: |
| `02e5..056c` | SDK prefix | 648 / 648 words |
| `056d..137d` | Startup, connection and settings | 3,601 / 3,601 words |
| `137e..301b` | Reader, game, reports, lights and buttons | 7,326 / 7,326 words |
| `301c..44bc` | Support and SDK routines | 5,281 / 5,281 words |
| [Auxiliary 8051](../stock_8051/auxiliary.c) | Event polling and nine handlers | 912 / 912 bytes |
| [I/O 8051](../stock_8051/io.c) | Vectors, initialization and transfers | 534 / 534 bytes |

This accounts for 35,158 executable bytes. Eight A05 header words and two peripheral length words complete the 35,178-byte program region. The update does not include the board's on-chip ROM.

## Source guide

* [events.c](events.c), [settings.c](settings.c) and [link.c](link.c) cover boot, saved settings, Bluetooth events and timers.
* [bus.c](bus.c), [reader.c](reader.c) and [inventory.c](inventory.c) cover peripheral messages, scans and slot selection.
* [game.c](game.c), [reports.c](reports.c) and [packets.c](packets.c) process requests and format replies. [display.c](display.c) and [startup.c](startup.c) handle lights, buttons and timing.
* [pr03_control.c](../pr03_control.c) contains the original 19 C routines. The `opt_` files cover SDK routines and callbacks compiled for size. A header comment such as `/* 15a4 */` gives an entry address. Data addresses use a separate address space.
* The [8051 guide](../stock_8051/README.md) describes both specialized compilers and their register declarations.

## What the check proves

1. [The verifier](../../../tools/pr03_match.py) checks the pinned layout and compares each compiled and linked function with its [independent stock SHA-256](../../../tools/pr03_functions.sha256). The 355 XAP and 16 peripheral entries cover all instructions. All 12 compiler-generated switch tables must match.
2. It builds eight program header words from the A05 SDK, packs both peripheral lengths and programs and appends the XAP code. It verifies the complete program hash before using the protected profile. It builds 1,445 data words and fills the remaining 27 configuration positions from that profile.
3. The packager calculates the offsets and lengths for the six regions. It retains the seven fixed stock control tags verified against the SDK converter. It verifies the 38,176-byte transfer hash and the full 305,427-byte image hash, then repacks and checks all six XUV regions. The separate SDK converter run independently regenerated the control header and matched all 19,088 records without a firmware input.
4. With `-ReferenceImage`, an additional in-memory audit substitutes each function and switch table into a copy of the original. All 371 cumulative states must match the entire file. The independently packaged result must also match the reference.
5. The expected file SHA-256 is `05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78`. The output guard checks the hash before writing and reads the file back.

## Before changing the code

The names, types and purposes are inferred. A matching build establishes the emitted instructions for this exact toolchain. It cannot prove that the original authors used these names, that unknown hardware behaves as inferred or that a change is safe.

* [events.c](events.c) uses two explicit [six-word XAP frame views](events.h). In `link_connected`, the pointer for `load_changed_config` comes from the previous contents of Y+2. In `init_settings`, the storage call spans the random word at Y+3 and the previous contents of Y+4. The routine writes its return value to Y+4 only afterwards. [The bounded replay](../../../tools/test_pr03_frames.py) varied prior RAM and observed both changes. The stubs model external calls and cannot establish which values a real board supplies. These are target-specific memory accesses. Preserve the layout until real hardware evidence warrants a deliberate behavior change.
* [opt_client.c](opt_client.c) reloads the saved record pointer from Y+2 in a specific frame. Several callbacks also use the caller's frame. Recheck the frame layout after any edit.
* [The return extension](../../../tools/pr03_rom_abi.py) implements non-local returns into ROM. Its separate frame optimization folds redundant register copies for direct frame access in the events module. [The packet register pass](../../../tools/pr03_packet_regs.py) changes the allocation of a temporary for ordinary memory objects in one callback. Both run on compiler-generated assembly before assembly and linking. The delay in [pr03_control.c](../pr03_control.c) emits eight inline timing instructions. [bus.h](bus.h) defines a single `nop` used at four timing sites.
* The stock wait in [peripheral_finish](bus.c) never decrements its limit. This build preserves that behavior. Keep experiments and the existing GD01 patch work separate from the stock comparison.

## Regression tests

Set `PR03_CC`, `PR03_BINS`, `PR03_SDK`, `PR03_REFERENCE` and `PR03_FACTORY_PROFILE` to the compiler, XAP binutils directory, A05 reference root, a verified image and the protected profile. The freshly built image works for these tests. Run from the root.

```powershell
$env:PYTHONPATH = (Resolve-Path .\tools).Path
uv run --offline --with pycparser==3.0 python -B -m unittest test_pr03_match test_pr03_rom_abi test_pr03_frames test_pr03_packet_regs test_pr03_aux_c test_pr03_io_c
```

The source-only ZIP skips one historical cross-check against the old XAP listing. The pinned boundaries and full image comparisons still run. No tests transfer firmware to hardware.
