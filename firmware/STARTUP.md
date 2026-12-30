# Startup and return to PR03

**Keep the C3410 on PR03.** The optional [CSR startup hook](csr_boot.c) can leave Golden NFC inactive when the application gets far enough to check a saved fault. The original application must initialize Bluetooth and its firmware updater independently. We have no proof that the board can enter its Bluetooth loader if the application fails before that point.

## Compiled PR03 startup and recovery

The current experimental build reports `C3410_CSR_GTR_GD01` through the standard read-only Firmware Revision String. Both normal and quiet registrations use the same [compiled table](probe/XAP.md#active-survey-link). Quiet startup suppresses the Golden service so its absence alone cannot verify a return to stock. The [Android transfer replay](probe/PR03.md#following-a-stock-transfer-in-android) also showed the finished display before the last control response. Check the running revision and game after a cold start as described in [test 1](WRITER.md#three-physical-acceptance-tests).

The [application adapter](pr03_start.c) now supplies 21 compiled callbacks including the slot, field, report and status guards. In the [combined test](../tools/pr03_start.py) the native reset and initialization registrations point to the new callbacks. Each uses the original callback after preparing Golden state. The link-event callback handles only the two Golden values and passes the remaining events to PR03. The service getter selects the matching database. Other bindings cover the peripheral bus, output setup, two power controls, both reader initializations, indicator initialization and modes, button initialization and scan dispatch. The original power routine still controls sleep. A one-word call to that routine during advertising has too little room for the external address. Both internal power operations have room. A power-off request passes through in either mode.

The XAP linker assigns the new code and data after the end of the actual Settings application data in a temporary reference layout. Both programs run in the same simulated address space. No Python reader guard, injected quiet branches or manual skips inside the native initializer are used in this test. The [XAP assembler and linker](../tools/pr03_start.py) resolve the three application registrations, selected calls and timer operands. The resident version also registers the system event handler. The one-word call to the service getter cannot directly reach the new code. At the getter entry a two-word branch takes the place of two one-word operations. The replay loads those words in the verified Settings program's volatile RAM range and decodes the covered instructions again at their final addresses. It checks all program words outside the bindings against stock. The intervening SDK initialization between registrations is outside the replay. The simulator supplies diagnostic results, a working stack, peripheral responses, successful Bluetooth configuration and a connection. The stock firmware remains unchanged on disk and on the board.

The native startup clears 2,263 words from `0x658C`. The reset function independently clears the entire 385-word Golden area, including 66 timer words and ten words of application state. The [reference link](probe/XAP.md#active-survey-link) reserves enough space for both startup and the zero-initialized runtime variables. The decoder and its initial data occupy that space only until the first startup decision. Both areas begin dirty in the replay. The test checks both clear requests, controller state, surrounding bounds and stack balance. Repeated application initialization must never clear Golden state while a session is live.

A manual quiet boot or a reported fault inhibits both native reader starts, status output, new button interrupts and scan dispatch. Completing an intentionally omitted initialization avoids a persistent reader error record. The low-voltage check remains active. An already scheduled scan must retire its timer first. Automatic fault handling also covers a failed diagnostic read or a missing result. The two power controls still pass the stock shutdown request through to the original routines during an accepted update.

The combined run covers 24 button and power combinations, six diagnostic failures, low voltage and all five slots on a normal scan. The normal case matches the unmodified application for advertising requests, timers, reader transfers, antenna sequence, indicator output and scan reports. The first 12 connected cases include three manual recovery starts, six diagnostics, an ordinary game, a game connection established by the original PR03 handlers and compiled adapter and a reader fault after that grant. Another 20 cases repeat the update checks after a simulated peer disconnect or supervision timeout followed by a successful reconnect. Five further cases follow reader failure during sticker discovery, one per slot. Each case runs both selection outcomes with the reader clear and busy. Of 148 simulations, the 74 acceptances reached the reset request and the 74 refusals took the ordinary close branch. The replay supplies connection and selection outcomes and stops before reset.

The [service placement check](probe/XAP.md#service-and-timer-placement) runs during startup. Quiet mode returns the original 56 handles with the GD01 revision. The simulation fills the rest of the 281-word prefix from verified PR03 data at the relocated database address. Normal mode includes five additional Golden attributes in that same allocation. The simulated SDK receives the new pointer and 316-word length. A second lookup returns the same buffer. Once registered, the event filter must keep handling the two Golden values even after reader failure. With no owner, or with a revoked owner, it returns an error before the stock dispatcher.

The [native application](probe/PR03.md#stock-update-event-path) sets its update-pending word only after accepting the selection. The adapter checks this word after the original callback returns and calls `golden_csr_quiesce` while Golden is active. The test checks that the controller stopped before delivering the disconnect completion. This relies on serialized event delivery. It does not test preemption, a blocked driver, a watchdog, loader entry or storage writes. No event can be delivered through a frozen dispatcher.

## Game connection and idle timer

The compiled adapter observes the results of native callbacks. The [A05 event definitions](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/bt_event_types.h) and [event codes](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/core_event_types.h) are checked during the XAP build. A typed Bluetooth peer occupies five words in that ABI. Only synthetic identifiers and external profile storage results are supplied to this test.

1. A successful application database confirmation and a supplied platform interface start the optional controller. A missing reader interface leaves it disabled.
2. The PR03 connection confirmation at `0x8EC` records a CID. The link-complete handler at `0x9A1` requests native state 3. PR03 copies the CID into the game context at `0x1E11`. Golden requires the same peer, consistent IDs, the successful link event and the expected state. It retains the separate HCI link number for disconnects.
3. The native handler at `0x9FF` processes the pairing or link-security result. The success path requests state 4. Golden checks the resulting state, the original peer, both connection IDs and its own readiness before enabling game play. A request for a Golden characteristic cannot create ownership. A repeat indication on the same link leaves the generation unchanged. The test uses a new profile and a returning one with simulated external storage. Actual notification order, address resolution and reconnection behavior remain unverified.
4. Local and remote ATT closes revoke ownership. A successful HCI completion must match the current HCI link. The test reuses a CID with a new link, then checks that a delayed close for the old link cannot revoke the current owner.

**Idle behavior.** PR03 calls `0xB6A` after handling a link event. In state 4 it starts a five-second timer. Its first expiry at `0xB90` calls the light bus directly and then sets a two-minute timeout. The earlier quiet tests stopped short of this first expiry. The negative control restored just the original call at `0xB9F`. With no light completion the application stayed at `0x151B`. The new guard omits the light command on quiet startup or after a latched reader fault. The two-minute timer still arms. An ordinary link submits the original command. When Golden answers a request from the game owner it runs PR03's activity handler once and avoids a second ATT response.

**Writer behavior.** With the synthetic callbacks installed, the target replay accepts all 440 printed IDs in each of five slot positions and checks the resulting card and slot through the writer characteristic. It rejects three unknown values per slot. The physical pin sample is supplied. The two normal game paths see the original press outside sticker mode and ignore the switch while the writer owns it. The check covers the game edge call at `0x704` and the read of characteristic 39 at `0x1EAE`. It stops at the native edge debounce function. The extra update case begins placement in slot 3, schedules the writer timer after the response and checks cancellation and release on accepted update. There is no transmission to a real tag. Separate tests cover the reader and mailbox.

## Compiled writer and fresh game

The [writer replay](../tools/pr03_writer.py) runs the timer callback in the same temporary link as startup. It supplies a working application stack, approved five-slot inventory, switch samples, clock values, decoded radio responses and acknowledgments. It runs the compiled light callback and records the port requests and simulated exclusive access. No hardware is connected. The separate [register-level comparison](SLRC610.md#bounded-mailbox) exercises the peripheral path with synthetic completions. The two models meet at the frame interface and do not establish actual radio timing or safe physical handoff.

1. Begin with a paired game link, a selected print and one slot. A valid command arms a 20 ms relative timer. The first empty inventory yields a pulsing blue cue. The timer callback takes the actual button sample path from PR03 with a simulated PIO value.
2. Supply a single, writable, mapped four-byte Type 5 fixture. The test examines the 13-block read, violet review cue and returned previous print and blank flag. The client must confirm the preview. A blank sticker shows steady blue and a nonempty one pulses amber.
3. Deliver a fresh press and release 60 ms apart. Check the command order, slot, ring brightness and final status. A blank fixture needs 13 block writes. The writer invalidates the length, writes blocks 2 through 12, verifies the staged body and publishes block 1 last. Replacing print 22 with 189 touches only blocks 1, 11, 12 and 1 in that order. The capability container is preserved.
4. Run verification, check the green result, let the result timer return to play and release ownership. Pass only the resulting storage to a separate controller initialized from the pre-write paired state. That controller has no writer history. Its compiled discovery path requests inventory, system information, the 13 data blocks and another inventory. The response is checked against the expected print and the synthetic tag's identity.
5. With the catalog fixtures, repeat for every printed ID in each of five slots. The 48-byte area after the original capability container must match the Java sticker vector. Supply only the sticker contents to a second simulated board session. Request a native five-slot scan. The compiled callback produces the entry from the selected field. Compare the emitted A3 summary and the A4 and A5 formatters reading that same slot memory with the independent game fixture. The tag placement is a test input. The portable record preserves the supplied leading bytes. The slot callback uses two zeroes for the same eight-byte identity. This does not test physical stacking, original validation, Android collection updates or another board.

**Failure cases.** The same test checks a damaged sticker, a missing body write, a two-second cancel hold and a 32-bit millisecond clock wrap. A remote close and an accepted update are each delivered after the first block write. Both stop further writes. In the update case the test delivers a late timer after cancellation and before disconnect completion. The stock update path reaches the reset request. The test deliberately stops there.

**Ownership.** The [application adapter](pr03_start.c) supplies `golden_pr03_current` for the driver clock and session check. Two queued native scan commands must retire without activity during placement, and game status and idle cues are suppressed while the writer is active. Eight stale connection, update or fault cases fail the ownership check. The firmware still needs physical bus ownership, complete inventory coverage and verification of the light output. A queued software callback returning safely does not prove that an earlier hardware operation has completed.

## Compiled register path

The [application binding](pr03_start.c) uses the stock request preparation and nonblocking submission in the [verified Settings program](probe/PR03.md#register-request-preparation). On database confirmation the adapter requires the SLRC610 window and a complete [radio profile](pr03_start.h). The profile provides ownership, configuration and release. The [configuration routine](pr03_start.c) and [protocol checks](slrc610.c) run on XAP. Ownership and release still need platform bindings. The ordinary reference link defaults to zero for the Type 5 antenna table and scan settings. The [offline packed survey](SLRC610.md#pr03-transmitter-drive) reuses the PR03 drive mode, preserves three transmitter registers and supplies 14 example values. The reader’s response to physical tags still needs validation. Missing any callback or omitting the enabled antenna profile prevented a writer grant in four separate tests.

The reference controller saves 18 live antenna values and 23 protocol values before changing modes. The [direct build](probe/XAP.md#service-and-timer-placement) compares the TX and RX settings to the stock preset before switching. It checks the Type 5 preset just before staging each frame, then checks the native preset and the complete saved state on return. This removes the simulated selector callback. The test device supplies individual register replies. After each protocol load, the callback visits `0x39` down to `0x28`, with the driver setting last. The survey reads and checks `0x29` through `0x2B` without writing them. The older reference test below writes and reads all 18. It uses the same bounded port as the frame driver. The Type 5 test values follow [NXP table 219](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=121) with the synthetic fixture's enabled `0x8F` drive value. The return path takes its values from the saved reader state. In the 16 writer intervals the first and last drive reads use `0x87` instead of the portable trace's `0x8F`. The game interval retains `0x8F`. The test adjusts only those 32 expected values before comparing every byte. These are register operations in a simulator. There is no validated Type 5 calibration for the five physical antennas.

The [register replay](../tools/pr03_radio.py) supplies a dynamic FIFO, synthetic radio and a simulated tag. The compiled controller performs discovery, reads, writing, verification and mode changes. The test executes the two native control calls before every new submission. It checks the shared request state, exercises the embedded two-byte peripheral routine, and validates the resulting trace after running the transaction. The separate full catalog sweep still supplies responses at the frame boundary.

| Trial | Observed in the combined replay |
| --- | --- |
| Center slot, blank mapped Type 5, print 58,231 | Preview, confirmation and a new physical-button event preceded 13 block writes. A fresh scan with no writer history returned the selected print. Of 16,118 transfers, 11,559 followed the C trace with 32 expected drive differences, 1,224 applied and checked antenna settings across 17 windows, and 3,335 verified modem settings before the 145 frames. |
| Slot index 4, replace with print 189 | The preview retained the previous print. Across the millisecond counter wrap only blocks 1, 11, 12 and 1 changed, in that order. A separate game scan recovered 189. |
| Clock conversion | The compiled conversion matched 25 samples around low-word, millisecond and 48-bit wrap boundaries. The test supplies clock values and the division helpers. |
| Nine scan failures | Busy or old completion at entry, busy or completion during preparation, lease loss before staging or after submission, missing completion, malformed completion and loss on operation 1,557 during return to Mode 3, corresponding to operation 1,117 of the original trace. |
| Lost completion on first block write | The tag may already have changed. No retry or additional light submission followed. The result timer released logical ownership while the failed request remained pending. |

Six additional tests interrupted the first settings write or changed readback at `0x2C` or `0x28`, once per direction. All stopped before any tag write. Both setup mismatches restored the saved state without transmitting a frame. Both missing completions and both return mismatches isolated the reader and suppressed further lamp requests.

Eight mixed-mode trials changed just the transmitter or receiver on entry, during Type 5 setup, during native restoration or between the 13-block recheck and the first confirmed write. No tag write occurred. The four Type 5 cases restored the saved native state. The four native mismatches revoked the owner and suppressed lamp traffic.

The nine failed scans, one interrupted tag write, four isolated tuning failures and four native protocol mismatches each run through the stock updater twice with their simulated mailbox contents. The selection result is supplied. These 36 outcomes join the 148 startup and scan cases and the 32 light-failure outcomes below. The combined test never executes a reset, enters a loader or restores firmware. It shows the route available when the event loop continues.

There is a 1,024-poll ceiling on the new wait. The test does not model register timing, actual electrical effects of the two controls, asynchronous interrupt preemption or hardware settling. A second ownership check cannot provide mutual exclusion by itself. The real platform still needs exclusive scheduling across the complete operation, antenna tuning and isolation after failure, plus inventory and verified physical light behavior. Do not start a new transaction on an uncertain port. The [stock light tests](probe/PR03.md#shared-status-transfers) reproduce a stall when a completion is missing.

### Writer antenna selection

The [direct driver](slrc610.c) now uses the [native slot selector](probe/PR03.md#native-scan-callback-and-antenna-controls) at `0x1C8E`. The game keeps its existing slot and an active field. The writer requires an idle field, a valid slot, current permission and a separate exclusive hardware grant. It clears the five selection lines, raises one and enables the field at the end of the Type 5 profile. It then calls PR03 at `0x1BDC` with 1,500. This is a loop count. Its real duration is unknown.

On success the writer restores Mode 3 with the original drive disabled and clears all five selection lines. If communication fails while ownership remains valid it can still clear the lines. If ownership is lost it must leave the pins and bus alone. The platform must take responsibility for isolating a potentially selected antenna. The simulation cannot establish that the physical field is off in either fault case.

The [five-slot test](../tools/pr03_routes.py) exercises the compiled writer and starts an independent game read for each result. The table uses firmware coordinates. Golden requests the center position in its ordinary writer flow.

| Writer slot | Selected PIO | Game report position | Test print |
| ---: | ---: | ---: | ---: |
| 0 | 21 | 4 | 22 |
| 1 | 22 | 3 | 189 |
| 2 | 23 | 2 | 210 |
| 3 | 24 | 1 | 315 |
| 4 | 25 | 0 | 362 |

All 80 writer intervals restored the idle state, including 65 block writes. In separate trials an active field on entry, loss of ownership after selection and a 350 ms delay while settling each stopped the first write. The first two also exercised both modeled updater outcomes. The delayed case restored the saved field and released the lines. The [event test](probe/PR03.md#reference-interrupt-and-callback) separately checks normal submissions and late notifications.

### Live sticker checks during writing

The [writer](board.c) now compares the [live identity and system information](SLRC610.md#checking-the-selected-sticker-before-a-write) with the approved field. The [C fault test](../tools/test_type5.c) keeps the platform field constant while changing the simulated radio reply. Ten changes at each of 19 checks include a missing byte, a different identity in either reply, a status error, a partial system information mask, a DSFID mismatch, changed capacity and the wrong block width. Each of the three host builds stopped all further tag commands in 190 cases. The tests retain the actual tag bytes at the fault and check them again after the result has expired.

The [compiled slot replay](../tools/pr03_routes.py) separately changed the selected tag during placement, the snapshot after confirmation, the final check before the first write, the body update, publication and final verification. Seven cases stopped at the mismatched reply, restored idle state and released the slot without a retry. An unverified tag can contain partial data, or even a complete message if the failure occurred during final verification.

### Deadlines during modem readback

The [timing replay](../tools/pr03_timing.py) runs the combined XAP timer with a synthetic clock. It starts with a blank fixture after preview, confirmation and a fresh button press and release. The next timer must [check the live sticker](SLRC610.md#checking-the-selected-sticker-before-a-write), read all 13 blocks and repeat the live check before it may invalidate block 1. Each frame has an 80 ms budget. The 350 ms operation limit also applies before starting a write. The test advances the clock on each register request and adds 8 ms for each simulated tag exchange. It does not charge the 1,500-count settling loop separately. The [slot test](#writer-antenna-selection) adds a specific expiry inside that loop.

| Injected condition | Register requests | Frames | Elapsed with cleanup | Result |
| --- | ---: | ---: | ---: | --- |
| 50 µs per request | 1,728 | 18 | 230.40 ms | Two target checks, thirteen reads and the first staging write |
| 80 ms pause after the first modem read before staging | 1,666 | 17 | 299.30 ms | No write. Skipped the remaining 22 modem reads. |
| Same pause after the final modem read | 1,688 | 17 | 300.40 ms | No write |
| Link state changed after the first modem read | 1,666 | 17 | 219.30 ms | Write permission revoked. No write. |
| Extra 80 ms waiting for the write reply | 1,719 | 18 | 309.95 ms | One attempt, unverified. No retry. |
| 200 µs per request | 1,348 | 13 | 373.60 ms | Snapshot stopped early. No write |
| 250 µs per request | 1,167 | 11 | 379.75 ms | Snapshot stopped early. No write. |

The initial implementation kept reading all 23 modem registers after the first read exhausted its budget. The [direct driver](slrc610.c) now checks the live game link and the frame deadline before every modem read. Cleanup still needs the antenna and shared port after a timeout or loss of the client. All seven tests checked the saved antenna values, native modem, empty FIFO and release. On the disconnect path the test holds the hardware lease through cleanup while application write permission is revoked. These are simulated schedules. Physical timing, preemption and the hardware lease remain unverified.

Run `python -B tools/pr03_timing.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <local-Golden.apk>` from the repository root.

## Direct game lights and writer isolation

A connection can send a light write on handles 42, 44 or 46 even when the idle timer and initialization paths are suppressed. PR03 acknowledges the request first. An earlier quiet replay then stalled waiting for completion at `0x151B`. The original acknowledgment did not show that the event loop had returned.

The [status guard](pr03_start.c) handles the common call at `0x26E4`. It forwards ordinary game output unchanged. During quiet startup, a latched reader fault or an active writer it lets PR03 finish the command without submitting it. The [negative control](../tools/pr03_lights.py) restores just that call in a disposable copy and reproduces the stall. Tests cover a clear port, a busy port and a pending completion. A normal game using the original synchronous operation can still stall on a missing completion.

The compiled writer uses the [shared submission routine](SLRC610.md#bounded-mailbox) directly. The paired slot pattern matches the [application color layout](probe/PR03.md#shared-status-transfers) for all 7,680 combinations of five positions, six cues and 256 levels. Sixteen failures cover placement and the interval after the first block. Busy, stale, late, three separate losses of ownership, missing completion and invalid completion each stop further activity and keep the outstanding request intact. Both layouts preserved the busy word, the 32 words from `0xE820` through `0xE83F` and the control word `0xF67F` across the modeled updater events and late timer. The two updater outcomes per case bring the total to 216 modeled outcomes, 108 reset requests and 108 ordinary closes. These exclude the separate restart runs.

The test supplies five-slot inventory and exclusive access in place of the two unbound platform symbols. Either missing callback prevents writing. The radio still needs two board callbacks and a validated antenna profile. No color, optical level, button ring or response time has been measured on a board.

## Native slot and reader fault

The [compiled slot callback](pr03_start.c) uses the same radio and current game connection checks as the reader. A player does not have to start the Golden writer. Missing radio configuration keeps the sticker path inactive. PR03 starts A1 or A3, chooses one antenna and performs its native scan. Only the native zero-result branch can try Golden discovery. An already accepted slot keeps its entire ordered list. No software rule attempts to choose which sticker sits on top.

The callback checks the active scan, slot index, list address and empty count. It opens a fresh game token and reads the selected sticker into a private ten-word record. Two matching inventories, complete system information, a mapped four-byte-per-block image, a valid Golden record and a current owner are required. It writes the slot only after success. The original count and status stores, field shutdown, selector release and report formatter then run. A missing tag, a changed second inventory, a bad message, a 350 ms expiry or a lost owner produces no new card. An ordinary read failure keeps status `0xA003`. This branch alone never establishes that the field is blank or writable.

**Why the exit needs a guard.** After a returned reader fault, another register transaction can prevent PR03 from serving Bluetooth. With just the original field-off call restored and the next completion withheld, the center-slot test stuck at `0x151B` on transfer 21 with the selector still active. The [fault test](../tools/pr03_writer.py) repeats that missing-completion case in each of the five slots. The guard requests the native reader-off output, finishes the walk after PR03 clears the selectors, suppresses the incomplete report and refuses the next scan. Each resulting connection is tested with both updater selection results and two reader states.

The replay observes the power request and models the output pin. It cannot measure whether the RF field goes away. A callback must return or report a fault for the guard to work. A trapped CPU, a stalled native operation before that callback, or a failed Bluetooth startup still requires a separately proven recovery path.

## Timeout and reconnection during recovery

The [combined simulation](../tools/pr03_start.py) uses PR03's timer values and delivers each expiry as a separate event. It supplies successful stack responses, profile storage and connection events. The delays are from the program. They are not elapsed times measured on a board.

| Event in the simulated application | What happened |
| --- | --- |
| No phone connects for 37.2 seconds | PR03 cancels the pending connection, requests that advertising stop, enters state 8 and permits sleep. Normal mode sends two indicator commands. Quiet mode sends neither. |
| A phone connects in time | PR03 deletes the advertising timer. After five seconds of inactivity the quiet path omits the direct light command and keeps the two-minute timer. |
| The link drops before the two-minute timer expires | PR03 clears the old connection and requests advertising again. The simulated phone connects again, the reader stays disabled and the updater is reachable. |
| The second timer expires while connected | PR03 requests disconnection. On completion it allows sleep. No update or restart is implied. |
| The independent 300-second callback is invoked by itself | It requests a warm reset without selecting an update. The replay cannot establish whether this callback would run while asleep. |

**Failure controls.** With only the advertising light guard removed and the light bus unavailable, PR03 stalled while trying to start a timeout pattern. With only the five-second light guard removed, it stalled while clearing the pattern. Both failures reached the wait at `0x151B`. The combined test routes the two additional status-mode calls through the existing compiled function. It leaves native timeouts, voltage protection and sleep policy in place.

The reconnect checks cover both manual quiet starts, six diagnostic failures and a reader fault after a successful game connection. Each case gets a successful HCI disconnect completion with no update pending. Using the [Bluetooth controller error codes](https://www.bluetooth.com/wp-content/uploads/Files/Specification/HTML/Core-61/out/en/architecture,-change-history,-and-conventions/controller-error-codes.html), the peer-close reason is `0x13`, the supervision-timeout reason is `0x08`, and the local idle disconnect uses `0x16`. No delayed or failed completion is assumed to restore a link. A new successful connection is supplied when the application requests advertising. The test verifies each timer's callback and relative duration and supplies its ID to the callback. It does not model wall-clock scheduling or radio loss.

**Handoff check.** The combined replay now retains the game state, both connection IDs and the profile words when control moves to the updater test. The preceding link handlers must have reached state 4 and recorded the same connection ID in the Bluetooth and game contexts. A control with state 3 and two controls with a changed ID are refused. The standalone updater test separately supplies both persistence cases. The stored profile and application selection are simulated. No test writes board storage.

## Holding DropMix during power-up

The [compiled selector](csr_boot.c) uses the native button sample from the power-on callback and a fresh press reading at the start of application initialization. The [A05 entry points](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/main.h#L20-L58) provide the previous sleep state only at initialization. [A05 distinguishes cold and warm power-up](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/sleep.h#L22-L53) from a warm reset. Two pressed samples on cold power-up, warm power-up or an application-triggered warm reset request recovery for that run. This covers a reboot with clean diagnostics that previously started the reader again. Dormant, hibernate and unknown reasons cannot initiate it. The [SDK startup contract](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/main.h#L20-L58) allows initialization after an HCI reset. The replay requires a fresh early callback before initialization. Initialization alone does not establish the two samples. There is no measured hold interval. The physical button press used to wake a sleeping board may follow a different sequence.

Call `golden_csr_recovery_boot` before sampling diagnostics and before starting any peripheral. A positive result disables Golden, including writing, until RAM is reinitialized. On release, reconnect or a second application initialization the flag stays set. Never initiate a firmware transfer from the gesture. On a negative result continue with normal fault checks.

The [offline experiment](probe/PR03.md#power-button-and-advertising) models the application choosing a quiet startup route on that result. It keeps the link context, voltage check and stock update interface available, skips antenna and light startup and prevents link completion and scan requests from restarting the reader. The test separately suppresses status effects and peripheral power commands. The compiled selector does not install these routes in PR03. The [timeout tests](#timeout-and-reconnection-during-recovery) cover additional callbacks in the combined simulation. Actual power state transitions, wake-up reasons, other pending callbacks and timer execution during sleep remain unverified.

The design can help if the CPU can restart and enter the application before NFC causes trouble. It cannot recover from a failed application load, a fault before that decision or a broken Bluetooth stack. The underside reset is described for [reconnection in the manual](https://assets.ctfassets.net/n049lqx8trg9/2iEZOus3C7G1PZ7Z1VG1Bm/4365d6875faaa4b7e43529164b38addb/Dropmix.pdf#page=1). No loader gesture has been established on stock hardware. Keep the only board on PR03.

### Sampling the button during preview

The PR03 adapter rearms its 20 ms timer only after [the callback](csr_runtime.c) returns. The first survey controller was performing another five-antenna sweep while waiting for the user. In the register timing model a 100 ms tap starting 1 ms after the previous sample was detected with a 25 µs register cost but disappeared between samples at 50 and 75 µs. The simulated intervals between samples were 86.025, 104.250 and 123.375 ms respectively.

The [survey controller](golden.c) now leaves the reader idle during preview and while awaiting the physical press. It still samples the pin and checks the session, connection and cancel hold. On a qualifying release it surveys all five positions and rechecks the complete snapshot. It repeats both checks before the first write. A sticker moved during preview therefore triggers rejection on confirmation when the field or contents no longer match. It can no longer signal a changed field immediately while awaiting the press.

The [compiled regression](../tools/pr03_survey.py) covered 20 starting offsets for a 100 ms tap at 50 µs per register. The model sampled every 20 ms while armed. Early input, a short pulse, overlong input, a two-second hold, a stale session, sticker removal, another occupied slot, modified bytes and withdrawn permission all prevented writing. The 20 ms interval excludes the physical LED and scheduler costs.

### Radio time and write limits

The flat 8 ms allowance below can be too short. In the [26.48 kbit/s mode](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=13), the system information exchange uses 10 request bytes, 15 response bytes and four CRC bytes. Even without framing, that takes 8,762 µs rounded up. Reading SLIX-S protection uses 13 bytes in each direction plus four CRC bytes, or 9,064 µs. The [grouped read](SLRC610.md#reading-the-writable-area) has a 12-byte request, 31-byte response and four CRC bytes. Its wire time is 14,200 µs, and it replaces six single-block exchanges.

The [timing test](../tools/pr03_survey.py) charges 1,500 µs for each of five field delays. For a responding frame it uses the larger of 8 ms or the rounded wire time plus 1 ms. An empty position waits through polling. A write also incurs a simulated 20 or 40 ms delay between the block change and receipt of the reply. The [SLIX2 specification](https://www.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=15) describes the command. These delays are stress inputs, with no measured C3410 or sticker timing. The table covers only the first staging block. Its acknowledgement still requires later readback.

| Sticker | Register cost | Added write delay | First write sent | Cleanup complete | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| SLIX2 | 25 µs | 20 ms | 179.999 ms | 211.574 ms | Acknowledged |
| SLIX2 | 40 µs | 20 ms | 204.904 ms | 238.624 ms | Acknowledged |
| SLIX2 | 40 µs | 40 ms | 204.904 ms | 258.624 ms | Acknowledged |
| SLIX2 | 50 µs | 20 ms | 217.574 ms | 252.724 ms | Acknowledged |
| SLIX2 | 60 µs | 20 ms | 232.164 ms | 268.744 ms | Acknowledged |
| SLIX2 | 75 µs | 20 ms | 257.199 ms | 295.924 ms | Acknowledged |
| SLIX-S | 25 µs | 20 ms | 269.277 ms | 300.852 ms | Acknowledged |
| SLIX-S | 40 µs | 20 ms | 305.912 ms | 339.632 ms | Acknowledged |
| SLIX-S | 40 µs | 40 ms | 305.912 ms | 359.272 ms | Changed, unverified |
| SLIX-S | 50 µs | 20 ms | None | 329.502 ms | No write |
| SLIX-S | 60 µs | 20 ms | None | 352.532 ms | No write |
| SLIX-S | 75 µs | 20 ms | None | 359.188 ms | No write |

A repeated inventory and size request had pushed the first SLIX2 command to 347.736 ms at 50 µs per register and 1 ms overhead. The [direct controller](board.c) now reads the snapshot in the same antenna window as the five-position survey. It rechecks identity, size, permission, locks and the destination bytes before writing. A different UID, a changed capacity and three truncated block responses each stopped an overwrite of 22 before the first write.

An initial 20 ms reserve let both models finish at 50 µs per register before adding programming time. With an extra 20 ms per write, both stickers changed and neither returned a verified result. The controller now checks the live connection and clock after the final block read and declines to start a block once 310 ms of the 350 ms window have elapsed. This leaves 40 ms at the decision point for command setup, programming, reply and cleanup. At 40 µs per register and 20 ms of programming, grouping the SLIX2 body reads reduced the staging interval from 26 to 16 frames and cleanup time from 334.944 to 238.624 ms. On SLIX-S the three slow register cases stopped before writing. An unexpectedly long programming cycle still left a changed SLIX-S sticker and an unverified result. The controller did not retry. All 12 cases released the antenna and retained both updater outcomes.

The [boundary test](../tools/pr03_survey.py) advances the clock just before each of the four writes needed to replace 22 with 189. At 40 µs per register and 20 ms added write delay, all four trials at 309 ms sent one command and finished cleanup within 350 ms. Each trial at 310 ms stopped before transmitting that command. Earlier blocks can still have changed. After any interruption, read the sticker again. The simulation excludes CPU execution and Bluetooth scheduling. The deadline does not guarantee cleanup by 350 ms.

### Survey switching and timing

The [survey replay](../tools/pr03_survey.py) runs the [active inventory](SLRC610.md#five-antenna-nfc-v-survey) against modeled radio registers. With [fresh permissions](SLRC610.md#sticker-permissions-before-each-block) and idle button sampling, a generic simulated blank tag took 16 sweeps, 13 block writes and 24,965 register requests. Overwriting 22 with 189 took seven sweeps, four writes and 13,823 requests. Each run took six snapshots, saving 1,008 requests compared with the earlier 25,973 and 14,831 requests. The two earlier extra sweeps during preview had already been removed. Each sweep restores Mode 3 once. Restoring it separately for each antenna previously took 41,907 and 24,033 requests respectively. Both approaches read the result from a fresh game session with two leading zeroes in the new record.

The replay presented a wrong drive-register readback after each of four field-off and four field-on writes. Every case stopped before the next antenna's inventory command and retained the two updater decisions. Another 12 cases exercised occupancy conflicts, missing replies, failed permissions, incomplete reception, bad status and a reply that began during cleanup. They issued no block read or write. A completely quiet field kept the writer waiting. A second sticker, withdrawn approval and disconnection each prevented the first write after confirmation.

The following inputs exercise the first staging write on the generic fixture. They advance a simulated clock per register submission and add 8 ms per responding frame. A quiet antenna advances through actual polling in this model. Processor cycles, antenna settling time, Bluetooth scheduling and physical RF variation are excluded.

| Cost per request | Register requests | Frames | First write issued at | End of cleanup |
| --- | ---: | ---: | ---: | ---: |
| 25 µs | 3,486 | 24 | 235.575 ms | 247.150 ms |
| 50 µs | 2,846 | 24 | 287.150 ms | 302.300 ms |
| 75 µs | 2,565 | 23 | No write | 344.375 ms |
| 100 µs | 2,273 | 21 | No write | 363.300 ms |

Faster register operations permit more polls inside the listening interval. The decision to start a write must come before 310 ms. The 350 ms limit guards new RF work. Cleanup can finish later. The NXP models with page permissions require two extra frames in the first write tick. One belongs to the full snapshot and one to the final destination check.

| Model | Cost per request | First write issued at | End of cleanup |
| --- | ---: | ---: | ---: |
| SLIX2 | 25 µs | 156.575 ms | 168.150 ms |
| SLIX2 | 50 µs | 193.150 ms | 208.300 ms |
| SLIX2 | 75 µs | 230.725 ms | 249.450 ms |
| SLIX2 | 100 µs | 267.300 ms | 289.600 ms |
| SLIX-S | 25 µs | 256.125 ms | 267.700 ms |
| SLIX-S | 50 µs | 312.250 ms | 327.400 ms |
| SLIX-S | 75 µs | No write | 359.875 ms |
| SLIX-S | 100 µs | No write | 363.400 ms |

Both 50 µs samples return the reader within 350 ms on the flat clock. With [longer frames and field delays](#radio-time-and-write-limits) the SLIX-S model stops before writing at 50 µs. The SLIX2 model with MBREAD finishes the first block within the deadline. This simulation cannot show whether Bluetooth will survive that delay. Measure actual service latency and settling before enabling writes.

### Interrupting the active survey

The [survey replay](../tools/pr03_survey.py) saves independent copies of the XAP memory, sticker and write history while a modeled SLIX2 sticker is being written. Each pass records four quiet listens in neighbouring positions, eight field transitions, the final page status request before the first write and the last verification read. The replay also captures the selected antenna before and after submission of each of four commands. The controller asks the selected tag to stay quiet, listens for another tag, returns the selected tag to Ready and checks its identity again. The test requires that the compiled approval function is installed and that those four operations leave sticker data unchanged. Two further snapshots bracket each write. A blank sticker takes 13 writes for 48 checkpoints. Replacing 22 with 189 takes four writes for 30 more checkpoints.

The two write states bracket submission of the transceive command to the reader. The second has an auxiliary register completion awaiting acknowledgment. The simulated tag changes immediately at submission. A physical radio command could still be in progress at that time. The model checks that no other block changed. For an overwrite, five fresh scans cover the original, the invalidated length, both partial updates and the published replacement. This exercises an actual change to the length field, which a blank tag with an already empty length cannot demonstrate.

At each point the [packing test](../tools/pr03_packing.py) starts a separate simulated CPU twice. The first run reloads the resident tables and holds the button through both startup samples. The second retains the live high memory, including the previous routes, and starts with the button released. The test removes the normal controller and decoder from execution on both paths. It checks for the 281-word service table with the GD01 revision, a cleared writer and timer, the same pending peripheral data and an idle reader and display. It exercises initial connection, peer close and timeout followed by reconnect. For each connection it tests both storage variants and both busy states against eight updater cases.

This uses the PR03 application callback path after a supplied warm reset. A real reset might load different code, clear more or less memory, leave the field energized or never reach these callbacks. The test stops at the reset request or ordinary close. It does not run a loader or program persistent storage.

### Shared port and game reports

The packed [controller adapter](pr03_start.c) grants register and indicator transfers to one caller at a time. A normal scan requires a free port. A writer needs its own reservation outside a scan. Update selection denies both. A failed restore keeps the port unavailable through later release calls. This covers serialized application callbacks. The tests still supply interrupt timing, the antenna profile and hardware access.

An early version noticed contention after creating a writer session. That consumed a request and could leave a timer running. [The board controller](board.c) now checks for an active scan, a reserved or unavailable port, a busy peripheral, an unconsumed reply and a pending update before enabling the reader or beginning the session. Each submission rechecks access. The [compiled tests](../tools/pr03_packing.py) cover 16 ownership decisions, two failed restores, four refusals without a session or timer, three retries on the same connection and eight updater outcomes while preserving the pending request. The [register replay](../tools/pr03_radio.py) uses the compiled ownership functions for 16,118 transfers during a simulated write and rediscovery.

PR03's A3 and recurring A1 scans now supply the [read-only game report](probe/README.md#five-slot-board-report). Clear the old observation and mapped bitset before dispatch. Mark a mapped slot only after publishing its verified game record. At the normal notification, observe the five counts, five results and current mask before forwarding the original event. The user sees left-to-right slots. The adapter reverses the native wire order. A scan expires three seconds after it began. No result grants permission to write.

The [direct writer](board.c) requires one complete game scan less than three seconds old when the paired client requests a new session. A missing or partial observation, stack, multiple occupied positions, contradictory status or reader error prevents entry. A single observed game card is eligible for inspection only at the reported position. A fresh full scan can clear a refusal. Recognition alone never authorizes a write. The game report cannot prove that a field is clear. Independent permission and the live five-antenna survey remain mandatory.

**Android command format.** The [ARM64 test](../tools/test_game_app.py) runs the A3 builder from `0x16E05B8` to `0x16E060C` after supplying the mode and an allocated byte array. Both original 1.9.0 and Golden 1.3.1 produced second bytes `9F`, `BF`, `DF` and `FF`. Stock PR03 keeps all eight bits in its request context and visits positions 4 through 0 for each command. The [observer](pr03_start.c) takes the low five bits for the slot mask. It leaves PR03's request and response unchanged. Earlier tests used only plain masks from 0 to 31 and missed the mode bits.

**When scans can pause.** In each ARM64 app, the reader calls `BoardLightController.ShouldSupressCardCountRequest` at `0x16E0448`. In an isolated replay with no outstanding detail request and the reader flag at offset `A8` clear, the reader returned before preparing A3 for light state values 3, 6, 7 and 8. The other 12 values tested between 0 and 15 reached the packet preparation path. These are supplied numeric states. This test does not identify the state on the real home screen, prove how often scans run or establish that Swaps can receive a fresh report. Keep the game's light and scan logic intact.

The [GATT replay](../tools/pr03_packing.py) checks a two-card native stack, partial scans, all five mapped positions, removal and replacement, the sequence rollover and the three-second boundary. Separate inputs at the observation callback exercise contradictory counts and results, invalid masks, saturation, false mapped flags and a clock rollover. Reading handle 59 leaves the native slot data unchanged. A recognized count does not establish RF coverage or physical order in a mixed stack.

### Recovery when the button is released

The initial quiet code skipped the normal button mask. That still left a risk if an input change was already queued. In a replay of the whole PR03 system handler, a release in either connected state incremented the game queue. A zero return from the previous quiet callback at `0x0704` is a reportable result. PR03 ignores a return of 3. The routes for other game states at `0x06FC` and `0x071A` also precede different actions.

The [resident handler](golden_rescue.c) now acknowledges a queued PIO change before PR03 can interpret it. This suppresses **all** PIO changes in quiet recovery, including an event with several input bits. Wake, low battery and the separate peripheral completion still go to PR03. The [compiled test](../tools/pr03_packing.py) injects a mixed input after reset, a release before advertising, another while advertising, another after ATT opens, then three button changes on each connected link. It supplies the peripheral window at `0xE820` for event 3, as in the [A05 interrupt replay](../tools/pr03_irq.py). It checks the pending acknowledgement, native state and peripheral data. These remain separate tests. No physical interrupt delivery or concurrent event during a table copy is implied.

In the retained-memory stress case, the reset callback now restores the quiet destinations **before returning**. The initializer clears the controller state. Only a successful decode can install the normal destinations. A further test supplies the flags for failed startup diagnostics after a good decode. The connected handler suppresses game input in that state. A later reader failure on an already initialized board must still release normal play. The regular play control supplies a debounce result and checks the native enqueue.

**Physical limit.** The [A05 sleep contract](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/sleep.h#L165-L187) specifies a RAM reset on wake from Dormant or Hibernate. Those wake reasons do not qualify for the manual gesture. Treat the retained case as a stress test only. [Hasbro's instructions](https://fccid.io/m/7080b0e4b65ce65d43ffd9415229b26ca17f153b74da905ddc8daeb50e167a52.pdf#page=1) describe the underside reset for reconnecting. The [SDK build configuration](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/xide/config/uenergyprops.xml#L289-L304) distinguishes the application update file from the loader. No verified forced Bluetooth loader procedure was found. A hang before the resident callbacks, a missing loader or an unusable Bluetooth stack can prevent Settings recovery.

### Registered recovery and Bluetooth callbacks

The [offline replay](../tools/pr03_packing.py) now calls the registered [resident functions](golden_rescue.c) for power-on, application initialization, service lookup and Bluetooth events. The power callback runs the original PR03 routine. On a fresh load, two pressed samples on cold power-up, warm power-up or warm reset select the quiet path. The initializer records a destination before attempting to expand the controller. If the decoder refuses the input, startup also stays quiet. The test removes all Golden controller instructions during quiet runs. On a held start the decoder, data and normal callback table are unusable too.

**Why retained RAM matters.** After normal startup, the active table points at the Golden controller. The packed program, decoder and normal callback template no longer exist in their initial form. A second power callback with that RAM still present must avoid both the decoder and the previous callbacks. The first attempt to restore only the quiet destinations failed because the SDK's 66 timer words still contained stale data. The reset callback restores the separate quiet table. The initializer clears all 385 working words, including the timer storage, before entering the stock application.

The reset wrapper marks a previous decision with a temporary value of 2 in the early button word. The native sample in this test is 0 or 1. The next application initializer consumes the marker even if the button was released. It leaves the board in quiet mode until a fresh load. A second call to the initializer without a power callback keeps the existing decision. These are two distinct callback sequences. The physical reset switch and a wake from sleep have yet to be mapped to them.

**What ran.** The test uses indirect calls of the original width at 13 kinds of peripheral and game operations in the [temporary RAM layout](probe/XAP.md#one-contiguous-controller-load). The XAP code chooses the table. Each of the following 11 quiet starts registered the first 281 service words, repeated initialization without the decoder and ran a supplied Bluetooth connection without reader or lamp submissions.

| Startup | Cases |
| --- | ---: |
| Both button samples pressed on the three qualifying starts | 3 |
| Decoder refused a bad class or sum | 2 |
| Reader or lamp stalled, followed by a fresh load and a held warm reset | 2 |
| Same two stalls, retaining the previous normal addresses, with the button held or released | 4 |

The retained tests preserved the earlier active and fallback tables and pending peripheral state. They destroyed the controller, decoder and working memory before calling the reset wrapper. The service prefix and resident code remained intact. In all six restart cases the pending peripheral window stayed unchanged. A separate low-voltage case still refused startup.

**Interrupted table change.** Separately, the replay constructed all 17 whole-word boundaries of each direction of a sequential table copy, including zero and 16 words replaced. It supplied a new CPU and power callback with the button released. All 34 combinations reached quiet registration without the controller or any peripheral submission. This check starts from a constructed table state. It does not interrupt the SDK routine itself or test event delivery during the copy.

**Selection results.** Each quiet start used its first connection and two new connections after peer close or timeout. Each link exercised both reader busy states, both stock storage branches and eight outcomes from the [selection test](../tools/pr03_selection.py). These 1,056 cases include 396 unknown current-application reads, 396 refused selections followed by ordinary close, 132 first-attempt successes and 132 successes on an explicit second request after a failed commit. The retry uses the same simulated connection. It does not establish automatic retries by Settings. Only the 264 successful cases ran both power-off handlers and reached the reset request.

**Limits.** The replay supplies the restart, registrations, ROM and SDK behavior, memory placement and copies, Bluetooth responses and storage results. It assumes the original power callback and initializer run in order without another user of the early button word or an intervening event. Asynchronous events during a table change, a damaged fallback table, a CPU that stays frozen or failure to load the application can still defeat this path. See the [memory calculation](probe/XAP.md#resident-callback-link). Physical Bluetooth access and loader entry after a crash remain unverified.

### Recovery before unpacking

The first version of the [separate selector](golden_rescue.c) addressed a specific risk in the [packed controller experiment](probe/XAP.md#initial-packed-program-experiment). It can choose the PR03 service path before any Golden controller code is available. This is an application-level recovery mode. It still requires working startup, memory initialization, Bluetooth, service records and firmware update support.

The test supplies an initial 16-entry table of quiet callbacks. The original power callback sets up PIO 15 and takes the first reading. The selector reads it again if the first sample was down. A held cold start, warm power-up or warm reset leaves the quiet table in place. A regular start attempts to decode the Golden program. Only successful decoding requests the copy of the 16 normal destinations. On a decoder refusal, the selector clears the alternate-button flag and keeps the quiet table. A decoder that never returns would still require a fresh restart.

In quiet mode the PR03 initializer receives the first 281 service words including the GD01 revision and the native link-event handler. Reader, light and scan calls are suppressed. The low-supply case retains the two native power-off requests, disables button events and requests sleep without registering a service. Holding the button starts no update by itself.

**Offline results.** The [test](../tools/pr03_packing.py) covers six startup reasons and all four pairs of button levels. It overwrites the controller, decoder, metadata and normal table in simulated memory for each of the three qualifying gestures. It removes the controller instructions from the quiet test. The other 21 cases use an invalid class to confirm that they attempt decoding. The valid normal control restores the entire program and registers 316 words after 30 reader submissions and three status submissions.

The three held cases and two separate input failures each reached a simulated connection. The test exercises the first idle timer and two scan requests with no peripheral replies. It checks the original connection and fresh connections after a peer close and a timeout. For each of the 15 links it tries a clear and a busy reader, with both updater selection results. **Thirty acceptances reached a reset request and thirty refusals closed normally.** No physical reset, loader, file transfer or PR03 reinstall was tested.

**Repeated initialization.** The [A05 application contract](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/main.h#L39-L55) also allows initialization following an HCI reset. Each of the five quiet test cases independently called the selected initialization destination a second time after releasing the button and clearing the temporary decoder. All five requested the same 281 service words without calling the selector again or starting peripherals. This verifies a second call through the existing table. It does not exercise the HCI reset or guarantee that the actual firmware will use the same destination.

**Missing completion followed by a simulated restart.** The test also starts twice from the successful decode, withholding the first reader completion in one case and the first light completion in the other. Both stopped at PR03's synchronous wait with a pending transfer. The test supplies a new CPU context and resident startup data, retains the interrupted native working memory and peripheral registers, and runs the stock startup clear. With the button held on a warm reset and the packed program unavailable, both cases reached the quiet service path. The outstanding peripheral window remained unchanged through simulated connection and scan requests. These two additional starts passed 24 updater outcomes, bringing the total to **84**. A forced restart and successful resident reload remain test inputs. The CPU cannot serve Bluetooth while stalled.

**Integration limits.** The replay invokes the resident decision after the native power callback. It supplies both initial tables, RAM placement and callback registration, then uses the chosen destinations at the modeled call sites. SDK copies, memory clears, link and selection results are simulated. The experiment assumes one decision per fresh application load and no concurrent access to startup scratch memory. A retained-RAM wake, repeated entry through the selector, an interrupted table copy, missing resident code or an invalid service prefix could break those assumptions. Actual early dispatch, reload behavior and loader access after an unbootable application remain unresolved. Keep the board on PR03.

### Button level during a reconnect

The [button and fault replay](../tools/pr03_hold.py) combines all six tested startup reasons with four pairs of button samples and six fault or read-error results. Each start gets successful Bluetooth events followed by a supervision timeout and a second connection. The test changes the button level between the two connections. It supplies a pin level without synthesizing physical edges. The 18 manual starts skip diagnostic reads. The other 126 starts use the supplied fault or uncertain diagnostic result. Three additional starts with clean diagnostics keep the button pressed through the second connection and the simulated Settings handoff.

Across 147 runs the quiet application acknowledged 441 display requests and handled 294 game requests with no reader or lamp submissions. It retained the stock service table throughout the test. Each run tried two storage paths and both results of the simulated selection, for 588 outcomes. Successful selection ends at the reset request. The simulation supplies a functioning application, a fresh processor and the stack responses. It cannot establish whether the physical button, watchdog or underside reset will start an application or loader.

A second test starts with the quiet application connected and releases the button. Neither release nor an ordinary close after a refused selection changed the recovery flag. It then copies the previous application RAM to a fresh simulation, replays startup clearing and checks the next connection. Of 54 supplied restarts, 18 unheld starts with clean diagnostics restored normal initialization. The 18 held and 18 saved-fault starts stayed quiet. A normal restart here means the same application ran again. No stock firmware was installed.

```text
python -B tools/pr03_hold.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <local-Golden.apk>
```

### Re-entry after an interrupted request

The [restart test](../tools/pr03_reboot.py) begins by stopping the simulated application in its original synchronous wait at `0x151B`. It does this 178 ways. It then supplies a fresh CPU context, the same loaded program and the usual SDK entry calls. It carries the interrupted application's zero-initialized memory, the peripheral window from `0xE820` through `0xE83F`, the control word at `0xF67F` and the last modeled antenna selection into the next run. The original startup clear resets the software busy word. The test leaves the request data in place.

| Failure site | Stops tested |
| --- | ---: |
| First initialization, reader and status | 30 + 3 |
| Link completion, reader and status | 30 + 2 |
| Silent scan, each of five selected antennas | 22 × 5 |
| Direct game display, one per handle after the reply | 3 |

For each interruption, the manual tests use cold power-up, warm power-up and warm reset with the button down at both samples, then release it. The old completion is absent, present on entry or delivered after registration is requested. All 1,602 cases used the 56 stock attributes, requested advertising, processed supplied connection events and left the modeled bus alone. Another 356 cases supplied a warm reset without the button and either an application panic or firmware fault. They reached the same quiet path through diagnostics. On every reconnect the phone model sent all three direct game display commands before Settings. All 5,874 requests received replies with the interrupted peripheral state intact. Each of the 1,958 restarts exercises [both stock selection branches](probe/PR03.md#stock-selection-and-storage) with two simulated storage results. All four runs start from the same reconnected state.

The 24 negative controls kept the reader unresponsive and supplied clean diagnostics. A cold power-up and a warm reset without the button both stalled again before registration. A reset reason and a power-up reason are distinct inputs. Pressing the physical reset switch has not been shown to provide either specific reason on a C3410.

The test supplies a new start. It does not obtain one from a frozen CPU. The simulated quiet code leaves an already selected antenna untouched when the model retains it. Physical pin reset levels, residual power and RF activity remain unknown. It also assumes the program loads, the Bluetooth stack starts and the simulated peer connects. This is evidence for a recovery option inside a working application. It does not demonstrate an independent loader or a PR03 reinstall.

```text
python -B tools/pr03_reboot.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <local-Golden.apk>
```

### Recovery from the packed writer

The [checkpoint test](../tools/pr03_interrupt.py) takes the 31 blank-write snapshots described below and another 13 snapshots from overwriting print 22 with 189. The overwrite changes blocks 1, 11, 12 and 1. Both sets include the opening request, tuning, a modem check, the two sides of each changed block, return to the original protocol and the first verification read. Each checkpoint requires the compiled writer to be inside its timer callback with the port reserved. A separate simulated game scan sees only the saved tag bytes. It can recover the old card before invalidation or the new card after publication. It never recognizes a partial card.

The [registered restart test](../tools/pr03_packing.py) starts a new CPU context twice per checkpoint. Both use the warm reset reason and retain the interrupted peripheral request. The first supplies a fresh application load and two held button samples. The second retains the previous writer RAM and normal callback table and releases the switch. The test makes the controller instructions unavailable in both cases. On a retained start, the previous entry marker selects quiet startup before the controller can run. Only the original service table is registered. The test rejects an armed writer timer, an outstanding writer claim, access to the peripheral or a change to the pending request.

The 88 supplied restarts passed the following update checks.

| Per restart | Cases |
| --- | ---: |
| Original connection, peer close and link timeout followed by reconnect | 3 |
| Idle or busy peripheral for the update request | 2 |
| Native selection branches | 2 |
| Read, selection and retry outcomes | 8 |
| Total per restart | 96 |

Across 8,448 outcomes, 3,168 unknown reads and 3,168 refused selections did not request reset. Another 1,056 selections succeeded immediately and 1,056 after a retry on the same connection. Only those 2,112 reached the modeled reset request. No loader ran and no physical PR03 transfer took place. This depends on a working application entry point, intact resident code and tables and the supplied restart. It gives no guarantee against power loss during a firmware update.

### Interrupted sticker writes

The [writer restart test](../tools/pr03_interrupt.py) takes **31 separate memory snapshots** from an uninterrupted run of the combined XAP timer. Each snapshot starts its own replay. The successful control writes a blank fixture, verifies it and releases the writer. Its later RAM changes cannot repair the saved snapshots.

| Interruption point | Snapshots | What the application had observed |
| --- | ---: | --- |
| First reader submission, antenna programming and modem check | 3 | A request without a completion |
| Before the simulated reader receives each of the 13 write commands | 13 | The previous contents in the tag model |
| After the reader model applies each command, before the application consumes the completion | 13 | A pending completion, no verification |
| Final antenna return and the first verification read | 2 | A pending completion |

A held start runs for all 31 snapshots under cold power-up, warm power-up and warm reset. Sixteen pending requests without a reply also exercise an immediate reply and one arriving after service registration is requested. The other 15 have a pending completion on entry. That gives 189 held cases. Two supplied diagnostic faults per snapshot add 62 warm resets without a button. All **251** cases bypassed bus startup, registered the stock service table, requested advertising and processed simulated connections. The tests checked 753 display acknowledgments and 1,004 [stock selection decisions](probe/PR03.md#stock-selection-and-storage). These use two storage branches, each with an accepted and refused commit. Accepted selections reach the reset request. Storage and reset are simulated.

The 62 ordinary warm-reset controls use no button or saved fault. They run the [native bus initialization](probe/PR03.md#auxiliary-startup-after-an-interruption) with two schedules. When the auxiliary processor completed startup first, all 31 attempted a new transaction and waited indefinitely under a deliberately missing reply. With auxiliary startup delayed, 16 reached the same wait and 15 reached the submission boundary with a previous reply still present. The test stops at that boundary. The physical timing and result are unknown.

Recovery suppresses new indicator submissions. A physical light or antenna already active at the interruption might remain active. The observed shutdown selector for mode 14 sets a software flag, with no observed display transfer on that path. No case simulates a working bootloader, physical power transition, tag programming in progress, analog reader state or a real Bluetooth transfer. The recovery gesture requires a fresh application start. Treat the contents of a sticker interrupted during writing as **unverified** until a fresh read succeeds.

```text
python -B tools/pr03_interrupt.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <local-Golden.apk>
```

### Recovery options by failure

| Where execution stops | What can help | Evidence still needed |
| --- | --- | --- |
| A Golden transaction stops receiving completions | Bound the wait, stop all peripheral requests and keep processing application events | The [mailbox test](SLRC610.md#bounded-mailbox) returns on timeout. Native waits and peripheral ownership still need integration. |
| A freshly initialized application can run before the failing peripheral | Enter the quiet path with the button, or inhibit reader access automatically on a saved fault | Validate event order and actual Bluetooth discovery with the reader and indicator bus unavailable. A power cycle may lose a fault record. |
| The application starts but normal connection triggers a second reader setup | Defer all optional work until explicit game or writer use. Keep the normal updater reachable during that interval. | Delaying only the first scan leaves startup and link-time status transfers exposed. Test reconnection, the normal card flow and power behavior. |
| The application never starts or its Bluetooth stack fails | A manufacturer-supported recovery path independent of that application | Demonstrate the loader with the application unavailable, complete installation of PR03 and verify cold restart, version and original-card play on recoverable hardware. No such route has been established here. |

## Startup sequence

1. Keep the original reset handling, game and updater initialization. The [A05 application callbacks](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/main.h#L21-L56) have several entry paths, including wake and HCI reset. On the serialized application loop, call `golden_csr_start(NULL, false, false, now)` when diagnostics are available and before the application clears them. Review the reconstructed [reset](probe/pr03_control.c), [initialization](probe/stock_c/settings.c) and [event paths](probe/stock_c/link.c) when evaluating that location. The proposed Golden hook belongs to the experimental build. The matching PR03 code preserves factory behavior.
2. The first call reads the [application panic](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/panic.h#L25-L74) and [firmware fault](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/fault.h#L14-L34) once. Both operations must succeed and return their defined no-error values, `PANIC_NONE` and [firmware fault ID 0](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/doc/reference/fault.xml#L6-L15). A missing output, nonzero record or read error disables custom initialization for this run. The hook clears no records and writes no persistent data. A stale record can keep the extension off across boots.
3. Pass the verified [radio callbacks](SLRC610.md) and both native service readiness flags on every change. On a clean start the hook registers the restricted SLRC610 driver after both services become available. Registration does no tag I/O. False leaves application startup and the stock services running under their own handlers. Never use a false return to skip normal Bluetooth or OTA setup.
4. On loss of either service, notify the hook immediately. It revokes the current owner and pending write. Keep ticking the controller so it can show the result and release the button and lights. After services return, bind a new owner and require an explicit [game start](GAME.md#controller-interface) or [writer request](WRITER.md). Merely reconnecting cannot resume a write.
5. For a real update request, revoke the controller with `board_prepare_update(golden_csr_now())`. After outstanding callbacks return, call `golden_csr_quiesce()` from the outer loop. A false result means cleanup must be retried after the callback returns. A true result confirms the extension stopped for the run. The original application owns the update transition. No readiness change can clear the stop or a recorded reader fault.

A zero panic code can also mean the firmware reset the persistent store. Fault response depends on platform configuration. A hang may leave no record or prevent another boot entirely. This design covers a reported fault after execution resumes. It supplies no independent loader entry and makes no change to watchdog, reset or storage settings.

### Can the background tick recover a stalled scan?

The A05 [timer interface](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/timer.h#L138-L166) describes an optional background tick sourced from the internal watchdog. It starts disabled and arrives as an ordinary event in `AppProcessLmEvent`. A blocked dispatcher cannot rely on that event to run. The [fault interface](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/fault.h#L14-L30) separately describes configuration-dependent watchdog behavior.

Using the verified A05 ROM reference, `AppBackgroundTick` resolves to `0xE792`. A read-only scan of the Settings application found no matching direct relative call or two-word immediate. The same direct-call search found the reset registration at `0x3C03` and the known warm-reset call at `0xD03`, using the final word of each instruction. This narrow check cannot establish indirect calls, watchdog configuration, a reset after a real lockup or a way to enter the loader. The application timer and the physical watchdog are separate questions.

## Protect both native reader starts

On a cold start, sample [the reader decision](csr_boot.h) with `golden_csr_reader_allowed(now)` before the first reader call, while diagnostics are available. The first `golden_csr_start` performs the same check if it runs earlier. The result permits only native work. Golden still requires both services. A recorded panic or firmware fault, a read error or a missing output keeps reader access off for this boot. The update and runtime fault latches also prevent new work.

The optional `golden_csr_run_reader(context, task)` wrapper calls the original task with its original argument and returns its result. Before sampling, with a missing context or task, or after a stop, it returns zero without touching the bus. Keep the original error handling and event loop running. The [connection replay](probe/PR03.md#second-reader-initialization) checks three locations in separate test programs.

1. Gate the native reader initializer during application startup.
2. Gate it again when Bluetooth signals link completion. Preserve the preceding connection setup.
3. Let the native timer callback retire its timer ID before gating the scan dispatch. Otherwise a stale ID remains in the context.

Also consult `golden_csr_reader_allowed` before submitting [shared status traffic](probe/PR03.md#shared-status-transfers) while isolating a failed bus. These status commands can enter the same wait as the reader. The test models that decision separately because the status submitter has a different calling convention. Do not pass the status function as a reader task.

The wrapper cannot interrupt a task it has already called. An unrecorded first stall can still block the application. A platform integration must also establish which other native reader callers are reachable. No hook is installed in the device or in the Settings file.

## PR03 behavior before registration

Once connected, the [stock application event path](probe/PR03.md#stock-update-event-path) needs a running dispatcher both to process the update and to handle the completed disconnect. A Golden mailbox timeout returned to that dispatcher in the bounded test. The reset request was reached, with the peripheral transaction still pending. No loader entry or post-reset behavior was modeled.

The [startup replay](probe/PR03.md#recovery-during-reader-faults) reached the service database request after a reader version error that returned normally. With no peripheral completion it stayed in the stock wait before that request. None of the custom code runs on the stock startup path. The separate [mailbox test](SLRC610.md#bounded-mailbox) establishes a finite wait for our controller only. The start callback itself must be nonblocking. A functioning application can hand off an update after an ordinary reader fault. A stopped processor cannot execute that handoff. The existing reset instructions and the Android idle loader test do not establish entry into an independent loader.

## Clock and writer timer

The [CSR runtime](csr_runtime.c) calls [TimeGet48](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/time.h#L198-L216). The low 32 bits of the microsecond clock wrap after about 71.6 minutes. Dividing only that low word by 1,000 can create a false timeout during play. Each full low-word interval contributes 4,294,967 milliseconds plus 296 microseconds. The conversion keeps the remainder before reducing the result modulo 2³² milliseconds. All board timestamps, including `BoardIO.current`, `SlrcBus.ready` and scan start, must use `golden_csr_now()` on this target. The 48-bit counter itself wraps after about 8.9 years.

1. Preserve the application's one existing [TimerInit](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/timer.h#L47-L93). Include one additional timer slot in the native capacity and storage calculation. The reference [SIZEOF_APP_TIMER](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/timer.h#L19-L29) is six words. Check the actual SDK and link map. Never initialize the timer pool a second time.
2. Install the generated handles once with `golden_csr_install(last_native, inventory_value, writer_value, sample)`. The [Settings PR03 database](probe/PR03.md#settings-pr03-service-map) ends at handle 56. Use the actual last native handle, including any later native entries. The first new value must leave space for a service and declaration, the second for another declaration. Compare the full original table during integration. An ordering check alone cannot establish that every old entry is unchanged.
3. The sample callback always supplies the pressed level of the physical DropMix button, including during release and cleanup. Return true only for a current live owner and reliable input. The compiled sampler calls the stock button routine. The replay supplies the pin level and synthetic link events. The actual event order and button timing remain unverified. Keep the callback bounded. Pass native game button events through `golden_csr_consumes_button` so the game never acts on a held exit press.
4. Route link events through `golden_csr_handles_lm` with the trusted [owner generation and native fallback](WRITER.md#csr-application-integration). The adapter passes the two optional access indications to `golden_csr_dispatch`. After the access reply, the first accepted session schedules a [relative timer](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/timer.h#L97-L135) for 20 ms. Each expiry samples the button, runs one controller tick and rearms only while the writer owns input. No separate writer polling loop is needed. Each interval starts after the previous tick finishes. The delay is not a measured scan period or a hard deadline.
5. Deliver owner loss and updater readiness changes directly. They must not wait for another timer. Release the reader only after activity has unwound. On an actual update the runtime cancels any outstanding timer and releases the slot once. A failed timer allocation instead disables only the extension for this run. A partial write reports an unverified outcome internally. The phone may see a link error. Verify the sticker separately.

The event loop must serialize the controller, native scan and GATT callbacks. No operation here preempts a hung driver or restarts Bluetooth. The [reference OTA read function](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/otau/v6/csr_ota.h#L124-L144) can take over the I²C bus. The extension leaves it to the stock application and never polls the OTA service to infer readiness.

## Stack and static storage

In the reference SDK, [memory.h](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/memory.h#L42-L54) reserves 512 addressable words for the user stack. The [linker script](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/xap_ram_rom.ld#L156-L169) lays out the interrupt stack separately. Even [an unsigned character](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/types.h#L15-L33) takes a 16-bit word. A local 316-element tag image could therefore use 316 words before a nested radio call. The production link map and its limits remain unknown.

The controller now has one static 316-element original snapshot, a shared 316-element readback buffer and a 52-element target prefix. This adds 52 elements to the stored tag buffers. The raw SLIX2 writer generates zero blocks for the remainder and verifies all 316 elements. Mapped Type 5 protects data past the mapped area. Play and writing are mutually exclusive. Never re-enter a read or writer tick from a callback. Only revocation can interrupt the active operation.

The reference [memory settings](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/memory.cfg#L24-L68) list an application data start of 0x8C40 and end of 0x8F00. Subtracting those values does not tell us how much space an extension gets. The [linker](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/xap_ram_rom.ld#L44-L110) places constants at the code end plus the 0x2000 data offset, then lays out read-only data, zero-initialized storage and initialized variables. Its [final check](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/xap_ram_rom.ld#L192) requires the data end to be strictly below the configured bound.

The tag buffers alone use 684 words on a 16-bit character target. The 268-word packed C3410 catalog and an extra six-word timer bring that subtotal to 958 words before code, other globals, service data, native state and alignment. The [build rules](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules#L125-L146) allow a project-specific pair of memory.cfg and memory.mak files. Check the actual pair and compare the stock and extended link maps. The number of records in the PR03 download cannot establish free RAM.

| Individual function frame | Linux x64 before and after | AVR before and after |
| --- | ---: | ---: |
| Writer tick | 392 → 72 bytes | 346 → 30 bytes |
| Sticker lookup | 344 → 8 bytes | 322 → 2 bytes |
| CSR startup | 40 bytes | 8 bytes |
| Largest frame after the change | 136 bytes | 82 bytes |

These are Clang estimates for individual functions with Zig 0.13.0, size optimization and inlining disabled. Both surrogate targets have eight-bit characters. AVR exercises 16-bit integer arithmetic. The 160-byte regression limit in the script detects large local arrays on those builds. It says nothing about the remaining XAP stack. Measure the deepest call path including the native callbacks, interrupts and Bluetooth application with the exact build before a hardware trial.

### Observed XAP stack use

The [stack check](../tools/pr03_stack.py) records the simulated Y register before each executed instruction. Each measurement starts at the replay stack boundary and includes nested calls handled by the interpreter. It preserves the original instruction coverage set. The short cases include a native stack, single sticker, repeat scan, reader fault, timer write, overwrite, interruption and the update handoffs. The full catalog sweep runs separately.

| Entry path | Greatest displacement observed in words |
| --- | ---: |
| Startup and link events | 51 |
| Events and shutdown | 87 |
| Writer commands and direct play | 87 |
| Writer timer | 208 |
| Scan callback | 224 |

These are **lower bounds**. They exclude the caller outside the replay, real ROM services, unmodeled library frames, physical radio operations beyond the compiled register driver and interrupts. The A05 reference reserves 512 words for the user stack. Subtracting 224 from 512 does not establish a safe margin on the board. The application layout has a separate limit with 53 words left in the default test link.

Run the check from the repository root with a trusted compiler and matching references. The script creates the mapped-only test link in a temporary directory without exporting an object or application.

```text
python -B tools/pr03_stack.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <local-Golden.apk>
```

## Reproduce the checks

The [XAP2+ measurements](probe/XAP.md#measurements-on-2026-12-30) cover the controller modules. The [reference link](probe/XAP.md#reference-link-test) also retains the v6 application update library. The largest mapped-build frame operand observed in the controller modules was 65 words. Using the [Settings load ranges](probe/PR03.md#settings-pr03-load-ranges) with the reference limit gives a conditional budget of 7,981 words. The [combined link](probe/XAP.md#service-and-timer-placement) uses 7,910 of those words at the high end after moving the database and placing the catalog and board interface in the old range. A complete call chain, interrupt margin, board map and storage layout remain unverified.

Run `python -B tools/check_firmware.py --host` with uv available. It compiles ten modules with simulated service headers for both architectures and checks the frame sizes. These include the optional [CSR PIO transport](SLRC610.md#optional-csr-pio-transport). The controller tests in [the engineering log](ENGINEERING.md#reproduce-without-hardware) exercise startup with injected faults, timer exhaustion, service loss while holding the button, loss of the reader bus and an acknowledged but lost final raw block.

With a trusted, activated CSR µEnergy SDK, the separate compile-only command is `python -B tools/check_firmware.py --xap-tools <path-to-xIDE-tools>`. It expects the directory containing `bin`, `include` and `lib`. It checks the [A05 build label](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/id.h#L41-L56), XAP compiler identity and word widths. It uses the [reference compiler options](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules#L82-L96) and tries both storage defines in temporary folders. A matching label cannot establish the origin of a toolchain. The XAP mode has only been tested for refusal when its dependencies are absent. No SDK or compiler is bundled.

Compiling individual modules cannot establish the board's storage type, memory fit, 8051 timing, signal routing, service handles, native loader compatibility or recovery. See the [PR03 investigation](probe/PR03.md#what-can-be-restored) for the missing physical tests.
