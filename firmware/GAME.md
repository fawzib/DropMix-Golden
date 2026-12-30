# Playing a replacement without the Golden writer

**Status, 2026-12-30.** The [controller](board.c) can resolve Golden stickers and produce ordinary game data without a writer session. Local ARM64 checks run the receiving code in original DropMix 1.9.0 and Golden 1.2.7, 1.2.8, 1.3.0 and 1.3.1. These checks cannot establish wireless compatibility or installation on a C3410. The board remains on PR03.

The [PR03 trace](probe/PR03.md#reader-to-game-handoff) locates the ten-word append in the accepted list. The [mapped Type 5 experiment](probe/XAP.md#mapped-type-5-build) can discover a sticker in a temporary [reader window](SLRC610.md#borrowing-the-reader) and withhold a record if the original settings cannot be restored. The original game supplies the current slot, order and scan lifetime. The model supplies the physical responses and time. A Type 5 inventory result does not establish where that tag belongs in a mixed stack.

The [compiled PR03 slot test](STARTUP.md#native-slot-and-reader-fault) now lets the original A1 or A3 scan choose the slot and run the new reader after a native zero result. The [callback](pr03_start.c) supplies its own two leading zeroes for a Golden record. This case handles **one sticker in an otherwise empty slot**. A pre-existing native list wins and is never extended by this callback. A real Golden sticker might generate a different native response. Classification, the wireless transfer and physical playback still require hardware evidence.

## Original cards with the sticker reader enabled

The earlier offline setup put a one in a spare word before starting a sticker read. A configured, paired game without that input reported an empty position for simulated print 22. The [slot callback](pr03_start.c) now uses the existing [game connection and reader checks](board.c) instead. The spare word and the former prefix word are both padding. The read-only test connection has no writer permission callback. The separate write path still requires permission and button confirmation.

**Original lists.** A comparison with [PR03](../tools/pr03_antenna.py) used all 31 nonempty position masks, list sizes one through three and two orders. Each of the 186 comparisons passed in the direct link and again in the [packed survey](probe/XAP.md#active-survey-link). Native slot data, summary bytes, antenna actions and transfer counts matched. No sticker frame was sent. These tests supply the original reader's accepted records. They do not measure physical card recognition or stack order.

**Mixed positions.** A separate test put two original entries at each location, lifted the entries at one location to expose a simulated SLIX2, then supplied the original entries in the opposite order and removed one. Each position was tested in turn. The sticker was read only during the second of those four scans. The other stacks kept their complete ordered records. No tag write was issued. This does not prove that physically overlapping tags can communicate.

**Added scan time.** The [radio timing model](../tools/pr03_survey.py) charged register calls at three hypothetical rates and used a minimum of 8 ms per responding exchange. The values below are milliseconds added by the NFC-V transactions alone in a five-position scan. The same 15 test cases checked the expected game summaries. A row with a sticker uses print 22 as the expected game record.

| Positions in a scan | 25 µs per register | 40 µs per register | 75 µs per register |
| --- | ---: | ---: | ---: |
| Five original stacks | 0 | 0 | 0 |
| Four original stacks and one empty | 15.5 | 19.6 | 31.6 |
| One original stack and four empty | 60.6 | 79.7 | 124.7 |
| Five empty | 75.5 | 99.6 | 155.6 |
| One sticker and four empty | 229.5 | 271.6 | 371.6 |

An empty native result costs time because the same antenna checks a second protocol. The 350 ms reader limit is per position. It does not cap a whole scan. These figures exclude native scanning time, CPU overhead and Bluetooth scheduling. A comparison with real PR03 scan latency and button response is still needed before judging playability.

## Leading bytes in a Golden report

A full A4 entry contains ten octets. For an independently recognized Golden sticker, the [slot callback](pr03_start.c) now fills the first two with zero. The next two carry the selected printed number and the last six come from the sticker itself. This choice applies to the game report only. The sticker's memory format stays the same.

The [ARM64 test](../tools/test_game_app.py) records each byte index requested through the managed list getter. In the original 1.9.0 and Golden 1.3.1 routines, each complete ten-byte entry used offsets 2 through 9. A single-entry trial with three different prefixes gave the same 24-byte in-memory card in each app. The automated test also checks both orders of two-card lists. A zero prefix is a Golden convention. The original fields may have uses outside these handlers.

The [slot replay](../tools/pr03_writer.py) sets both unused words to arbitrary nonzero values. The Golden record must still begin with two zeroes. The original stack keeps all ten bytes per record and its order. The portable adapter still preserves whatever prefix its caller provides.

## Post-write Android playback

The [timed writer test](WRITER.md#android-and-reader-on-one-clock) now connects the Java client, XAP survey and the receiving game routines in one offline run. The reader starts from a separate paired game connection with the writer permission callback absent. The test checks for read-only capability before every placement. There is no command or flag to turn on sticker playback. Only the simulated sticker contents cross from the completed write. The test recreates the same synthetic sticker model and UID. It supplies a blank original-card list and simulated RF responses. It never uses the writer session as a game lookup. The writer uses the center position. Each completed record is subsequently placed at each of the five positions in an independent game.

[The reader](../tools/pr03_survey.py) selects the five physical positions in the order supplied by PR03. Four antennas listen without a reply. Only the occupied antenna inventories a second time, just before its snapshot. The test requires five restored reader windows. It then passes the same native slot buffer to the PR03 detail and printed-number functions. It compares the emitted identity and printed number with the discovery result. The three report bodies retain their original lengths of 15, 10 and 2 bytes.

[The Android replay](../tools/test_game_app.py) feeds those bodies into ARM64 routines from local original 1.9.0 and Golden 1.3.1. It exercises the ordinary summary, printed detail, full-identity request, card lookup and selection of the corresponding game content and power. Golden also checks the printed collection in managed test memory. The cases are a blank SLIX2 written with 22, a change to 189, and a [confirmed retry](WRITER.md#waiting-after-a-copy-failure) that writes 210 after an initial refusal. The summary lists counts in reverse physical order. Android reverses that order once. The test checks the physical position against the game notification for each of the fifteen placements. A center-only check cannot detect a second reversal. No media is rendered. The managed objects, link, previous slot state and placement are supplied by the test. This does not demonstrate physical play, reboot persistence, stacking, or a Bluetooth session with an unmodified phone.

## What determines the top card

The application keeps each slot's previous list. In the tested mode, an ordinary update contains the number of cards and a single 16-bit value per slot. That value combines all printed card numbers with bitwise XOR. The order makes no difference to the result.

- With a single card, the value is its printed number.
- Adding one card lets the app recover its number from the previous list and the new combined value. Lifting that card can restore the card below it.
- Seeing two cards together for the first time causes a follow-up request in the offline check. A complete list conveys the order supplied by the reader.
- Reversing two cards without a visible count change leaves the summary unchanged. The tested ordinary app path requests nothing further. A stack of two different stickers for the same card has a combined value of zero and a count of two. A zero value alone cannot identify an empty slot.

No firmware rule guesses which tag is physically on top. The platform must reuse native discovery, order and removal behavior. A successful simulated add and lift cannot predict whether stacked antennas detune one another, whether the radio sees both or how it orders them. Only stock originals have been observed physically. See [hardware results](README.md#physical-results).

## PR03 game replay

The [Settings trace](probe/PR03.md#reader-to-game-handoff) shows where accepted entries reach the game reports. The [adapter](playback.c) fills only the last eight words of a separate entry when a compatible replacement and its complete message are available. Both native prefix words survive. Unsupported tags, originals and malformed inputs leave the destination unchanged. The adapter cannot determine slot order or access a tag.

The [offline replay](../tools/pr03_play.py) runs selected stock instructions in simulated RAM with synthetic ordered lists. It checks A3 first, A4 second and A5 last because A5 changes the list in place. Each of 440 choices in each slot is tested alone, after an original and before an original, followed by an original alone. The resulting 344,080 bytes, including the printed-number keys and fixture padding, matched the independent C encoder exactly. Extra cases cover duplicate prints with different serials, empty slots, lifting a card and multiple occupied slots. A separate counting pattern checks unpacking at the peripheral boundary. There is no simulated wireless link between the two tests.

With `GOLDEN_GAME_APK` set, the Android tests below consume the PR03 replay output. The [target test](probe/XAP.md#playback-only-comparison) can independently generate the entries with the linked XAP2+ code. This verifies reporting for an order supplied by the test. Finding real stickers in a mixed stack and obtaining that order remain hardware questions.

## Native game lookup

When the native game can provide an exclusive ISO 15693 window for a potential replacement, open a scan and call [`board_game_discover_v`](board.h) with a separate ten-word record. The caller supplies the two prefix words. The PR03 callback uses zeroes for its own Golden record. The [read-only discovery routine](SLRC610.md#read-only-type-5-discovery) gets the identity from the tag and validates a mapped Golden message before filling the remaining eight words. End the scan after use. The stock code must still own antenna selection and ordering. This path has only run against reader models.

Prefer this smaller integration if the original scanner can accept a replacement record at the point it normally accepts a card. Keep the original classification, ordering, slot counts, duplicate checks, transport and reporting. Call `board_begin_play` for a new owner with the updater ready. Open one `board_game_open` token before discovery. For a positively identified replacement only, call `board_game_resolve` with that token, the selected [Field](board.h) and a separate eight-element output array. Close the scan with `board_game_end`. Never feed a rejected original to the replacement lookup.

On success the first two octets carry the printed card number and the next six the replacement's own serial in display order. The output remains untouched on failure. The controlling scanner must reject incomplete, ambiguous, stale or duplicate identities and discard failed scans. All reads share a 350 ms budget starting before discovery. Keep the same field and antenna selected through each lookup. Never mix this interface and the complete report interface in a scan.

The [host check](../tools/test_game_report.c) compares all eight octets with the full report for every card and slot, alone and in both mixed orders. The two results agree in the model. No address or compatible native interface has been established on a real C3410.

## Controller interface

Use [board.h](board.h) from the serialized game loop. Start the normal game and updater before enabling any optional reads. Leave original-only traffic on its existing path. Never classify a rejected original as a Golden sticker.

1. Call `board_begin_play` on the game owner's explicit start event. Call `board_game_open` before sampling the antennas. A nonzero scan token reserves one snapshot. A later scan replaces it.
2. After a complete native inventory, supply all five expected card counts from left to right to `board_game_expect`. Use the count of validated originals plus positively identified replacement candidates. Do not submit unknown counts, collisions or incomplete inventory as zeros. Provide room for every entry and keep that storage live and immutable until `board_game_end`.
3. Call `board_game_add` once per card in the native order with the correct antenna active. Pass the validated printed number for an original. Pass zero for a separately classified replacement. The controller reads Golden's own record and checks the on-board catalog. A repeated physical identity, late response, missing card or invalid record invalidates the optional report. Never send a partial list.
4. Supply a separate output buffer. Use `board_game_summary` for the ordinary five-slot body. Use `board_game_stack` for a printed-number list and `board_game_details` for a list with individual identities. Match the mode the native transport actually requested. Keep the existing envelope, two per-card prefix bytes, request handling, fragmentation, connection state and update path with the native application.
5. Call `board_game_end` before releasing the array. A new scan, writer entry, disconnection or update also invalidates it. The current 350 ms budget includes discovery, antenna switching and all reads. Expired reports require fresh sampling. This is a development budget pending C3410 timing measurements.

The controller retains the separately measured UID in memory. It never changes an identifier or any part of a tag during play. Keep physical identifiers out of logs. The ordinary app can see an individual identifier when it asks for one.

| Data consumed by the app | Controller output |
| --- | --- |
| A3 body, 15 octets | Five one-octet counts in right-to-left order, then five big-endian 16-bit combined values in that order. Native count errors stay outside this encoder. |
| Printed number list | One big-endian 16-bit number per entry in native order. |
| Individual game IDs | Ten octets per entry. Two leading bytes, then an eight-byte game ID. The PR03 callback uses zeroes for a new Golden record. The parser reads the printed number from the first two bytes of that ID. |

The [physical card identity](board.h) and the printed number serve different purposes. The platform must supply the already accepted game ID for each original in a mixed stack. The controller checks that its printed number matches, then preserves the ID. For Golden stickers the last six bytes of the game ID come from the sticker's own serial in display order. This is a design choice for the custom format. A 48-bit serial is not globally unique across tag families. A collision in a slot stops the identity response. The two leading native bytes are opaque to the adapter and simulated in the test. This format does not provide manufacturer credentials or change any original-card validation.

## Offline reproduction

The December 29 run passed all 440 printed numbers across all five report slots on both APKs. Each ordered list was decoded in both the card-number and individual-identity formats. Golden's in-memory collection also recorded both entries of a mixed pair. All test serials were synthetic.

The [C test](../tools/test_game_report.c) uses Java-generated sticker images, a simulated SLRC610 SPI bus and synthetic physical identities. It generates single-card, mixed-stack, reversed-stack and original-only cases for every printed ID in every slot. It also tests missing reads, swapped buffers, duplicate IDs, a collision across tag manufacturers, delayed discovery, clock wrap, disconnect, writer entry and update handoff.

The [app test](../tools/test_game_app.py) uses the [existing ARM64 runtime fixture](../tools/test_cards.py) with real code and separate catalog tables from each local package. The summary decoder runs from the response header through dispatch. For a requested list the fixture supplies the assembled bytes to the relevant decoder. It intercepts the request separately. It provides managed collections, the previous slot state, a menu state and callbacks in memory. A decoded list is passed to the existing slot-zero game fixture to check the top card, audio key and power. All five Bluetooth slot indices are checked before that common gameplay test. No sound is rendered.

The tests exercise the Collection screen's identity-read setting, plus ordinary play. The Golden test runs the collection call on a decoded list and checks the in-memory collection and dirty flag on first and repeated visits. It supplies a swap in memory to verify that collection follows the printed card while the playback lookup uses the swap. This does not test the Android file save, the entire Collection screen, an online service or Bluetooth transport.

From the full NFC worktree, using the two local APKs already in this workspace, run the following in PowerShell.

```powershell
$env:GOLDEN_TEST_ZIG = '1'
$env:GOLDEN_GAME_APK = '../DropMix-Golden/output/1.2.8/DropMix-Golden.apk'
uv run --with UnityPy --with unicorn==2.1.4 python -B tools/test_sticker.py -v
```

The optional check requires the original APK under `input`, the release in the selected location, the project JDK and a host compiler. No firmware transfer, signing, application installation or device access takes place. See [the engineering log](ENGINEERING.md) for the unresolved target and recovery requirements.
