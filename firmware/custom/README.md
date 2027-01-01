# Custom C3410 firmware

Edit DG firmware directly in this folder. For a file that is missing, copy it from [stock_c](../stock_c/README.md) under the same filename. Leave the remaining files in stock. The [build script](../build.py) restores the locked paths only in temporary storage.

**Keep development firmware on DG01 until the owner explicitly requests a different revision.** Identify experimental builds by SHA-256. Set the revision in [VERSION](VERSION) alone. Use `DG` and two digits. During a build, [get_database](link.c) receives the two packed words for that revision. At startup it changes the last four bytes of the Bluetooth Firmware Revision String in RAM before registering the GATT table. The original PR03 service data stays intact.

[clear_counts](reader.c) clears the last three contiguous 350-word card stacks with one 1,050-word call. The reader status words, five counts and card ranges retain their PR03 behavior in the offline replay.

## DG01 dual reader

**Private preview, 2027-01-01.** This [interrupted scan build](../ENGINEERING.md#dg01-panel-recovery) retains [one-tap mode confirmation](../ENGINEERING.md#dg01-mode-confirmation), [diagnostic replies](../ENGINEERING.md#clone-card-reply-logging), the [Swaps and light update](../ENGINEERING.md#swaps-playback-and-center-light) and [automatic recovery](../ENGINEERING.md#dg01-automatic-reader-recovery). Use [the checksum](firmware.sha256) to distinguish it from earlier DG01 images. One-tap switching still needs a physical test.

**About → Logging** starts off. It records app errors and board events locally, including failed Mode 3 replies. Turning it off deletes both files immediately. Retrieve them first. Earlier DG01 builds return decoded status only. Raw replies require the matching image on the board. For an intentional update with fresh batteries, use **Swaps → Firmware → Reflash custom** and check for **Transfer complete**. The revision label alone cannot distinguish these builds. Never test a write on an original card.

**After a reader error**, let the game or Clone Card scan again. This preview retries reader setup automatically. If a write was interrupted, use **Scan again** to check the tag. The board never retries the write. If every slot stays silent, clear the board and try one original in Freestyle. Persistent hardware faults or older previews may still require a power cycle.

In **Swaps → Firmware → Switch gameplay mode**, tap a mode once and wait for **Active**. **Saved** shows the local preference. **Active** appears after the connected board confirms it. The board starts each game connection in Maximum Performance. Golden applies Extended Compatibility to the connected board. D8 actions 8 and 9 select the modes outside a writer session. Only the corresponding one-byte B8 or B9 reply confirms the choice. The next command read returns that reply even if A1–A6 arrive first. Later reads echo the latest command. Another D8 or a new game connection clears an unread reply. A D8 echo leaves the selection unconfirmed. A1 and A3 masks keep their original meaning.

| Mode | Work per selected slot |
| --- | --- |
| **Maximum Performance** (default) | Original Mode 3 inventory at `07/07` (212 kbps). No extra radio polls, speed probes or changes to low-power detection. |
| **Extended Compatibility** | Mode 3 first, then ISO 15693 high rate at `00/00` (about 26.5 kbps), including occupied slots so a second family can join a stack. Expect extra latency. A6 detail reads remain Mode 3. |

In **Swaps**, long-press a card to see its details, then choose **Clone Card**. The writer checks both families in either setting on a capable board. In this build, both sides of slot 3 flash blue while the panel polls an empty center. Wait for the scan result before relying on a color. Use one expendable tag alone in the center. **Review write** is read-only. **Confirm overwrite** can destroy previous data. Keep the tag still until readback. No button press or automatic retry. After a verified NFC-V write, choose **Enable Extended Compatibility**. Golden shows **Extended Compatibility enabled** once the board confirms the mode. Verification only checks the requested data.

| Writer target | Required operations |
| --- | --- |
| ICODE ILT and ILT-M | Same full TID and prior identifier, six EPC words in order 6 to 1, separate verification. The [diagnostics](#board-and-app-contract) still apply. Leave the tested locked original alone. |
| ISO 15693 / NFC-V, including compatible untested models | Eight-byte UID, Stay Quiet and Reset to Ready, addressed read of four-byte user block 1 with security status. The board can read a locked copy. Writing requires an unprotected block accepting addressed Write Single Block. Only block 1 changes, to `44 47` and the big-endian print number. Existing data such as NDEF may be damaged. |
| Unknown Mode 3 model, ambiguous reply, missing protection information or detected stack | No approval. [MIFARE Classic, NTAG21x and legacy EPC UID](../TAGS.md) have no writer here. |

D8 action 7 opts into the combined probe. A busy reader returns zero and Golden retries the combined probe. Only a one-byte D8 echo at initial discovery allows the older action 5. A review never switches protocols. Action 6 must approve the same print and token before action 3. The writer rechecks for another family and compares the reviewed tag and old data. NFC-V uses family 1, reads back immediately and requires status 5. Mode 3 retains status 15 before its verification-only action 3. Gameplay uses native scans during a writer session. Clear all slots before leaving the panel.

**Interrupted scans.** Gameplay keeps the scheduled scan. If it displaces a center probe, Golden can scan again. A displaced commit or verification stops with an unconfirmed result. Inspect the tag before any new approval. A failed native inventory launch or an incomplete NFC-V receive interrupt cannot establish an empty field.

If Exit was lost, the next mode check can cancel the released panel only on the same game connection and with the same session token. Golden retries the mode once after the cancellation succeeds. A clean exit preserves Maximum Performance confirmation. A new connection discards the old session. See the [review and offline test evidence](../ENGINEERING.md#dg01-panel-recovery).

### Stacks and limits

The [reader](opt_extra.c) uses one-slot inventory with a UID mask. On collision it narrows the mask one bit at a time, up to 56 bits. After an addressed read it silences that tag and starts again to find weaker replies. This fits the existing FIFO without a 16-window inventory queue. The limit is 256 inventory requests per selected slot, with **35 records shared between families**. Overflow, unresolved replies or a repeated game identity in the same scan mark the slot unavailable (`FF`) and suppress partial A4/A5 records until a complete rescan. If both immediate restore attempts fail, the board rejects the incomplete result. It tries native setup once before each later slot. Original cards can still play if the radio responds. NFC-V and cloning resume only after loading the native protocol, verifying all 13 saved settings and clearing the radio. Changing modes updates the selection while recovery is pending. An active mode confirms the selection and cannot guarantee a successful read. Neither the limit nor a simulated stack predicts physical capacity.

A3 counts and XOR, A4 identities and A5 prints use the same records. Sequential placement and lifting use the game's own history. If several cards appear at once the game uses enumeration order, native then NFC-V. Radio inventory cannot measure physical height. The game consumes six identity bytes after the print. The reader folds the manufacturer into the serial so common serial suffixes remain distinct. Identical UIDs and some cross-manufacturer collisions remain indistinguishable. Golden selects catalog prints. Firmware recognizes any nonzero `DG` print and leaves unknown IDs to the game's catalog lookup. No NFC-V collection support is established.

### Dual reader offline runs

**Panel recovery, 2027-01-01.** [Build, review and results](../ENGINEERING.md#dg01-panel-recovery). The new replay covers interrupted probes, lost exits, failed commit and verification scheduling, incomplete radio replies and fresh scans in both gameplay modes.

**Mode confirmation, 2027-01-01.** [Build, review and results](../ENGINEERING.md#dg01-mode-confirmation). The private replays compare game commands with PR03, insert an A3 scan before each Android confirmation and check reconnects. On hardware, switch once each way, check **Active**, then lift and replace an original in each slot in Freestyle. Check an existing NFC-V copy in Extended Compatibility if available.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20270101T0728Z-mode-ack"
$saved = "$base/20270101T074215.039195Z-layout-custom"
foreach ($name in 'dispatch','switch','reopen') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved "$saved/C3410_CSR_DG01_update.img"
    if ($LASTEXITCODE) { throw $name }
}
```

**Clone Card reply logging, 2027-01-01.** See [the review record](../ENGINEERING.md#clone-card-reply-logging). The private replay supplies synthetic reader replies.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20270101T0232Z-raw"
$saved = "$base/20270101T024726.193909Z-layout-custom"
foreach ($name in 'air','raw','m3_faults','app_raw','app_check','led_states') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved "$saved/C3410_CSR_DG01_update.img"
    if ($LASTEXITCODE) { throw $name }
}
```

**Automatic reader recovery, 2027-01-01.** [Review and results](../ENGINEERING.md#dg01-automatic-reader-recovery). The first replay reproduces the earlier lock. The saved-image tests cover repeated failures, fresh probes, interrupted writes and gameplay in both modes. The private scripts use simulated registers and tags.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20270101T0037Z-dg01-autorecover"
$old = "$base/20270101T001120.320201Z-layout-custom"
$saved = "$base/20270101T005225.739575Z-layout-custom"
uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/faults.py" $old "$old/C3410_CSR_DG01_update.img" before
if ($LASTEXITCODE) { throw 'before' }
foreach ($name in Get-Content "$tests/suite.txt") {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved "$saved/C3410_CSR_DG01_update.img"
    if ($LASTEXITCODE) { throw $name }
}
```

**Both gameplay modes, 2027-01-01.** [Results and hardware limits](../ENGINEERING.md#dg01-both-gameplay-modes). Replay the same fault before and after that earlier change. The private fixtures use simulated tags and register responses.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20270101T0005Z-dg01-modes"
$old = "$base/20261231T233326.285401Z-layout-custom"
$saved = "$base/20270101T001120.320201Z-layout-custom"
uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/faults.py" $old "$old/C3410_CSR_DG01_update.img" before
if ($LASTEXITCODE) { throw 'before' }
foreach ($name in Get-Content "$tests/suite.txt") {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved "$saved/C3410_CSR_DG01_update.img"
    if ($LASTEXITCODE) { throw $name }
}
uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/program_play.py" $saved "$saved/C3410_CSR_DG01_update.img"
```

**Gameplay isolation, 2027-01-01.** [Build and test results](../ENGINEERING.md#dg01-gameplay-isolation-and-test-apk). Replay the saved image from the NFC checkout. `recover` injects faults while returning to Mode 3. `stalls` checks the peripheral wait and incomplete card reads. These private fixtures use simulated cards. The original `preview_check` requires the archived APK `719fc278…`.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20261231T232047Z-dg01-isolation"
$saved = "$base/20261231T233326.285401Z-layout-custom"
$image = "$saved/C3410_CSR_DG01_update.img"
foreach ($name in 'recover','stalls','move','pulse','game_wait','trace','timing','scan_cases','stack_check') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$tests/preview_check.py" $saved $image
```

**DG01 reader recovery, 2026-12-31.** [Comparison, build IDs and replay results](../ENGINEERING.md#dg01-reader-recovery). Run these private regressions from the NFC checkout. The two `before` runs reproduce the old failure. All cards and register responses are simulated.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20261231T2210Z-dg01-reader"
$old = "$base/20261231T201000.726521Z-layout-custom"
$saved = "$base/20261231T224859.358936Z-layout-custom"
foreach ($name in 'max','live') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $old "$old/C3410_CSR_DG01_update.img" before
    if ($LASTEXITCODE) { throw $name }
}
foreach ($name in 'max','live','move','pulse','trace','timing','sanity-busy','sanity-restore','mixed','stack_check','benchmark') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved "$saved/C3410_CSR_DG01_update.img"
    if ($LASTEXITCODE) { throw $name }
}
```

**Previous DG01 write deadline, 2026-12-31.** [Timer0](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=62) runs only for the confirmed 15-byte ISO 15693 Write Single Block command. The [writer](opt_extra.c#L1205) selects the 211.875 kHz clock with manual start and no restart. The [send routine](opt_extra.c#L954) loads `52C3` and starts Timer0 immediately before Transceive. The [wait loop](opt_extra.c#L932) checks completion or error first and checks the running bit only while waiting. It stops at about 100 ms, subject to register sampling. A stalled timer has a separate 8,191-poll guard. The writer requests a stop even on failure and requires the original acknowledgement and block readback. Never retry a timed-out write automatically.

The polling limit for every other frame is still 511. The existing register writes now share one helper. A zero-length send only idles the reader and clears its FIFO and interrupt flags. Gameplay makes no timer accesses. The writer reuses the inventory scratch word after the single-tag check. No new RAM allocation. The image uses 16,732 of 16,856 XAP words with 124 padding words. The largest gap holds three words. All 214 checked paths fit within their PR03 limits.

Run the [rebuild and review](#rebuild-offline) for each code change. To replay the saved deadline image locally, use the following commands. These tests simulate timer and tag responses. A physical write, the actual timeout and gameplay timing still need board tests.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$tests = "$base/20261231T1941Z-dg01-vwrite"
$saved = "$base/20261231T201000.726521Z-layout-custom"
$image = "$saved/C3410_CSR_DG01_update.img"
foreach ($name in 'deadline','game_wait','trace','mixed','benchmark') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$tests/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
```

### Previous dual reader runs

The following results and fixtures refer to `73915359…`, the build in the previous signed private APK.

The [reader](opt_extra.c) uses the five PR03 check values for the probe and 16, 32, 64 and 128 response windows. Recheck every command against PR03 if these inputs change. [reset_report](packets.c) already clears the cursor and byte count. Removing the duplicate stores and simplifying inventory added no calls or RAM. After linking, padding grew from 124 to 198 of 16,856 words. The largest gap holds seven words. All 235 checked paths retained their frame totals.

Compared with the [previous dual reader](../ENGINEERING.md#clone-card-sanity-review) (`aeac5984…`), a simulated five-slot scan with one center card took 183,771 instead of 185,547 XAP instructions at 16 windows and 574,544 instead of 576,319 at 128. The replay supplies immediate peripheral completions. Bus requests, explicit delays, polls and retries matched. Physical read time and weak-tag behavior remain unverified.

The ARM64 replay matched 600 transitions with one to four cards and 100 simulated dropout transitions before and after. A missing lower card can return as the newest play. Native collision exhaustion keeps the PR03 partial count and error status. Extended still withholds incomplete stacks. Large synthetic stacks check buffer limits only.

Use the [normal review workflow](#rebuild-offline). Stock check `20261231T174336.008042Z-stock`, Compare `20261231T174724.455358Z-layout-compare`, reviewed ID `a61cbf02a5a5859c1afdd194c0971f43839c4941f96b8d5117fed8c260fc4240`, check-only `20261231T174902.240865Z-layout-custom`. Run these private fixtures from the NFC checkout with the saved image and prior signed app.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$run = "$base/20261231T1743Z-dg01-opt"
$saved = "$base/20261231T175038.924485Z-layout-custom"
$image = "$saved/C3410_CSR_DG01_update.img"
foreach ($name in 'verify','benchmark','retry','edge','sanity-busy','sanity-restore','sanity-route','scan_cases','mixed','capacity','trace','screen_confirm','faults','air','native_details','interleaved_write','timing','subversion','m3','stack_check','android_dual','android_busy','android_faults','android_interleaved','android_mode3') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$run/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
foreach ($name in 'play_history','game_iso','iso_catalog','invalid_game','stock_play_check','preview_check','lights') {
    uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
```

## DG01 Board NFC

**Earlier private Golden 2.0 preview.** These instructions and hardware observations apply to the **Mode 3 only** diagnostic image `c0e3d507…`.

In Swaps, hold a print and choose **Board NFC**. The selected print is what Golden will write. The center slot shows the physical card. Saved playback swaps affect neither. Place one card in the center and leave the other slots empty. Blue marks scanning. The panel shows the print and its catalog details independently of the chip model. It shows the inventory header, declared EPC size and public model code when available. A catalog match identifies the printed number. It cannot prove that a card is genuine.

| Board reading | Writing | Playback |
| --- | --- | --- |
| [NXP ICODE ILT-M](https://www.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=13) | Can attempt a 12-byte identifier write | Candidate only. The separate User bank remains intact. |
| [NXP ICODE ILT](https://www.nxp.com/docs/en/data-sheet/SL2S1402_SL2S1502_SL2S1602.pdf#page=13) | Same identifier operation | No User bank for the 32-byte detail request. |
| Unknown Mode 3 chip or missing model reply | Disabled even if the physical print is known | An original can still play. |
| Waiting or incomplete reply | Disabled. Remove any stack and center one tag. | An empty slot and an unsupported tag can look alike. [NFC-V, MIFARE Classic and NTAG21x](../TAGS.md) are outside this build. |

The firmware and Golden recognize ILT and ILT-M silicon versions across subversions. The tested original (`E2006883`) reached ILT-M review. [Two later attempts with diagnostics](../ENGINEERING.md#dg01-confirmed-lock-reply) returned tag code 4 on EPC word 6. The card reported locked memory. The full code remains visible and the same-tag check still compares the full TID. A tag without a matching print shows up to four identifier bytes in hex and printable ASCII. These are the first declared EPC bytes. The display is not a text record decoder or a memory dump.

**Writing is separate from lock status.** The Mode 3 scan has no lock flag. An unavailable writer or a missing acknowledgement cannot establish that the tag is locked. Existing or unrelated data is allowed. The board can only overwrite the identifier field on a recognized chip that accepts the write. There is no erase, unlock or change to the chip serial.

Use a single expendable tag. Select **Review write** and compare the two prints. **Confirm overwrite** starts the attempt immediately. No board button press is needed. Keep the tag still through the amber cue and verification. A partial write can make a tag unusable. A failure leaves the panel open. **Scan again** starts a fresh scan and requires a new confirmation to write. **Exit** closes the session. Neither action rolls back a partial write.

After installing this APK, use **Swaps → Firmware → Reflash custom** to load the bundled DG01. The prior on-screen confirmation build can write but reports only a generic failure. Earlier versions ignore on-screen approval. Golden stops before sending the write if the board does not accept the confirmation.

### Board and app contract

* [Golden](../../launcher/Golden.java) opens [BoardWriter](../../launcher/BoardWriter.java) only in the panel. Any numbered DG revision may answer. Discovery uses D8 action 5 with a fresh token. An older build that only echoes it cannot arm. There is no D7 fallback or phone scan.
* A GAME 2 request has D8, action, big-endian print and four token bytes. A reply has D8, status, old print, token and family (0 none, 2 Mode 3, 3 ILT, 4 ILT-M). Action 5 appends two PC bytes, four public model bytes and a four-byte EPC prefix for families 2–4. Missing bytes are zeroed. Golden accepts both the previous 15-byte response and this 19-byte response. Status 13 means unsupported model, 16 means model read failed, 14 means incomplete or ambiguous, and 6 means no reply. For older clients, action 1 returns nine bytes and stays in Mode 3.
* [Firmware](opt_extra.c) reserves center words 50–180 while idle. The first five native records stay intact. A pending game scan or larger stack prevents admission. A game request can reclaim the timer and scratch. Only mask 0x104 enters panel handling. The normal single-byte masks retain their existing calls. See PR03 [inventory](../stock_c/inventory.c) and [print reporting](../stock_c/reports.c). Game-format PC high byte 28h selects FIFO bytes 4 and 5 even when the TID read fails.
* Automatic panel checks pause during review. Native single-card game polls retain the session. A second record in a slot revokes review. FE indicates a non-game header and does not count as a large stack.
* **Confirm overwrite** sends action 6 with the reviewed nonzero print and token. Only an active action 5 review with both fields matching can reach status 4 this way. Action 2 still arms the physical button for old clients. Golden never falls back to that path. Only status 4 after approval lets Golden send the first action 3.
* Action 3 compares all 12 TID bytes plus the previous PC and up to 10 EPC bytes. Short records are padded for comparison. A different prior length, missing catalog match or nonzero content alone never blocks a supported chip. [BlockWrite](https://www.gs1.org/sites/default/files/docs/epc/epcglobal_hf_2_0_3-standard-20110905r3.pdf#page=82) addresses EPC words 6 down to 1, one word per command, length last. The new field contains PC 2800h, two zero bytes, the selected print and six bytes from this tag's serial.
* Status 15 requests another field cycle. The second action 3 only verifies the expected TID and identifier. Status 5 confirms the readback. RF playback, details, stacking and collection remain separate hardware tests. Action 4 exits. No automatic rewrite, radio switch or reboot.

* A Mode 3 action 3 with a zero print requests diagnostics after action 6 approves the actual nonzero print. The session, reviewed tag, contents, write sequence and verification checks still apply. Only a complete failed reply changes the 19-byte report. Bit 4 in byte 3 marks step 7 or 8 (wire value 23 or 24). Starting at byte 9, read exactly the FIFO length in byte 17, five or six bytes. These replace PC and model. Ignore byte 14 for a five-byte reply. Only one bit in the last byte is valid. Android checks the raw header and error code against the board on step 8. A disagreement leaves protection unknown. A matching code 4 is a lock report for that word and says nothing about permanence.
* Status 17 is a stopped Mode 3 write after action 5 or 7. Bytes 2 and 3 replace the old print with the failing EPC word (6 down to 1) and failure step. For steps 5–8 bytes 15–18 replace the preview with IRQ0, Error or a validated tag code, FIFO length and RxBitCtrl. Ignore those four bytes for earlier steps. Action 1 keeps status 9. Older firmware also returns 9 without a cause. Both stop without an automatic retry.

| Step | Evidence |
| --- | --- |
| 0 or 4 | Wait expired. Step 0 lacks transmission confirmation. Step 4 saw TxIRQ. Neither proves the tag is locked. |
| 1 or 2 | Reader setup or command start failed. Only a setup failure on the very first word rules out any transmission in this attempt. |
| 3 or 6 | Status register or reply FIFO read failed. |
| 5 or 7 | Reader error or bad frame, or a header or handle mismatch. Reject the reply. |
| 8 | Matching [GS1 HF Annex I](https://www.gs1.org/sites/default/files/docs/epc/epcglobal_hf_2_0_3-standard-20110905r3.pdf#page=116) error. Decimal 3 indicates memory address or size, 4 reports locked memory and 11 indicates insufficient power. Other codes do not establish a lock. |

### DG01 NFC offline runs

Archived Mode 3 build under `%LOCALAPPDATA%/DropMix-Golden/firmware-builds/`

* Stock check `20261231T075817.854359Z-stock`
* Compare `20261231T080208.068414Z-layout-compare` with review `e86886111bae986c28f82b7c91325632e9511328e3660fbf9f6be4a054fee402`
* Custom check `20261231T080353.651290Z-layout-custom`
* Saved image and previous DG01 archive `20261231T080552.705053Z-layout-custom`
* DG01 SHA-256 `c0e3d507fcf54364a6a4ca93d031b23ddd36caa4196769b1d4294ef18f899278`

The 161 declared PR03 ranges include relocated code. The new logic is confined to the panel writer. All stock-named routine bodies match the preceding DG01, including the native scanner. No new gameplay calls. The 29 helper paths stay within their stock limits. Program use is 16,112 words with 744 fragmented padding words. Recheck placement for every build.

```powershell
$base = "$env:LOCALAPPDATA/DropMix-Golden/firmware-builds"
$run = "$base/20261231T0759Z-ack"
$saved = "$base/20261231T080552.705053Z-layout-custom"
$image = "$saved/C3410_CSR_DG01_update.img"
$old = "$base/20261231T073026.959427Z-layout-custom"
uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$run/android_old.py" $old "$old/C3410_CSR_DG01_update.img"
if ($LASTEXITCODE) { throw 'Previous firmware' }
uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$run/last_tested.py" $old "$old/C3410_CSR_DG01_update.img" old
if ($LASTEXITCODE) { throw 'Previous reader replay' }
foreach ($name in 'screen_confirm','faults','air','android_faults','interleaved_write','android_interleaved','subversion','native_details','nfc_negative','m3','trace','timing','android_mode3','stack_check','scan_cases') {
    uv run --offline --python 3.14.6 --with pycparser==3.0 --with unicorn==2.1.4 python -B "$run/$name.py" $saved $image
    if ($LASTEXITCODE) { throw $name }
}
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/stock_play_check.py" $saved $image
uv run --offline --python 3.14.6 --with unitypy==1.25.4 --with unicorn==2.1.4 python -B "$run/preview_check.py" $saved $image
```

The previous NFC-V preview is archived under `20261231T043735.067740Z-layout-custom`. Its protocol and replay instructions are historical. See the [engineering log](../ENGINEERING.md) for physical observations and pending tests.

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

Historical protocol. See the [dual reader](#dg01-dual-reader) for current development.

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

The [private Golden 2.0 APK](../ENGINEERING.md#swaps-playback-and-center-light) at `output/2.0/DropMix-Golden.apk` contains DG01 `e1748ebc…`. Installing the APK leaves the board unchanged. On a DG01 board, **Swaps → Firmware → Reflash custom** starts a separate transfer. Use fresh batteries and keep the app open through reconnection. Look for **Transfer complete**. **Version confirmed** alone cannot distinguish these images.

The [APK builder](../../builder/Builder.java) reads this folder's `VERSION`, verifies the filename and SHA-256, and bundles `assets/firmware/custom.img` and `assets/firmware/custom.sha256`. The [Firmware screen](../../launcher/Firmware.java) verifies the bytes again and uses the checked revision for the label and board comparison. Stock uses the PR03 asset in Unity. The repository root `VERSION` controls the app release separately.

The [first board test](../ENGINEERING.md#tablet-loader-discovery--2026-12-30) used the original DG01. The [later hardware test](../ENGINEERING.md#dg01-confirmed-lock-reply) used the Mode 3 diagnostic build. Boot, live timing, card detection, programming and independent recovery remain unverified on hardware for this preview.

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
