# Custom C3410 firmware

Edit DG firmware directly in this folder. For a file that is missing, copy it from [stock_c](../stock_c/README.md) under the same filename. Leave the remaining files in stock. The [build script](../build.py) restores the locked paths only in temporary storage.

Set the revision in [VERSION](VERSION) alone. Use `DG` and two digits. During a build, [get_database](link.c) receives the two packed words for that revision. At startup it changes the last four bytes of the Bluetooth Firmware Revision String in RAM before registering the GATT table. The original PR03 service data stays intact.

[clear_counts](reader.c) clears the last three contiguous 350-word card stacks with one 1,050-word call. The linker places the getter in space freed after `on_init`. The reader status words, five counts and card ranges retain their PR03 behavior in the offline replay. No writer, new card support or GD01 code is included.

## Rebuild offline

From the NFC checkout, keep the stock lock intact and follow the [layout review](../baselines/PR03/README.md#new-or-larger-xap-functions). The layout builder defaults to this folder and stages the sources automatically.

```powershell
uv run --offline firmware/build.py Stock -CheckOnly
uv run --offline firmware/build.py Compare
```

Inspect `source.diff` and `report.json` in the printed folder. Check the declared functions in [changes.json](changes.json), placement, stack frames, padding and changed transfer ranges. Copy the reviewed ID from this run. Repeat Compare after a revision, source or tool change.

```powershell
$id = Read-Host 'Reviewed Compare ID'
uv run --offline firmware/build.py Custom -Review $id -CheckOnly
uv run --offline firmware/build.py Custom -Review $id

uv run --offline --python 3.14.6 python -B tools/test_dg.py
```

Compare and `-CheckOnly` leave the saved files alone. The verified Custom build writes `C3410_CSR_DGxx_update.img` and [firmware.sha256](firmware.sha256) here and keeps the previous revision in the local run history. Track the checksum with the source. Keep the image outside Git. The [replay](../../tools/test_dg.py) checks the active image against this folder's version and checksum. To replay an archived build, pass the image path with its own `VERSION` and `firmware.sha256` alongside it. On this PC the original DG01 is available with this command.

```powershell
$original = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds/20261230T224728.403161Z-dg01-adoption/previous/C3410_CSR_DG01_update.img"
uv run --offline --python 3.14.6 python -B tools/test_dg.py $original
```

## Version handling

The app decides whether an update is newer. [Golden's Android comparison](../../tools/firmware_versions.c) accepts the C3410 prefix with a decimal PR revision or a two-digit DG revision. The DG family ranks above PR. Within a family the greater number wins. The manual stock selection remains separate. The stock app still uses its original PR-only rule.

## Development APK input

The [APK builder](../../builder/Builder.java) reads this folder's `VERSION`, verifies the filename and SHA-256, and bundles `assets/firmware/custom.img` and `assets/firmware/custom.sha256`. The [Firmware screen](../../launcher/Firmware.java) verifies the bytes again and uses the checked revision for the label and board comparison. Stock uses the PR03 asset in Unity. The repository root `VERSION` controls the app release separately.

The [board test](../HANDOFF.md#custom-revision-test) used the original DG01. This optimized build has only been tested offline. Boot, live timing, loader acceptance and independent recovery remain unverified for this image.

## Optimized DG01

The 156 size optimizations freed 1,776 words. The final-poll and initial reader changes used 10 words. The packet changes freed 9, leaving **1,789 spare words (3,578 bytes)** including DG01's original 14. The largest of 157 gaps holds 101 words (202 bytes). The file remains 305,427 bytes and the transfer remains 38,176 bytes. Both 8051 programs and all five non-program regions match PR03.

[The size-optimized C group](opt_extra.c) holds the routines moved from the original compilation group. The original [peripheral wait loop](bus.c) keeps its polling cadence. `peripheral_pack` and `check_bits` keep temporaries inside their allocated frames. The [change list](changes.json) covers all 158 stock ranges, including the two existing DG01 changes.

The replay reads the stock entry points and detects the location and size of `get_database` and `clear_counts` in the selected image. It follows relocation branches, checks for complete routines within the stock layout and reports sizes in XAP words. It checks two Bluetooth registrations, all 281 table words, the stack, card ranges and guards. Size and placement changes need no test edits. New behavior or unsupported XAP instructions still need review.

### Verified build record

* Review ID `5840fe116d414f2256f8ff15fc31f65d235e80e73c8c6db3df546d8a79a43a84`
* Image SHA-256 `ff33a14a19d6c8664d2b7164036d057a5c263aeb56b6e88bd99e78a243a686e3`
* The three packet routines differ from the previous DG01 by 291 program bytes. Relative to PR03, 11,372 program bytes and four SDK header bytes differ. The [change list](changes.json) still covers 158 stock ranges.
* [Packet and game checks](../ENGINEERING.md#dg01-stack-reports--2026-12-30) cover the final IRQ sample, 437 synthetic stack scenarios per image and the original and Golden ARM64 handlers. A5 reads IDs directly from the scan, preserving A4 and subsequent A5 requests. Nine IDs now end with one data byte. The linker places `copy_packet` in padding after `set_result`. There is no extra card buffer or stack growth.

The local runs are under `%LOCALAPPDATA%/DropMix-Golden/firmware-builds`. The packet run contains the prior source and image in `previous/`, the byte ranges in `drift.json` and the test results. Keep the [checksum](firmware.sha256) in Git and the image local.

| Check | Local run folder |
| --- | --- |
| Stock | `20261230T234404.742142Z-stock` |
| Compare | `20261230T234812.746364Z-layout-compare` |
| Custom check | `20261230T234916.079972Z-layout-custom` |
| Saved build | `20261230T235040.533795Z-layout-custom` |
| Packet tests and prior DG01 | `20261230T234404.742142Z-dg01-packets` |
| Original DG01 archive | `20261230T224728.403161Z-dg01-adoption` |

To repeat the reader tests on this PC, use the exact reviewed images.

```powershell
$run = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds/20261230T234404.742142Z-dg01-packets"
uv run --offline --python 3.14.6 python -B "$run/stack_check.py"
uv run --offline --python 3.14.6 python -B "$run/scan_cases.py"
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/game_check.py"
```

The game check uses the original input and Golden 1.3.1 from the main checkout. The custom builds all report DG01. The app treats equal versions as the same revision. Use the image checksum to distinguish them. No installation or release is part of this check.
