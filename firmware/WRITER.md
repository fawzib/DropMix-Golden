# Golden board writer

**For the current DG01 NFC preview, use [Board NFC](custom/README.md#dg01-board-nfc).** Detection is automatic. The instructions below document the older separate service and its simulated board.

**Private Android preview and simulated board tests.** The preview has the Board NFC screen. It contains the stock Settings updater and no replacement firmware. Factory PR03 has neither Golden characteristic. Keep the working board on PR03. All successful tag writes described here affect simulated media.

## Testing the Android preview

Open **Swaps**, press and hold a printed card to open its preview and choose **Board NFC**. A short tap selects a swap partner. Scroll the controls or use Android Back if Cancel is below the screen. Check the printed face and number, including when that print has a saved swap. Use **Check board · Read only** first. Close the panel and reopen it for the separate writer test. With no connection the app should explain that it needs one connected board. PR03 cannot provide a Golden scan or writer. The stock **Board Firmware Update** control cannot install the experimental firmware.

The `GoldenBoard` Android log records the public print number, opening, closing and changes in the displayed check or writer status. It does not log tag identifiers, device addresses or raw packets. For an authorized USB test phone, run `adb -d logcat -v threadtime -s GoldenBoard:I` on the connected PC. Events describe what the preview displayed. They cannot verify a radio exchange or a successful firmware installation.

In the [tablet session](ENGINEERING.md#tablet-and-settings-delivery-checks--2026-12-30), the PC's automatic reconnection prevented the tablet from connecting initially. Release any other host's connection before testing. Stock PR03 supplies card reports to the normal game. The separate read-only panel looks for the Golden report characteristic and stops before any card scan if it is missing. A missing service cannot tell you whether a particular tag worked or was locked.

## Three physical acceptance tests

**Stock build verified.** The [PR03 C build](stock_c/README.md) reproduced the complete factory file. These hardware tests concern recovery and the separate GD01 writer. A physical transfer has not been attempted. Capture the exact input digest, loader handoff, complete transfer and final response, then reconnect and check ordinary operation on a fresh startup. A same-version report alone cannot prove a transfer or rollback.

**Proposed order, none run.** The recovery, reader and controller reviews agree on doing these in order and stopping after any failed stage. Record the board revision, APK version, firmware identifier, observed events and pass or fail for each run. Keep serials and private device data out of the log.

**Before any custom installation.** There is no installable custom image yet. A working application can ask the loader to start. If the application fails before Bluetooth, Settings cannot make that request. First demonstrate independent entry and recovery after an interrupted transfer on recoverable matching hardware. A button path in a running application, a supplied restart in a simulator and a Settings confirmation are insufficient. Capture a stock gameplay baseline before any installation. See the [recovery decision](ENGINEERING.md#current-recovery-decision).

1. **Install and restore.** Install the exact identifiable candidate intended for test 2. On a fresh connection, verify the Firmware Revision String ends in `GD01` and the custom service is present in normal mode. Quiet startup also reports `GD01` but omits the custom service. Restore the unmodified PR03 asset through **Settings → Board Firmware Update** and confirm the update. Record loader connection, transfer and final response. [The Android test](probe/PR03.md#following-a-stock-transfer-in-android) reached the finished display even with that final response missing. Wait for actual completion and a safe shutdown before cycling power. On a new connection with fresh discovery, check for `C3410_CSR_GTR_PR03`, the original Bluetooth services, absence of the custom service, a working original card and the Settings update check. Reinstalling PR03 over itself cannot establish rollback.
2. **Install again and play.** Only after test 1 passes, reinstall the same candidate. Leave the writer closed. Match stock behavior for originals across all five slots, two-card stacks in both orders, upper-card sound, the lower card resuming on removal and silence after clearing. Check the button, lights, scoring, saved swaps, Collection, reconnection, cold start and Settings. Check that Swaps receives a fresh, complete scan without forcing gameplay to scan. Leave this build installed for test 3.
3. **Try a copy and exit.** Select a printed card in Swaps, including one outside Collection. Check its artwork and printed number. Try one expendable original in the center. Its game identity alone must neither prevent nor authorize an attempt. Check the actual response and look for a supported, writable data area on that same physical card. If available, attempt a confirmed overwrite and check the result. If absent, report that no write could start. An original's chip and storage layout remain unknown. Use a separately qualified NFC-V sticker as a positive control. The original may continue to play its existing game identity even if it has a writable area. Check playback separately. Check the blue center cue, prior card, explicit overwrite consent and a fresh physical press and release. Read back the result, remove and re-present the sticker, then verify normal play on a fresh game connection. A Golden record identifies the selected print. It does not reproduce a factory card.

### Copy acceptance criteria

- Report the last confirmed stage and whether any write may have reached the sticker. Use **Locked** only with a confirmed lock on a required data block. A malformed reply, unsupported layout, denied access, absence of a response and a verified match without writing are different outcomes. When the cause is unknown, say so. On loss of confirmation after possible programming, report **Unverified** and require inspection before reuse.
- On an ordinary refusal during an open session, stop radio traffic, keep the board visibly in copy mode, show the result and wait for **Retry** or **Exit** while the owner is live. No automatic write, retry, reboot or return to play on the result timer. A new attempt must discard old approval, obtain a fresh native scan of all five slots, inspect the target again and require confirmation. Test the wait beyond both 1.2 seconds and 45 seconds with a healthy connection. A stuck reader or missing timer must stay isolated. Do not offer another write on a failed reader.
- After both success and failure, exercise app exit, a two-second board hold and Bluetooth loss separately. Also check loss of app contact while the game link remains up. Confirm the reader is released or safely isolated, the press does not reach the game, and no write resumes on reconnect. Test a deliberate power cycle separately after radio activity stops. An operator reset is an emergency escape. Copy code must never request a reset. An explicitly selected firmware update remains a separate operation.
- For a tag removed or changed after preview, check that no write starts. Simulate a silent original under a responding sticker with independent clearance withheld. A single NFC-V response never proves that the slot contains just one object. Use simulations for interruption during programming.

### What the experimental code does today

| Situation | Observed behavior | Missing for acceptance |
| --- | --- | --- |
| A single game card is present on the last full scan | [Entry check](board.c) allows inspection at that exact slot. Another occupied slot, a stack, stale or incomplete scan, or an error stops entry. A silent response from a previously occupied target ends the attempt. | Prove that any responding target is that same card and has writable memory. No physical original has demonstrated this. |
| A card is added after entry | [Native game scans pause](pr03_start.c). A silent target can look like an empty NFC-V field. The writer waits for a response or cancellation. | Report no compatible response. An original's actual reply during this window is unknown. |
| Target is rejected or verification fails | [The controller](golden.c) holds the session and pulses red without polling the tag. [Android](../launcher/BoardWriter.java) keeps its client connected. [The panel](../launcher/Golden.java) shows Retry and Exit. | Verify physical LEDs, scan timing and the game connection on a recoverable test unit. |
| Block locked, bad layout or short reply | The 16-byte status has a result and a write-attempt flag. Several different causes share the same result. | Send an explicit reason for a confirmed cause. Avoid claiming a lost connection or interrupted write without that evidence. |
| Exit, lost contact, fault or separate update | Exit and a long hold cancel active work. Link loss revokes ownership. Three seconds without contact cancels. The 45-second limit applies to an active attempt. A timer or reader fault can disable the reader for the rest of the boot. A separate accepted update stops the writer before stock handoff. | Verify physical disconnect, timing and reboot behavior. No code review can guarantee power or watchdog behavior. |

### Reproduce the copy and exit checks

Run the [Android and controller replay](#android-and-reader-on-one-clock) with `--also-survey`. [check_copy_outcomes and check_copy_exits](../tools/pr03_survey.py) use the expanded controller and a modeled reader. The first test asserts that recoverable failures keep ownership at the old 1,200 ms boundary. It checks the reported outcome, the attempted-write flag, no further programming and no update selection.

| Simulated event | Result | Blocks written |
| --- | --- | --- |
| Lock on data block 1, invalid geometry, or truncated status | Rejected | None |
| No NFC-V reply followed by Exit | Waits, then canceled | None |
| Target removed at button release | Rejected | None |
| Block 2 becomes locked after block 1 changes | Unverified | Block 1 only |
| Same print already present, verification data unavailable | Unverified | None |
| Same print already present, readback matches | Verified | None |

The [candidate test](../tools/pr03_survey.py) supplies a single game observation before the survey. No reply and denied independent clearance each prevent data access. For positive tests the fixture explicitly grants a writable NFC-V mapping for the same simulated object. The writer treats the old 48 bytes as opaque. All 0xFF bytes, an extended length, a non-NDEF type and a nonzero final byte behind an empty marker each require the overwrite prompt and a fresh physical confirmation. These tests do not establish that an original has this interface.

The lock, geometry and truncated-reply cases returned identical 16-byte status packets. All six recoverable errors remained in copy mode at 1,199 and 1,200 ms. The explicit cancellation and verified match returned to play at 1,200 ms. In the last two cases no write was necessary. For the failed readback, the Java client now reports “Verification failed. No write was attempted.” A result with the write-attempt flag set warns that the card may have changed.

The exit test repeats four stops immediately before the first block and immediately after it. App Exit, holding the button for two seconds, disconnect and three seconds without contact all released ownership without an additional write. The four early stops produced Canceled and the four later stops produced Unverified. A block already in progress may still finish. Neither test simulates a physical power cut, a watchdog reset or a bootloader.

## Waiting after a copy failure

The [controller](golden.c) sets phase 7 (`COPY_FAILED`) on an ordinary rejection or failed verification. Status byte 7 still distinguishes rejection (2) from unverified (3). Flag bit 1 in byte 14 warns that programming may have started. A steady sequence of owner heartbeats keeps the reservation. The selected position pulses red. The timer continues sampling the button without issuing inventory or programming commands. A short press does nothing. A long hold, explicit Exit, disconnect or three seconds without contact cancels the session. Transport and timer failures still isolate the reader. A separate user-authorized update retains its normal handoff.

**Retry** sends Exit once. The app waits 1.6 seconds for the terminal indication and a game scan. It checks that the previous session number and capabilities still match before starting a new session for the displayed print. The board independently requires a recent full scan of all five slots. Missing evidence means the board can decline that request. Retry discards the old preview, overwrite approval and press. Replacing existing data still requires both the app confirmation and a fresh physical press. No automatic retry follows any failure.

The [Android host tests](../tools/board_writer_sim.py) remove the card before programming, return it and tap Retry twice. With each of the API 30 and 33 callbacks they interrupt the retry by failing Exit, closing the panel during the wait, losing the connection, or changing the next session number. All eight cases sent only the one Exit attempt and no new Begin or approval. The previous print stayed intact.

In the [compiled-controller replay](../tools/pr03_survey.py), both an initial block lock and a lock after the first programmed block held the reservation for over 48 simulated seconds. Neither issued a further tag command. Short taps, stale approvals and a new Begin on the open session did not restart the reader. Each replay checked the four exits above and both stock updater outcomes.

## Choose a card

The [Swaps screen](../launcher/Golden.java) passes the selected printed card number to the writer even if the player has never scanned that card. The card face remains visible. Choose **Board NFC** in its preview. The app controls the board over Bluetooth. The board handles all tag access.

- **Check board · Read only** reads a [five-slot report](probe/README.md#five-slot-board-report). The packed controller shows recognized game cards. “No card recognized” leaves physical occupancy unknown. Reading cannot start the writer.
- **Write with board** opens a separate [Android GATT client](../launcher/BoardWriter.java) on the connected game device. It requires the normal game service, the Golden service, the writer properties and a compatible status. No writer command goes to the game, inventory or update characteristic.

In the simulation the center slot pulses blue. Use one target there and leave the other four slots clear. The board identifies any previous Golden card. A nonempty sticker needs **Confirm overwrite**, including when its old contents are unrecognized. Only a canonical empty message with an otherwise zero destination skips that tap. The mapped writer replaces blocks 1–12. Block zero and bytes beyond the destination are preserved. Replacing the beginning of a longer message can make all of it unusable, and old bytes can remain outside the written area. On steady blue or pulsing amber, press and release the physical DropMix button. An early press has no effect. Leave the tag in place through verification. See the [light sequence](README.md#simulated-board-controls).

The [old data test](../tools/test_type5.c) uses 256 rotating patterns, an all-zero area and an all-FF area. Each of the 48 destination bytes takes every value from 0 through 255 across the test set. Each case required explicit overwrite approval, produced the same verified result and preserved the tag header and remaining memory. These are simulated writes on a valid mapped Type 5 target.

Closing the panel or leaving the app cancels the Android session. A two-second button hold cancels locally. Loss of the game connection immediately revokes the session. If only the writer app goes away, the board cancels after three seconds without contact. The active attempt is limited to 45 seconds. After an ordinary failure the owner may remain connected and decide when to retry or exit. Inspect a sticker after an interrupted write. The board can report an unverified result even if the last block reached the tag. Recovery from sticker mode is independent of firmware recovery.

The [interruption replay](../tools/pr03_interrupt.py) passes only the sticker bytes from each checkpoint to an independent simulated reader. It checks 31 points during a blank write and 13 during a confirmed overwrite. The prior print remains recognizable until the first block change. From that change through the last body block, the sticker yields no game card. The new print becomes recognizable only when the writer publishes the length. Verification happens later. A real interrupted sticker may need rewriting. This check models completed block writes and does not establish what happens if power drops during a physical block change.

### Slot indication in the test build

The [PR03 adapter](pr03_start.c) sends a paired cue only to the selected position. It clears the other four pairs in the same 22-byte request. A dropped response or lost ownership ends the session and suppresses further indicator traffic. A missing light is inconclusive after an interrupted write. Recheck the sticker before relying on it. The physical LEDs, button ring, color order and brightness have yet to be measured. See the [direct command and fault tests](STARTUP.md#direct-game-lights-and-writer-isolation).

## Android client to compiled controller

The [read-only client](../launcher/BoardCheck.java) also ran against four packets read from the compiled packed controller through the simulated Bluetooth service. API 30 and 33 callbacks each performed a baseline read and a fresh read. They displayed a two-card native stack and a new Golden sticker respectively, with zero writes. A separate [host check](../tools/TestBoardReport.java) retained the older inventory formats through 65,536 observations and rejected malformed packets. These tests use Android stubs and supplied radio responses.

The [Android replay](../tools/pr03_android.py) compiles the same [BoardWriter](../launcher/BoardWriter.java) used by the Swaps preview. Android API stubs forward its actual nine-byte requests to the XAP application over an in-memory link. The simulated game connection persists between sessions. The compiled handler at the Golden writer characteristic returns each 16-byte status to Java. Java never supplies a physical press in a writer command. The test harness separately supplies button levels to the firmware timer.

| Session | Java action and simulated input | Observed result |
| --- | --- | --- |
| 1 | Choose print 22 and wait over 3.7 seconds before placement | Heartbeats kept placement active. A short press wrote 13 blocks. A new game context read print 22. |
| 2 | Choose 189, see 22 in the overwrite prompt and close it | The app sent EXIT. Zero blocks changed. |
| 3 | Choose 189 again, confirm the overwrite, then press and release | Four writes. A fresh game scan found 189. |
| 4 | Confirm a change to 210, then hold the switch beyond two seconds | The board canceled locally. Java displayed cancellation. |
| 5 | Close only the writer connection while armed | No EXIT. The controller's contact timeout released the sticker while the game stayed connected. |
| 6 | Press for 210 and change the live inventory before the first block write | Zero completed writes. Java reported an unverified copy. The sticker retained 189. |

The two Android callback variants produced 45 status reads and 17 commands. The application still reached four simulated stock selection outcomes after the last exit. The test supplies the connected board list, service discovery, a game link, the clocks, an authorized five-slot field, PR03 selector outputs and radio replies. It skips the Unity screen, Android radio stack, actual bootloader and physical storage.

Use the same local inputs as the [mapped XAP build](probe/XAP.md#mapped-type-5-build). The JDK directory must contain both Java and javac.

```text
python -B tools/pr03_android.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <Golden.apk> --jdk-bin <JDK-bin>
```

Add `--also-packed` to repeat the six sessions after expansion of the [packed controller](probe/XAP.md#resident-callback-link). This variant sends Java requests through the registered Bluetooth callback. It checks the saved bytes after each session and scans successful writes from an independent game state. The temporary test links include the same PR03 event handling. Storage results, reader signals and button levels come from the harness. Neither link sends a command to the board.

## Android and reader on one clock

In the [timed test](../tools/pr03_android.py), Java sends GATT requests over a simulated link to a paired XAP controller after expansion. A pending request waits for an active reader callback to end. The model adds that delay to the Java clock and schedules the next timer 20 ms after the callback ends. It uses the [radio time test](STARTUP.md#radio-time-and-write-limits) with 40 µs per register, 1.5 ms per field delay and the larger of 8 ms or wire time plus 1 ms per reply. Each write also incurs 20 ms of simulated tag programming time. The first session follows an empty A3 game scan. Before each subsequent session the simulated game scans all five slots with the sticker still in the center. The new observation must identify the center target through the ordinary game reader. It must leave each field released without invoking the writer’s tag check. This tests the transition from playing a previous print to overwriting it. The prior print sequence is 22, 189, 189, 210. It uses the [Android mode bits](STARTUP.md#shared-port-and-game-reports) and supplies the game scan separately from Java's GATT commands. The SLIX2 fixture appears in the center slot for the first writer survey. Whether the real game continues to scan within the three-second window while Swaps is open still needs a device check. A simulated physical press begins 41 ms after Java shows the instruction. The test checks for a fresh release and a [full survey before writing](STARTUP.md#sampling-the-button-during-preview).

| Selection | Test input | Observed result |
| --- | --- | --- |
| 22 | No game scan since connection | Start refused. Java closed the writer and showed how to retry. |
| 22 | Fresh full scan, blank mapped sticker and a 100 ms tap | Session 1, 13 writes, verified print 22 |
| 189 | Confirm replacement of 22 and tap | Four writes, verified print 189 |
| 210 | Page protection changes as the button is released | No write, 189 preserved, Retry and Exit shown for 46 seconds |
| 210 | Simulated write permission returns, user taps Retry twice | One new session, fresh overwrite warning and physical press, four writes, verified 210 |
| 22 | Hold for 2.1 seconds | Canceled locally, 210 preserved |

Only a refused opening request with [Android's write-not-permitted status](https://developer.android.com/reference/android/bluetooth/BluetoothGatt#GATT_WRITE_NOT_PERMITTED) shows the instruction to leave only the center target and wait for a scan. This status can have several causes. The client sends no automatic retry or exit for this refusal. A new attempt can use the same session number.

With the [compiled responder check](SLRC610.md#two-tags-in-the-writing-slot) the five sessions produced 60 Android heartbeats. The longest simulated GATT wait was 121 ms. This measures the overlap between a scheduled request and a reader callback. A lower overlap does not mean a faster reader. The retry used the same GATT client and a new writer session number. Both stock updater outcomes ran from each completed or failed attempt, including the waiting state. With the longer frames and the 40 ms reserve, the separate timing tests acknowledged the first SLIX2 block and stopped before sending the first SLIX-S block at 50, 60 and 75 µs per register. An unexpectedly long programming delay can still change a sticker without a confirmed reply. No board timing is established. The model excludes the Android radio stack, real scheduling, indicator latency and CPU execution time.

Use the preceding command with `--also-survey` to test the active controller. With the reference A05 v6 header, add `--sdk-v6-header <SDK-v6-bootloader.img>` for the [PR03 storage discovery checks](probe/PR03.md#storage-discovery-before-update-selection) at each of the five writer outcomes. Use `-` in place of the path for the first 32 lines on standard input. To also run [receiving game code](GAME.md#post-write-android-playback) on the reports, add one `--playback-apk` per local APK. Providing both options also runs the [joined Settings restore](probe/PR03.md#android-settings-and-the-running-controller) against each app. It uses snapshots after successful overwrite, during the protected-tag wait and on held startup following a simulated reader stall. The test uses only temporary files and never opens a physical device.

```text
uv run --with UnityPy==1.25.4 --with unicorn==2.1.4 python -B tools/pr03_android.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <Golden.apk> --jdk-bin <JDK-bin> --also-survey --playback-apk <Original.apk> --playback-apk <Golden.apk>
```

## Bluetooth interface

The optional writer and inventory service is independent of [gameplay reports](GAME.md). The ordinary game path can read the saved printed number after the writer session closes.

| Attribute | UUID | Behavior |
| --- | --- | --- |
| Service | `dfa1e1dc-9d5e-4d97-8461-8d0c00c53410` | Custom application only |
| Inventory | `7a820320-c88e-4776-a290-8d29cc367711` | Read 14 bytes from the native scan cache during play |
| Writer | `01a2c08d-2e29-7da6-ad8f-a55ebc367212` | Read 16 bytes or write nine bytes with response |

The [packet fields](README.md#board-integration) use big-endian application integers. An idle writer read offers the installed driver's capabilities without turning on the reader. BEGIN requires the next session number, a catalog ID and one slot. The preview acknowledgment echoes the previous card and blank or overwrite state. The controller samples the physical button locally. No packet represents a button press. After success or cancellation the controller returns to its prior read permissions. Recoverable failures use [a separate waiting phase](#waiting-after-a-copy-failure).

Android performs one operation at a time. It normally polls after 220 ms, sends a heartbeat once 800 ms have elapsed and bounds each operation to 2.2 seconds. On an acknowledged session it attempts one EXIT when closing, allowing up to one second for cleanup. A pending operation with no callback may prevent EXIT. Local expiry handles that case. The writer closes only its own client. Android's [current write API](https://developer.android.com/reference/android/bluetooth/BluetoothGatt) is used from API 33. The [callback](https://developer.android.com/reference/android/bluetooth/BluetoothGattCallback) copies the response immediately. Older Android versions use the characteristic value API.

## Keeping the original updater available

The [direct register test](STARTUP.md#compiled-register-path) withholds the reply after the first block write. The board treats the tag as uncertain, cancels work and omits further light requests. The status display shares the reader bus and can hang if a reply is lost. On a latched fault the platform must release logical ownership without initiating a transfer. Show the failure on the connected phone when possible. Let the user inspect the tag again after recovery. Never retry automatically.

The [stock status mapping](probe/PR03.md#shared-status-transfers) identifies a pair of words for each antenna index in the PR03 count display. The simulator tests the intended cue sequence independently. Actual colors, ring behavior and the physical position of the lit slot are unverified.

The [discovery test](probe/PR03.md#discovery-from-idle) found that the game uses one pending list for both updater modes. Keep the application and loader services separate. Golden checks only the discovered identifiers. It never reads or writes an updater characteristic from the NFC tools. A visible loader blocks both optional clients, and a missing application service or any of its four expected characteristics blocks the writer. The check cannot tell whether the updater will successfully install PR03.

On Android 12 and later, [onServiceChanged](https://developer.android.com/reference/android/bluetooth/BluetoothGattCallback#onServiceChanged(android.bluetooth.BluetoothGatt)) indicates stale service information. The client stops polling, releases its own connection and requires fresh discovery for a new session. It skips EXIT because the former handle may no longer identify the Golden writer. Previously submitted operations can still finish. The board must independently revoke its session on update or disconnect and cancel on heartbeat expiry. On older phones the service-change callback is unavailable.

## CSR application integration

1. Preserve the [original 56 attributes](probe/PR03.md#settings-pr03-service-map), including the game and OTA services. Append [golden_service.db](golden_service.db) to the end of the application service database. Compare generated handles, service discovery, UUIDs and lengths against the unmodified build. The [SDK output check](probe/XAP.md#reproduce-the-service-records) verifies the Golden tail with a neutral prefix. The combined test checks the exact stock table at registration, including the original updater. Hardware service discovery remains untested.
2. Follow the [CSR startup sequence](STARTUP.md#startup-sequence). The [compiled application adapter](STARTUP.md#game-connection-and-idle-timer) now consumes the database confirmation and calls `golden_csr_start` only with a supplied board interface. PR03 records the ATT connection and sets up the game context. After a successful matching native pairing or link-security callback in game state 4, the adapter obtains a fresh generation with `board_writer_bind` and calls `board_begin_play`. Successful Bluetooth connection alone grants no writer access. The CID, HCI link and peer must remain consistent. A loss of either native service requires revocation. The physical event sequence and the remaining reader callbacks still need verification.
3. Reserve one timer in the native pool. Install the generated handles and trusted button sampler once through [golden_csr_install](csr_runtime.h). At the start of `AppProcessLmEvent` pass the event code, event union and owner snapshot at receipt to `golden_csr_handles_lm`. If it consumes the event, return CSR `TRUE`. Otherwise run the original handler. Forwarding the Boolean directly would [stall the native event queue](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/ls_app_if_event.h#L24-L39) when the event belongs to the game or updater. The [underlying access handler](csr_writer.c) replies before the timer starts. Only whole requests at offset zero can affect state.
4. Keep the callback atomic. The exclusive control callback must latch state immediately and defer hardware work to the outer loop. No other GATT operations, blocking I/O or thread switches may occur during this event. Deliver owner loss through `board_disconnected(golden_csr_now())` even if a new owner arrives immediately. Pass button events to `golden_csr_consumes_button` before normal game handling. The runtime drives writer ticks independently of phone traffic.
5. Call `board_prepare_update(golden_csr_now())` immediately when the original update path takes over. After native callbacks unwind, call `golden_csr_quiesce()` from the outer loop. Retry there if it returns false. Wait for true before starting the normal updater. See [clock and writer timer](STARTUP.md#clock-and-writer-timer). A stopped reader cannot establish [cold recovery](probe/PR03.md#what-can-be-restored). Test a real PR03 restoration with the application down on a matching independent unit before considering the owner's board.

When the optional service consumes an access request from the game owner it runs the native activity handler so PR03 can refresh its timeout. A stalled indicator bus during the five-second idle callback is covered by the [idle guard](STARTUP.md#game-connection-and-idle-timer). The event handler revokes the writer on local disconnect confirmation, remote disconnect indication or successful link completion for the active owner. All three continue to the original application. Match the HCI link to its peer snapshot at receipt and supply NULL for an unrelated link. HCI handles and ATT connection IDs are distinct. The generation and CID must match the active owner. Tests cover an unrelated CID, a previous generation with the same CID, a failed link closure, mismatched event types and the correct disconnect while the physical button is held. A sampler that continued to report a live connection could not trigger a write.

The [stock update replay](probe/PR03.md#stock-update-event-path) shows why the filter must precede native handling. PR03 sends every tested handle above 46 to its update service, including the two proposed Golden values. Leave all stock events to PR03. In particular, the successful link completion may be the last event before the stock reset request. Quiesce earlier when the updater takes ownership. Waiting for that final event would leave no later cleanup tick.

The source uses the [CSR service grammar](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/applications/mesh_common/server/gaia/gaia_db.db#L20-L49), [server event flags](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/applications/mesh_common/components/connection_manager/cm_server.c#L174-L229), [access event fields](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/bt_event_types.h#L596-L612) and [atomic response contract](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/gatt.h#L609-L645) from a public CSR101x reference project. These are interface references. They do not establish DropMix wiring or a compatible target build.

## Reproduce the host check

Run `python -B tools/test_sticker.py -v` with the [project dependencies](README.md#reproduce-the-checks). The [Java test harness](../tools/board_writer_sim.py) checks the service file against Android and connects the actual client to a [C peer](../tools/test_writer_link.c). The peer calls the CSR adapter using small test-only headers under `tools/csr_mock`. Never include that directory in a target build.

For a second pass in the full worktree, set `GOLDEN_CSR_INCLUDE` to a local CSR101x A05 application header directory including `gatt.h`, `bt_event_types.h`, `panic.h`, `fault.h`, `time.h`, `timer.h` and their dependencies. The host compiler builds the peer with those declarations and runs the tests again. The SDK [macro definitions](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/macros.h#L30-L36) reserve `OFF` and `NORMAL`. Keep the prefixed light constants. Diagnostics, clocks, Bluetooth requests and radio responses remain simulated.

The [XAP timer replay](STARTUP.md#compiled-writer-and-fresh-game) checks the compiled controller through verification and a fresh game read using synthetic inputs. It checks a lost body write, a held cancellation and an accepted update after invalidating the old length. The five-slot inventory and the decoded frame responses are simulated. A separate paired session runs the [native scan callback](STARTUP.md#native-slot-and-reader-fault) without writer history. The report formatters consume the same slot memory that the compiled adapter filled.

All 440 printed card IDs pass through the Java client, CSR access handler, writer, simulated button and mapped Type 5 storage. After each result the controller resolves the tag during normal play without a writer session. The test alternates Android API 30 and 33 call paths. It also checks a blank tag, prior card display, ownership changes, malformed requests, unrelated handles, closure, hold, failed operations, update handoff and stock-service refusal. This is a test of the protocol and card lookup. Actual Bluetooth coexistence, RF exchange, original card validation, stack order, game and collection reports, firmware installation and restore still need target hardware.
