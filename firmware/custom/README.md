# Custom C3410 firmware

Edit DG firmware directly in this folder. For a file that is missing, copy it from [stock_c](../stock_c/README.md) under the same filename. Leave the remaining files in stock. The [build script](../build.py) restores the locked paths only in temporary storage.

**Keep development firmware on DG01 until the owner explicitly requests a different revision.** Identify experimental builds by SHA-256. Set the revision in [VERSION](VERSION) alone. Use `DG` and two digits. During a build, [get_database](link.c) receives the two packed words for that revision. At startup it changes the last four bytes of the Bluetooth Firmware Revision String in RAM before registering the GATT table. The original PR03 service data stays intact.

[clear_counts](reader.c) clears the last three contiguous 350-word card stacks with one 1,050-word call. The linker places the getter in space freed after `on_init`. The reader status words, five counts and card ranges retain their PR03 behavior in the offline replay.

## DG01 Board NFC

**Private preview, tested offline only.** Use the matching Golden APK. In Swaps, hold any print and choose **Board NFC**. The artwork and number identify the selected print even when a saved swap exists. Clear the other slots. Place one expendable tag in the center. Blue marks scanning. Choose **Review write**, check the old card if known and confirm the overwrite. Wait for amber and the on-screen prompt before pressing the physical DropMix button. Keep the tag still until the result. Retry starts a new scan. Exit or closing the panel cancels the session. An uncertain or partial write can leave the tag unusable.

| What Golden displays | Write attempt | Gameplay |
| --- | --- | --- |
| Mode 3 · [NXP ICODE ILT-M](https://www.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=14) | Replaces the public identifier on supported writable media | Candidate only. The chip has the separate User bank but the writer leaves it intact. |
| Mode 3 · [NXP ICODE ILT](https://www.nxp.com/docs/en/data-sheet/SL2S1402_SL2S1502_SL2S1602.pdf#page=14) | Same identifier operation | No User bank for the 32-byte detail request. |
| Mode 3 · Unknown model | Disabled | No inference from an incomplete read. |
| NFC-V · ISO 15693 | Experimental replacement of block 1 on a four-byte-block tag with addressed reads and lock status. May damage existing data. | Data only. No native playback. |
| No supported tag detected | Disabled | Empty and unsupported can look identical. The [reader limits](../TAGS.md) exclude Classic 1K and NTAG213/215/216. |

### Board and app contract

* [Golden](../../launcher/Golden.java) uses [BoardWriter](../../launcher/BoardWriter.java) only inside the panel. All numbered DG revisions can attempt detection with the normal updater present. Golden first probes D8. If two replies do not match, it tries the older D7 NFC-V protocol once. Only a reply with the expected format and current token selects the protocol. Older builds without a writer cannot arm a write. No phone radio or extra gameplay poll is needed.
* A request on GAME 2 contains D8, action, big-endian print and a four-byte token. The reply contains D8, status, old print, token and family (0 none, 1 NFC-V, 2 Mode 3, 3 ILT, 4 ILT-M). The board keeps tag serial numbers local. Action 1 probes with a fresh token one second after the previous result. The client discards stale replies and stops automatic checks during review. Action 2 arms the button. Only a fresh button event allows action 3. Action 4 exits. A lost connection or new session invalidates the attempt.
* [The firmware](opt_extra.c) reserves center words 50–174 while idle, leaving room for five native records. A pending game scan or a larger stack prevents admission. A game request can take over a queued panel timer. The private mask 0x104 cannot come from an ordinary byte mask. Preserve the old count, statuses, command and mask. Read the Mode 3 TID only in the panel. Fall back to the experimental NFC-V scan only there. A normal center inventory with cards can reclaim the scratch area.
* For a recognized Mode 3 model with initial PC high byte 28h or 30h, compare all 12 TID bytes and the original PC plus ten EPC bytes before writing. Use [BlockWrite](https://www.gs1.org/sites/default/files/docs/epc/epcglobal_hf_2_0_3-standard-20110905r3.pdf#page=82) on EPC words 6 down to 1, one word per command. Write the length last. The inferred image is PC 2800h, two zero bytes, the chosen print and six bytes from this tag's serial. This preserves physical identity. It does not duplicate an original's unique serial or User data. No lock changes.
* Status 15 requests a fresh field cycle. The next action 3 can only verify the TID and full expected PC plus 10 bytes. Status 5 means data matched. The game must still validate the card. On NFC-V the board compares UID and block and verifies the four-byte DG record in the same attempt. Failure never triggers a second write. A radio restoration error ends the session and asks for a manual restart. Do not reuse an unverified tag without checking it.

### DG01 NFC offline runs

The NFC build reuses the DG01 label. Its Bluetooth revision differs from the previous DG04 experiment by a single program byte in `get_database`. The other four changed transfer bytes are in the image header. The [change list](changes.json), 161 stock ranges, entry addresses, branches, padding and all 76 helper paths match the DG04 review. PR03 stays fixed. The separate Golden 2.0 build uses the same DG01 firmware bytes.

* Review ID `0586522525d334a4e9f775e5e4f2ca48325d97a4711937c2efdc2fcd5842a5bc`
* Image SHA-256 `823fbb7b8bcbea10bf330c8307fee26bd7302587ae59253f00e53c7815e858f2`
* Stock check `20261231T043314.215789Z-stock`
* Compare `20261231T043413.562798Z-layout-compare`
* Custom check `20261231T043550.566360Z-layout-custom`
* Saved image and previous DG04 archive `20261231T043735.067740Z-layout-custom`

The following private replays use the saved image, simulated radio and Android callbacks. The controller test covers both protocols, seven DG labels, a build that echoes only the command and the PR03 refusal. The original game replay uses synthetic tag records.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$run = "$base/20261231T043358.732320Z-dg01-nfc"
$saved = "$base/20261231T043735.067740Z-layout-custom"
$image = "$saved/C3410_CSR_DG01_update.img"
uv run --offline --python 3.14.6 python -B "$run/native.py" $saved
foreach ($name in 'trace','timing','replay','m3','more','legacy') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$run/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/stock_play_check.py" $saved $image
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/preview_check.py" $saved $image
uv run --offline --python 3.14.6 --with unicorn==2.1.4 python -B "$run/lights.py"
uv run --offline python -B "$run/verify_apk.py" output/Firmware-DG01-nfc-1.3.1/DropMix-Golden.apk
```

### DG04 offline runs

Historical build. The following commands refer to the previous DG04 snapshot.

The approved [change list](changes.json) covers 161 PR03 functions. The link uses 16,186 of 16,856 XAP words. There are 670 padding words across 136 gaps. All 76 helper paths passed the frame check. The transfer differs by 11,942 program bytes and four header bytes. Both 8051 programs and non-program regions match stock. Only the existing custom image and its checksum are bundled alongside the unchanged stock path.

* Review ID `6b18c05b322612a5c859a0b0d0906111381453d3fe5d4c461915a2251ca25e79`
* Image SHA-256 `859ade6ea9f4a9ce5fbc08045ce02fed98d1e63b714db5374e848c5ebeb12c9f`
* Stock check `20261231T033044.427412Z-stock`
* Compare `20261231T034953.422914Z-layout-compare`
* Custom check `20261231T035226.047807Z-layout-custom`
* Saved build and DG03 archive `20261231T035324.492232Z-layout-custom`
* Private fixtures, old source snapshot and signed preview verification `20261231T033211.697237Z-dg04-play`

From the NFC checkout on the engineering PC, with the matching sources and preview still present, run the following. Fixtures substitute the radio, scheduler services and Android Bluetooth callbacks. The game check uses the real ARM64 parser with modeled app services and Mode 3 identifiers produced by the linked writer. See the [engineering log](../ENGINEERING.md) for results and outstanding physical tests.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$run = "$base/20261231T033211.697237Z-dg04-play"
$saved = "$base/20261231T035324.492232Z-layout-custom"
$image = "$saved/C3410_CSR_DG04_update.img"
uv run --offline --python 3.14.6 python -B "$run/native.py" $saved
foreach ($name in 'trace','timing','replay','m3','more') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$run/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/preview_check.py" $saved $image
uv run --offline --python 3.14.6 --with unicorn==2.1.4 python -B "$run/lights.py"
uv run --offline python -B "$run/verify_apk.py" output/Firmware-DG04-preview-1.3.1/DropMix-Golden.apk
```

## DG03 board NFC

Historical protocol. Use the DG04 instructions above for the current preview.

**Offline candidate.** DG03 builds on the optimized DG01 image with SHA-256 starting `ff33a14a`. The matching Golden client is required. The existing tablet preview does not implement this protocol. Boot, timing, radio operation, writes and recovery have not been tested on hardware.

**Keep gameplay isolated.** The [reader](opt_extra.c) accepts NFC-V only through a Board NFC probe or commit. The private center mask `0x104` cannot arrive as a one-byte game mask. Silent game slots return the DG01 no-card result. There is no second inventory, mode switch or generated game record. A written tag can be checked from Board NFC. It will not play automatically in a game.

In the matching development client, hold a card in Swaps and open **Board NFC**. The card face and selected print stay visible. Clear the slots and place a single expendable NFC-V tag in the center. **Check board** requests a scan with print zero, which cannot be armed. **Write with board** requests a fresh preview. Confirm the overwrite in the app, then press the physical DropMix button. Leave the tag still until readback finishes. A failed attempt can be retried with a new preview or closed. An unverified write may have changed the tag. A failed radio restore calls for a power cycle.

**Media limits.** Use a dedicated ISO 15693 tag with an eight-byte UID and four-byte blocks supporting addressed Read Single Block with Option (block security status). Block 1 must be writable for a copy. Only that block is replaced, even on used tags. Its bytes are ASCII `DG` and the big-endian two-byte printed CTI. This can invalidate existing NDEF or other contents. There is no tag formatting, full wipe, change of UID, lock operation, password operation or copying of assets. The new record differs from the [separate GD01 prototype](../TAGS.md). Factory PR03, DG01 and phone NDEF writers do not implement it. NFC-A tags such as MIFARE Classic and NTAG21x are outside the documented radio modes. Native Mode 3 originals keep their existing read path. DG03 has no Mode 3 write operation.

### Implementation and test boundary

* Board NFC reserves center words 50 through 122 while the session is active. It declines a preview if more than five native records are present. A native center response cancels the session before reusing that space. Ordinary buttons skip the writer helper outside a session. Small dispatch checks remain, so matching call sequences do not prove identical timing.
* The board saves settings 2Ch through 39h, selects 00/00, uses the experimental high-rate antenna profile and requests 07/07 on return. It checks each restored setting, clears the FIFO and IRQ state and suppresses success on failed cleanup. The [bounded wait](bus.c) runs only during the explicit D7 transfer. Normal transfers retain the original wait loop. No failure requests a reboot.
* The [Golden client](../../launcher/BoardWriter.java) checks the live revision and normal update service before using GAME command 0002cfd4 on DG02 or later. The eight-byte request carries D7, operation, unsigned print and a four-byte session token. Operations 1 through 4 are probe, arm, commit and cancel. Replies carry D7, status, previous DG print or zero, and the same token. Only a button event after arming permits a commit. A cancel, a new connection or a native A6 request invalidates the session. No timer or failed attempt can send a second write. No new Bluetooth attributes, update paths or light patterns are installed.
* On commit the board compares a fresh eight-byte UID and four-byte block against the preview. It sends one addressed write and verifies all four bytes with an independent addressed read. Silence, collisions, short frames, locked blocks, changed targets, uncertain writes and failed restoration never produce a verified result.
* The [DG layout audit](../../tools/pr03_layout.py) follows each helper call from the final link. Only `incoming` and `scan_slot` can share their stack budgets with framed helpers. The only allowed external calls from the radio helpers are the existing register I/O entries. The checker proves the original PR03 path to each, limits the cumulative frames to 14 words before register I/O and rejects recursion. Other callers retain the frame-free leaf rule. The stock lock and compiler inputs are unchanged.

### DG03 local runs

The [reviewed changes](changes.json) cover 160 PR03 ranges. The link uses 15,949 of 16,856 XAP words with 907 padding words across 145 gaps. There are 11,643 program byte differences and four header byte differences from PR03. Both 8051 programs and all five non-program regions match PR03.

* Review ID `40eef956c0e35614377e814b5550d3375acda90aa0efaa52167c69ac075493fe`
* Image SHA-256 `2bd45239082f829477f52dbcba55679f680f4e1a8c250643d64ad043954a3f82`
* Compare `20261231T031148.897409Z-layout-compare`
* Custom check `20261231T031255.716380Z-layout-custom`
* Saved build `20261231T031421.090053Z-layout-custom`
* Tests and DG02 backup `20261231T030701.462316Z-dg03-game`

Run the local regressions from the NFC checkout. The XAP replay uses modeled register I/O, interrupts, Bluetooth and tags. The Java test uses the real client with simulated Android callbacks. Keep `game_state=4` for connected scans and compare to the optimized DG01 trace. DG02 serves as the regression control.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$run = "$base/20261231T030701.462316Z-dg03-game"
$report = "$base/20261231T031148.897409Z-layout-compare"
$image = "$base/20261231T031421.090053Z-layout-custom/C3410_CSR_DG03_update.img"
uv run --offline --python 3.14.6 python -B "$run/trace.py" "$base/20261230T234812.746364Z-layout-compare" "$base/20261231T023034.373856Z-dg02-tag/previous/C3410_CSR_DG01_update.img" DG01
uv run --offline --python 3.14.6 python -B "$run/trace.py" "$base/20261231T025651.424821Z-layout-compare" "$run/previous/C3410_CSR_DG02_update.img" DG02
uv run --offline --python 3.14.6 python -B "$run/trace.py" $report $image DG03
uv run --offline --python 3.14.6 python -B "$run/replay.py" $report $image
uv run --offline --python 3.14.6 python -B "$run/loop.py" $report $image
uv run --offline --python 3.14.6 python -B "$run/native.py" "$base/20261231T031255.716380Z-layout-custom"
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/game_check.py"
```

## DG02 board NFC

Superseded offline build. DG02 attempted a passive NFC-V scan after a silent native slot and could supply a game record. The original tests ran native scans outside connected play. The connected regression above detected five additional NFC-V inventories on an empty five-slot sweep. See `$run/previous/README.md` for its historical protocol, checksums and commands.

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

When an older DG01 is already installed, Golden may show **Matches Custom** for the revision. Use **Update anyway** to reinstall the bundled image after deciding to test a new build. Confirm the running build through its supported operations. The revision alone cannot identify the binary.

The app decides whether an update is newer. [Golden's Android comparison](../../tools/firmware_versions.c) accepts the C3410 prefix with a decimal PR revision or a two-digit DG revision. The DG family ranks above PR. Within a family the greater number wins. The manual stock selection remains separate. The stock app still uses its original PR-only rule.

## Development APK input

The private Golden 2.0 candidate is `output/2.0/DropMix-Golden.apk`. Its DG01 build repeated the reviewed check and reproduced the image SHA-256 above. See the [build record](../ENGINEERING.md#golden-20-with-dg01--2026-12-31-utc).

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

The game check uses the original input and Golden 1.3.1 from the main checkout. The historical images in this section all report DG01. The app treats equal versions as the same revision. Use the image checksum to distinguish them. No installation or release is part of this check.
