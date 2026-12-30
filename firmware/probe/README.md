# DropMix Classic 1K read-only diagnostic

**Classic diagnostic only. Leave the board on PR03.** This directory also contains the separate [factory PR03 C project](stock_c/README.md). The diagnostic described here runs in host tests and provides no installer, tag writer or factory restore.

The [PR03 target review](PR03.md) identifies the CSR1011 controller, the build label and the limits of the factory update. This diagnostic classifies fresh Type A inventory data from the center slot after the game has started. The stock Bluetooth count messages cannot supply these observations. Current hardware status is **unavailable**.

## What the test can establish

The target is the owner's ISO 14443-3A sticker. Its phone report matches [NXP's Classic 1K tables 11 and 12](https://www.nxp.com/docs/en/data-sheet/MF1S50YYX_V1.pdf#page=15). A fresh, single Type A response with ATQA `0004`, final SAK `08` and a four-byte identifier matches that profile. Other products may share the profile. The detector receives the identifier length only. It never requires NDEF, tag memory access or formatting. A match does not establish game playback, write support or stacking.

[classic_probe.c](classic_probe.c) and [classic_probe.h](classic_probe.h) have no dependencies on the writer, BLE, firmware updater or Android app. They issue no radio commands. A live test would require a supported source of Type A observations. The [SLRC610 in the FCC sample](../TAGS.md) lacks this capability. Pass unavailable on that design.

A future supported target can call `classic_probe_begin` once after normal startup, only when the reader is idle and the user asks for the check. Use a monotonic millisecond clock. Pass `false` for availability unless fresh Type A inventory is proven. On the same event loop, call `classic_probe_tick` periodically with a completed inventory observation or a null pointer. Stop on link loss, cancellation or a return to play by setting `active` to false. No button, LED or other game event is consumed. Use the target's existing diagnostic output for the result.

| Result | Interpretation |
| --- | --- |
| `PROBE_CLASSIC_1K_PROFILE` | The reader supplied the expected profile. |
| `PROBE_OTHER_A` | The reader supplied another Type A profile. |
| `PROBE_UNAVAILABLE` | No confirmed source of Type A observations exists. |
| `PROBE_NO_SAMPLE` or `PROBE_EMPTY_OBSERVED` | The 10-second window ended with no fresh center-slot scan or only empty observations. Both are inconclusive. |
| `PROBE_STOPPED`, `PROBE_AMBIGUOUS` or `PROBE_READER_ERROR` | The session ended early, the scan was ambiguous or the reader reported an error. No identification is inferred. |

## Five-slot board report

The portable [controller](../board.c) accepts one completed native scan via `board_observe`. In play it classifies a single selected Type A tag in any slot using the same profile check as the center-slot diagnostic. `board_read_report` serves the latest accepted scan without issuing any RF commands. Expired samples become unobserved after three seconds. A report cannot start a scan, wake the reader, change native stack order or grant write access.

The development branch adds **Swaps → Board NFC → Check board · Read only**. Place tags before starting the check. The app queries one already connected DropMix board, confirms the normal game service and checks for a separate report service. Android's list of connected devices is system-wide. The check rejects multiple matching boards and does not claim the game owns a particular connection. Factory PR03 lacks this service. The app distinguishes a raw inventory from a count of recognized game cards. It rejects a switch between those two meanings during one check.

The packed [PR03 adapter](../STARTUP.md#shared-port-and-game-reports) supplies **version 3** from a normal game scan. It displays **Recognized game cards**. A zero is **No card recognized**. An unsupported, unresponsive or unreadable sticker can produce that result even when the slot is occupied. A single mapped sticker uses count 1 and mask 8. Native counts 1 through 35 use mask 64. Counts 254 and 255 mean reader error and no observation. These and zero have mask 0. Count 253 is invalid. The controller rejects inconsistent results, including a saturation error with 35 records. This report cannot identify the physical top card or authorize an overwrite.

[inventory.c](inventory.c) encodes a completed inventory from the board driver. [BoardCheck.java](../../launcher/BoardCheck.java) and [BoardReport.java](../../launcher/BoardReport.java) handle Bluetooth reads and decoding. The [Golden service](../WRITER.md#bluetooth-interface) exposes inventory as a read-only characteristic separate from the writer. The CSR event handler has passed host tests. Physical integration with the game and reader remains outstanding.

| Octets | Contents |
| --- | --- |
| 0–1 | Marker 0x47 and version 1 or 2 for inventory, 3 for recognized game cards |
| 2–3 | Big-endian 16-bit sequence, advanced by a completed scan only |
| 4–13 | Five count and technology byte pairs, left to right |

Each element maps to one Bluetooth octet, including on a word-addressed target. Publish a complete snapshot atomically. Discard stale observations on disconnect. For **inventory versions 1 and 2**, only a confirmed empty slot has count 0. Counts 253, 254 and 255 represent unresolved collisions, reader error and missing observation. These states use a zero mask. Counts 1 through 252 combine NFC-A, B, F, V and other technologies with mask values 1, 2, 4, 8 and 16. Add 32 only for a single NFC-A tag matching the Classic 1K profile from the same fresh scan. Version 2 adds 64 for ISO 18000-3 Mode 3 and 128 for legacy EPC/UID. Version 1 rejects both new bits. The SLRC610 configuration excludes A, B and F. Only actual driver observations may set a bit. Aggregate counts do not identify the top card. No identifier, card contents or write operation is part of the report.

The first read establishes a baseline. Golden accepts a newer snapshot within 10 seconds and releases its own Bluetooth client on success, dismissal or failure. A new check starts a new baseline. The [cross-language test](../../tools/TestBoardReport.java) reads the same bytes emitted by [the C test](test_inventory.c). From the project root, run `python tools/test_sticker.py -v` with a C compiler installed. This verifies the format using synthetic observations.

## Run on a computer

The two probe files use freestanding C90 and a 32-bit wrapping millisecond clock. The [CSR101x type definitions](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/types.h#L16-L35) describe 16-bit storage for a character on XAP. Pass numeric fields individually. The in-memory layout of `ProbeSample` is platform-specific. SAK values above 255 are rejected without truncation.

From this directory, use a C11 compiler. These commands build a host test only.

```sh
cc -std=c11 -Wall -Wextra -Werror classic_probe.c test_probe.c -o probe_test
./probe_test
```

On Windows with uv and PowerShell, the equivalent commands are

```powershell
uv run --with ziglang==0.13.0 python -m ziglang cc -std=c11 -Wall -Wextra -Werror classic_probe.c test_probe.c -o probe_test.exe
.\probe_test.exe
```

The host tests varied all 65,536 ATQA values and 256 SAK values independently, holding the other fields constant. Tests also covered unavailable input, a different slot, stale and duplicate events, missed samples, collision, errors, timeout, clock wrap and cancellation. Both unoptimized and size-optimized builds passed. These are synthetic observations. No physical tag response was obtained by this code.

## PR03 recovery status

[test_versions.py](test_versions.py) checks the saved Settings button, version decision, menu selection and firmware display listeners in the two known ARM64 APKs with a simulated Unity runtime. See [manual return to PR03](../ENGINEERING.md#manual-return-to-pr03) for results, dependencies and limitations. It captures cancel and begin requests without executing either state or opening a Bluetooth connection.

[test_preflight.py](test_preflight.py) follows the [Android checks after confirmation](PR03.md#android-checks-after-confirmation). Use `uv run --with unicorn==2.1.4 python -B firmware/probe/test_preflight.py <original.apk> <Golden.apk>`. The test supplies the observed application service version and current application locally and stops before a write can be constructed.

[test_update_close.py](test_update_close.py) checks the [disconnect after a simulated selection](PR03.md#expected-disconnect-during-an-update) on both service layouts. Use `uv run --with unicorn==2.1.4 python -B firmware/probe/test_update_close.py <original.apk> <Golden.apk>`. No selection write or Android platform call runs.

[test_update_reconnect.py](test_update_reconnect.py) checks [reconnection after Settings](PR03.md#loader-reconnect-after-settings) and the first transfer control read from idle. Run `uv run --with unicorn==2.1.4 python -B firmware/probe/test_update_reconnect.py <original.apk> <Golden.apk>`. Selection completion, clocks, Bluetooth events and loader replies are simulated. This cannot restore a board.

[test_update_image.py](test_update_image.py) checks [stock image preparation](PR03.md#preparing-the-stock-image) independently in both apps. Run `uv run --with unicorn==2.1.4 python -B firmware/probe/test_update_image.py <original.apk> <Golden.apk>`. The test compares every parsed address, data byte, offset and end marker in memory. No board or loader is involved.

[test_discovery.py](test_discovery.py) checks [loader discovery from idle](PR03.md#discovery-from-idle) using simulated Android events. It stops at the app's first request to leave idle. Physical entry and restoration remain unverified.

[check_pr03.py](check_pr03.py) compares the factory asset inside local APKs or the builder archive in memory. After verifying the full digest it checks the 19,088 word records and both embedded build labels. When a package includes Unity v24 metadata, it also checks for separate idle and requested bootloader discovery messages. The [engineering log](../ENGINEERING.md) explains the limits of that evidence. The script never extracts a flashable file. Run it with Python 3 and local paths.

```sh
python check_pr03.py DropMix_1.9.0_dbg-sig.apk DropMix-Golden.apk
```

The 305,427-byte `C3410_CSR_PR03_update.img` matches in the local original 1.9.0, Golden 1.2.7 and both builder archives. Its SHA-256 is `05e99d0952c2746ab6ee5a98972f66d8ed50bc680048dc4bee53d8893e936b78`. The active board reports `C3410_CSR_GTR_PR03`. Its model and hardware version fields returned zero. The installed firmware was never read back.

The original app includes a version check, update prompt, keep-open warning and error retry message. [Hasbro describes reset for reconnection](https://assets.ctfassets.net/n049lqx8trg9/2iEZOus3C7G1PZ7Z1VG1Bm/4365d6875faaa4b7e43529164b38addb/Dropmix.pdf#page=1). A matching update asset, a retry prompt and a reset button provide no demonstration of same-version reinstallation, automatic rollback or recovery if the application no longer boots.

**Installation is on hold.** To continue safely, establish a supported board build and original update path for the exact revision, plus verified PR03 recovery that survives a failed boot or interrupted update. No installation or recovery attempt was made on the owner's only board.
