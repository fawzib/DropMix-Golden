# Board NFC hardware investigation

On `feature/nfc-stage2`, start with the [DG01 dual reader](custom/README.md#dg01-dual-reader) and the newest [engineering log](ENGINEERING.md) entries. The wiki shows [Clone Card](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card) and [board firmware](https://github.com/fawzib/DropMix-Golden/wiki/Board-firmware) in the experimental app. The [GD01 prototype](#experimental-golden-writer-gd01) uses a separate service and a physical button.

## Reproducible builds and custom variants

Run the [locked PR03 check](baselines/PR03/README.md) before editing. Follow the [custom build and review steps](custom/README.md#rebuild-offline) for changes in `firmware/custom`. The compiled factory control is the only firmware image kept in Git.

## DG01 code paths

| Feature | Where to follow the logic | What to check |
| --- | --- | --- |
| Clone Card | [`BoardPanel`](../launcher/Golden.java) passes the printed `card.cti` to [`BoardWriter`](../launcher/BoardWriter.java). Follow `dgStatus` and the D8 actions into [`incoming` and `custom_action`](custom/opt_extra.c). | Approval binds the print and session token. `custom_native` and `custom_write` recheck the tag and its old contents. [Readback and playback are separate tests.](https://github.com/fawzib/DropMix-Golden/wiki/NFC-chip-reference#what-we-tested) |
| Gameplay and stacks | [`applyPlayback`](../launcher/Golden.java) tracks confirmation for the current connection. [`scan_slot`](custom/opt_extra.c) runs Mode 3 first. Extended Compatibility calls `custom_stack` to append NFC-V records. | Compare the [PR03 scan](stock_c/inventory.c) with the [dual reader replays](custom/README.md#dual-reader-offline-runs). Maximum Performance must make no extra radio calls. |
| Firmware updates | [`Firmware.java`](../launcher/Firmware.java) and the [Unity bridge](../tools/firmware_menu.c) handle transfer and reconnect. | [Test the menu](../tools/test_firmware_menu.py) with and without a final reply. Several builds report DG01. Identify the bundled image by [checksum](custom/firmware.sha256). |

The [tablet update](ENGINEERING.md#dg01-tablet-update) bundled the dual reader. The [two physical lock replies](ENGINEERING.md#dg01-confirmed-lock-reply) came from the earlier Mode 3 build. Leave the locked card alone. Successful programming, replacement playback and independent recovery remain unverified. A build or APK install does not authorize a board transfer.

## Factory PR03

The [reconstructed C project](stock_c/README.md) builds the complete C3410 PR03 update. All 355 XAP functions and both [8051 programs](stock_c/8051.md) matched the original instructions. The saved file matched all 305,427 bytes. Run `uv run --offline firmware/build.py Standalone -CheckOnly` from the NFC worktree to verify it offline. The build uses a private Windows-protected factory profile. The [additional audit](probe/XAP.md#rebuilding-the-stock-application) compares the full file after each function using an independent stock image.

In the [stock board test](#physical-results), the owner’s MIFARE Classic 1K sticker registered no playable card. The [reader and tag compatibility review](TAGS.md) identifies the SLRC610 on the FCC sample. This hardware has no supported NFC-A mode for Classic or NTAG213/215/216.

## Experimental Golden writer (GD01)

**The experimental packed build fits only an assumed storage layout.** The [five-antenna survey link](probe/XAP.md#active-survey-link) uses 48,126 bytes in the [emulated application conversion](probe/XAP.md#a05-application-and-configuration-xuvs), under a 48,640-byte ceiling on a hypothetical contiguous 64 KiB EEPROM. That leaves an estimated 514 storage bytes and six spare high RAM words with the guard in place. The [transmitter setup](SLRC610.md#pr03-transmitter-drive) preserves PR03’s carrier settings and the reader’s factory load trim. The [new NFC-V scan](SLRC610.md#five-antenna-nfc-v-survey) obtains the sticker identity and capacity from radio replies. The [per-block tests](SLRC610.md#sticker-permissions-before-each-block) cover three simulated ICODE models. The [timed Android test](WRITER.md#android-and-reader-on-one-clock) covers writing and overwriting with simulated register delays. The [receiver check](SLRC610.md#receiver-and-collisions) excludes configurations with collision detection disabled. Independent hardware permission, real timing and antenna tuning still need validation. The [shared reader tests](STARTUP.md#shared-port-and-game-reports) now cover busy requests and five-slot reports of recognized game cards. The uncompressed comparison still exceeds that ceiling. The [held-button startup test](STARTUP.md#registered-recovery-and-bluetooth-callbacks) reaches the PR03 update decision after simulated reader and lamp stalls. The [playback comparisons](GAME.md#original-cards-with-the-sticker-reader-enabled) cover original stacks and the extra time spent checking empty slots. The [Android reconnect test](probe/PR03.md#loader-reconnect-after-settings) separately supplies loader responses. Both apps [prepared the same 38,176 PR03 bytes](probe/PR03.md#preparing-the-stock-image) offline. Physical recovery is unverified.

The Android code compiles. The board controller passed simulated tests and a [reference link on XAP2+](probe/XAP.md#reference-link-test) with the CSR101x A05 runtime and v6 update functions. That test uses four stand-in application callbacks. The [Settings PR03 image](probe/PR03.md#settings-pr03-load-ranges) supplies the Bluetooth compatibility baseline and the observed load ranges. The [combined startup test](STARTUP.md#compiled-pr03-startup-and-recovery) passed the original 56 Bluetooth attributes to the stack on a quiet boot. A normal start appended five Golden attributes and preserved the stock update path in simulation.

The [recovery tests](STARTUP.md#timeout-and-reconnection-during-recovery) also cover advertising expiry, disconnects and reconnection. The [interrupted-request tests](STARTUP.md#re-entry-after-an-interrupted-request) supply a new application start after 178 different stalls. The [packed writer check](STARTUP.md#recovery-from-the-packed-writer) tests re-entry at 44 points during a blank write and an overwrite. The simulated gesture checks two samples during a cold or warm power-up or application-triggered warm reset. It requires the application to run again. The [button and fault test](STARTUP.md#button-level-during-a-reconnect) checks a continuous hold through a simulated reconnect and Settings handoff. An earlier [memory layout](probe/XAP.md#service-and-timer-placement) used 7,928 of 7,981 words under the reference limit before outstanding hardware integration. The [compiled writer](STARTUP.md#compiled-writer-and-fresh-game) now runs from card selection through simulated button confirmation, writing, verification and a separate game read. The [slot test](STARTUP.md#native-slot-and-reader-fault) now runs PR03’s own scan timer and checks the updater after a returned fault at each antenna.

The [register test](STARTUP.md#compiled-register-path) checks 18 antenna register writes in each direction, validates the modem before transmitting and verifies an overwrite. The [Android replay](WRITER.md#android-client-to-compiled-controller) joins the Java writer to compiled controller code over a simulated connection. The [live sticker check](SLRC610.md#checking-the-selected-sticker-before-a-write) verifies the selected identity and memory geometry before each snapshot and block write. The [antenna check](STARTUP.md#writer-antenna-selection) covers PR03 selection, settling and release on all five slots. The [reference event test](probe/PR03.md#reference-interrupt-and-callback) checks interrupt registration, reader and lamp notifications and a late reply during quiet recovery. The [timing tests](STARTUP.md#deadlines-during-modem-readback) check failed readbacks and link loss at the first write. Tests also cover a partial protocol change after confirmation. The board-specific calibration and bus arbitration remain open. The [status test](probe/PR03.md#shared-status-transfers) checks how five antenna positions map to ten output words. The [display guard](STARTUP.md#direct-game-lights-and-writer-isolation) prevents a direct game request from stalling a quiet boot on the shared peripheral. The private preview exercises the Android UI. An installable GD01 image and a playable replacement sticker remain unverified. The board ran PR03 during this investigation.

The [PR03 target review](probe/PR03.md) identifies the documented DropMix controller as the Qualcomm CSR1011. The [startup replay](probe/PR03.md#reader-startup-and-peripheral-replay) selects Mode 3 on the documented SLRC610. The [packed reader interface](SLRC610.md#packed-reader-interface) matches the observed register convention. The [mapped Type 5 build](probe/XAP.md#mapped-type-5-build) retains writing and discovery with the [protocol switch](SLRC610.md#borrowing-the-reader) and [bounded mailbox](SLRC610.md#bounded-mailbox). The [scan callback and antenna replay](probe/PR03.md#native-scan-callback-and-antenna-controls) found that stalled stock initialization can prevent the first GATT registration request. The [minimal Classic 1K diagnostic](probe/README.md) is independent of the writer and requires a reader supporting NFC-A.

The [reader to game handoff](probe/PR03.md#reader-to-game-handoff) was replayed locally from PR03. The [isolated playback adapter](playback.c) fills a ten-word game entry from a previously read Golden sticker. The controller can also [discover a mapped Type 5 sticker](SLRC610.md#read-only-type-5-discovery) and resolve the message with no prior writer session. Both the board writer and independent catalog fixtures passed in simulation. The physical C3410 still needs a verified ISO 15693 reader window and a connection to the native scanner.

## Physical results

One stock board reported firmware `C3410_CSR_GTR_PR03` over Bluetooth. Both the model and hardware fields returned `0`. They do not identify its reader chip.

| Check | Observation |
| --- | --- |
| Original cards | The center slot reported 0 → 1 → 2 → 1 → 0. The left slot also reported two cards together. |
| Physical button | Three press notifications arrived over the session. The stock connection has yet to demonstrate release or hold timing. |
| Owner's phone | MIFARE Classic 1K, NFC-A, four-byte identifier, ATQA `0004`, SAK `08`. Android listed `MifareClassic`, `NfcA` and `NdefFormatable` without `Ndef`. |
| Same sticker alone in the center | The original registered through 22:07:22, then all five slots reported zero on replies 1106–1134. The original registered again at 22:07:46. The 29 replies include time spent changing cards. |
| Slot lights, tag writes and recovery | No physical tests of those controls in sticker mode. |

The phone data matches [NXP's Classic 1K profile](https://www.nxp.com/docs/en/data-sheet/MF1S50YYX_V1.pdf#page=15). The 1 KB is raw storage. [Android's NdefFormatable](https://developer.android.com/reference/android/nfc/tech/NdefFormatable) indicates a potential formatting operation. It establishes neither blankness nor available NDEF capacity. Formatting can destroy data and leaves the radio protocol unchanged. Leave this sample as it is.

The stock count does not reveal whether the radio detected a rejected sticker, which original played on top, or the contents of any tag. The FCC sample is the best available hardware reference. The owner’s individual board revision has not been confirmed.

## Board controls in Swaps

In the [dual reader preview](custom/README.md#dg01-dual-reader), open a card preview and choose **Clone Card**. The board checks the center slot for Mode 3 and NFC-V tags in either gameplay mode. **Review write** leaves the tag unchanged. **Confirm overwrite** starts the attempt immediately, without a button press on the board.

### Earlier service prototype

The following controls and shared sticker format belong to the separate prototype.

- **Check board · Read only** requests a [five-slot report](probe/README.md#five-slot-board-report) over Bluetooth.
- **Write with board** starts the [board session](WRITER.md#choose-a-card). Only the board communicates with the sticker. Confirm any overwrite in the app, then press the physical DropMix button when prompted. A blank sticker still needs the button press.

Both actions require the corresponding experimental board service. The factory board lacks these services. A failed write can leave partial data. Inspect the sticker before reuse. Writing alone never adds a card to Collection.

## Shared sticker format

The board stores a 12-byte Golden payload. Mapped Type 5, Type 2 and Classic carry it in a 45-byte NDEF message containing one short MIME record of type `application/vnd.dropmix.golden`. Raw SLIX2 embeds that message in a 316-byte image with the initial capability container `E1 40 27 01`. A supported existing container keeps its feature byte. Unused bytes in this image are zero. The compact NFC-V and ILT-M layouts store the payload directly. ILT-M uses six big-endian words in the User bank and requires a board SDK.

| Payload bytes | Contents |
| --- | --- |
| 0–3 | ASCII `DMXG` |
| 4–5 | Version 1 and zero flags |
| 6–7 | Unsigned printed card identifier, big-endian |
| 8–11 | CRC32 over bytes 0–7, big-endian |

The checksum detects accidental corruption. This is a distinct Golden format, without manufacturer credentials. Keep original-card identification and validation intact. Never accept a rejected original as a sticker. The [game data adapter](GAME.md) uses the printed number, independent physical identity and native stack order. Physical play, collection and compatibility with other apps remain unverified.

## Simulated board controls

These controls refer to **writing a sticker**. They have no effect on a firmware update or a factory board.

| Light in selected slot | Meaning |
| --- | --- |
| Pulsing blue | Place one supported sticker and leave the remaining slots clear. |
| Pulsing violet | Wait for the phone to show the selected card and any overwrite warning. |
| Steady blue or pulsing amber | A blank or a used sticker is ready. Confirm with a fresh short press and release. |
| Steady amber, then alternating violet | Writing and reading back. |
| Pulsing red | Copy failed. Check the message and choose Retry or Exit in Golden. The board keeps the reader idle. |
| Two green pulses or two red pulses | Verified or canceled. The controller returns to normal play. |

The proposed physical exit is a **two-second hold**. A short press counts on release only, after the preview is acknowledged. Disconnect and three seconds without contact end the session. The 45-second limit applies to an active attempt. A changed target stops the attempt and waits for a decision. Once any block write has started, interruption leaves the result unverified. Reconnecting never resumes a write. The controller starts in normal play after reset.

## Board integration

[board.c](board.c) connects the [write controller](golden.c) to the [platform interface](board.h). It filters a fresh inventory of all five slots, selects the appropriate reader and limits custom tag playback to recognized catalog IDs. It never interprets a rejected original as a Golden tag. It reports only the identity of a single already inventoried sticker to the caller. The original stack rules remain with the game and board.

The SLRC610 configuration uses all 440 [printed IDs](catalog.inc), stored as [packed increments](catalog_packed.inc) in the target build. Its optional catalog callback can further restrict the list. The [SLRC610 driver](SLRC610.md) supports a bounded frame callback or a supplied register bus for addressed ISO 15693 operations. The platform must supply the actual bus, protocol and antenna control, fresh observations for all five slots, the event loop, owner connection, button edges, game input suspension, lights and a monotonic timer. Leave unknown capabilities disabled.

Start the normal Bluetooth game and update services independently. On the FCC design use [golden_csr_start](STARTUP.md) to check saved diagnostics and register the restricted SLRC610 driver with NFC off. Generic `board_init` is reserved for other reader configurations and tests. No reconnect, held button or cold startup should start scanning or resume a sticker write. Treat one `Octet` as one protocol value even on targets with 16-bit characters.

For ordinary play, call `board_begin_play` only at a new owner game start with the updater ready. It exposes read capabilities and rejects all write commands. Prefer [native game lookup](GAME.md#native-game-lookup) to leave reporting and stacking entirely with the board. A single `board_game_card` lookup also supports consumers needing only the printed number or zero. For a complete game report use the [native scan and stack interface](GAME.md#controller-interface) starting before discovery. This path needs no Golden writer connection. The game app supplies playback and collection logic. Physical Bluetooth integration remains outstanding.

For a separate owner request to write, use the [Golden writer service](WRITER.md). Bind each new game owner with `board_writer_bind`. A validated BEGIN calls `board_enable_nfc` internally. Confirmation and the fresh local button press still apply. A disconnect revokes both modes.

For a firmware update, call `board_prepare_update` immediately. The [CSR runtime](STARTUP.md#clock-and-writer-timer) cancels the writer timer and releases game controls through `golden_csr_quiesce()` at the outer event loop. Wait for a true result before handing control to the normal updater. NFC stays disabled until restart even if the updater returns early. The flag says nothing about the bootloader or PR03 installation. See [single-application recovery](ENGINEERING.md#single-application-startup-and-recovery).

Call `board_disconnected` on link loss even if the next connection arrives immediately. Each radio operation must have a bounded duration. The controller samples time and link state again after blocking operations. A driver that never returns could still prevent a local exit. Continue ticking locally during an outage. Play resumes 1.2 seconds after success or cancellation. An ordinary failure enters [a separate waiting phase](WRITER.md#waiting-after-a-copy-failure). The controller consumes a held button and its release so that an exit press cannot enter the game.

The [Android Bluetooth client](../launcher/BoardWriter.java) and [CSR access handler](csr_writer.c) exchange the following application messages in host tests. Factory PR03 lacks the [service](golden_service.db). The actual board build and radio integration remain outstanding. No command installs firmware.

| Message | Format |
| --- | --- |
| Request | Nine bytes. Version 1, command, increasing 32-bit session ID, 16-bit value and one option byte. Integers are big-endian. |
| Begin | Command 1. The value selects a valid printed card and the option selects slot 0–4. |
| Heartbeat or cancel | Command 2 or 4. Value and option both zero. |
| Preview acknowledged | Command 3. Echo the prior card identifier or zero for unknown. Set option 1 for a confirmed blank or 2 for an overwrite warning. This can arm the button only. |
| Status | Sixteen bytes. Version, low capability byte, session ID, phase, result, slot, tag profile, desired and previous 16-bit IDs, flags and high capability byte. Phase 7 indicates a failed copy waiting for a command. Flag bits 0 and 1 indicate blank and write attempted. Use status[1] + 256 × status[15] for the [capability mask](board.h). An idle writer service advertises available capabilities while the internal play state stays read-only or disabled. |

## Reproduce the checks

For stock PR03 use the [C build and verification guide](stock_c/README.md). The checks below exercise the experimental writer and its simulations.

Use the repository's bundled JDK and a C11 compiler on the path. From the project root run `python tools/test_sticker.py -v`. With no system compiler, set `GOLDEN_TEST_ZIG=1` to use the pinned Zig compiler via uv. All vectors and binaries are generated in a temporary directory.

[Test fixtures](../tools/TestSticker.java) use the real Swaps tables and synthetic memory. [Board tests](../tools/test_golden.c) read the resulting 440 images and independently reproduce them. [SLRC610 tests](../tools/test_slrc610.c) run each printed ID in every slot for mapped NFC-V, compact NFC-V and ILT-M, check the untouched bytes and inject disconnects at every write step. Tests include altered records, stale confirmations, locked tags, replacement, timeout, physical exit, false acknowledgments, readback failure and update cancellation. Passing these checks cannot demonstrate RF compatibility or successful recovery.

The [launcher checks](../tools/test_sticker.py) verify that the manifest has no NFC permission or hardware declaration and that the compiled classes do not use Android NFC APIs.

The handoff tests inject update requests at 17 general controller points, 18 SLRC610 profile points and [17 direct Type 5 points](../tools/test_type5.c). [Register tests](../tools/test_reader.c) add 59 individual bus operations and the Type 5 test adds one staged write before transmission. They check shutdown and control release. A separate test stops the simulator inside inventory and relaunches the same executable with the same fault. The second invocation reaches handoff without reader access. The host supplies both the reset and application events. These tests cannot demonstrate a responsive physical Bluetooth stack or watchdog.

[Platform tests](../tools/test_board.c) use synthetic identifiers. They reject the reported Classic profile before NDEF access, even if a faulty driver substitutes 1024 raw bytes for usable capacity. The positive Classic case assumes an independent Classic-capable SDK and a formatted tag. Each of three simulated profiles exercises all 440 IDs distributed over the five slots. Faults include missing slot observations, slow callbacks crossing both deadlines, held buttons, changes at the first write, silent link loss, 14 Type 5 write positions and every NDEF prefix from 0 through 44 bytes. Reconnecting before the next timer tick cannot resume the operation. An interrupted final write can leave a complete message on the sticker, so the status remains unverified until an independent read.

## Review and conditions for a hardware trial

Three independent AI reviews covered the reader, controller and Android writer. All recommended keeping PR03. Follow-up source reviews found the identified button, stale callback, timeout, inventory and Android cancellation issues addressed in the prototype. No human hardware expert has validated an installable image.

1. Confirm the actual reader and controller revision from authoritative documentation. Test a known ISO 15693 replacement and original cards through a supported read-only driver. Preserve native stack order. A different reader would need independent evidence before enabling Type A.
2. Establish a supported development and installation route. Implement and test the actual platform drivers, BLE service, watchdog, input and lights on independent hardware. Verify that original cards and native stack ordering still work.
3. Demonstrate both voluntary factory restore and recovery after an interrupted installation on a matching development unit. Verify that recovery works even when the application cannot start. The bundled PR03 update and the [reconnection reset](https://assets.ctfassets.net/n049lqx8trg9/2iEZOus3C7G1PZ7Z1VG1Bm/4365d6875faaa4b7e43529164b38addb/Dropmix.pdf#page=1) do not demonstrate rollback.
4. Obtain independent hardware and embedded engineering review of the target build and recovery evidence before considering the owner's board. A two-second exit from sticker mode cannot repair an interrupted firmware installation.
