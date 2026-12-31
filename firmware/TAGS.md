# DropMix C3410 tag compatibility

**For play on factory PR03, use original DropMix cards.** The [released app](https://github.com/fawzib/DropMix-Golden/wiki/NFC-and-RFID-compatibility) has no tag writer. No generic sticker has verified physical write, playback, stacking or collection results. [Compare chip specifications](#compare-the-chips) and [see what to search for](#what-to-search-for) before ordering test samples.

## DG01 NFC preview

- **Physical board.** The [diagnostic test](ENGINEERING.md#dg01-confirmed-lock-reply) read public model `E2006883` and PC `2800` on one original. The model matches ILT-M silicon with subversion 1. Two attempts stopped on the first word tried, EPC word 6, with tag code 4 (memory locked). The print was still readable. We cannot infer permanence or the state of other words or cards. A scan carries no lock flag.
- **Implemented in the tested build.** [DG01 Board NFC](custom/README.md#dg01-board-nfc) uses the board alone in Mode 3. It recognizes ILT and ILT-M across subversions. It can identify the print separately from the chip model, but only these models reach write review. It checks the full tag identifier (TID) and previous contents before writing EPC words 6 down to 1 (10 identifier bytes and a two-byte control word). It leaves the User bank intact. [Diagnostics](custom/README.md#board-and-app-contract) distinguish a lock reply from low power or timeout.
- **Simulation.** [Writer and stack replays](ENGINEERING.md#dg01-blockwrite-replies) used synthetic tag replies. The separate [NFC-V prototype](#storage-profiles-in-the-prototype) used a simulated bus. Neither demonstrates RF timing, stacking or physical write success. The tested DG01 build has no NFC-V fallback.

## Reader capabilities

[Hasbro’s C3410 filing](https://fccid.io/RS4-C3410) includes [internal photos](https://fccid.io/RS4-C3410/Internal-Photos/Internal-Photos-3517475). Pages 5 and 9 label the SLRC610. U11 near the antenna on page 6 is consistent with that family. The reader suffix on the tested board remains unverified.

The [SLRC610 reader](https://cache.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=1) supports three read/write protocols. Its [receive presets](https://cache.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=48) show the speeds available **from tag to reader**. Firmware determines which protocols and commands the board actually uses. Polling and software also affect how quickly a card plays.

| 13.56 MHz protocol | Reader presets (kbps) | What the board can use |
| --- | --- | --- |
| ISO/IEC 18000-3 Mode 3 (EPC Class 1 HF) | 106, 212, 424 | A [replay of factory startup](probe/PR03.md#reader-startup-and-peripheral-replay) selected **212 kbps**. Both ILT chips can reply faster than these presets allow. |
| ISO/IEC 15693 (NFC-V, Mode 1) | About 26 or 53 | [NXP specifies 53 kbps](https://cache.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=13) only for its Fast Inventory (Page) Read command. The reader has no NFC-V preset for ICODE 3’s 212 kbps mode. |
| Legacy ICODE EPC UID / OTP | About 26 | The 53 kbps preset is for transmission **to** the tag. Golden has no card format for this family. |

To play a mixed stack, custom firmware would have to scan Mode 3 and NFC-V separately and track which card was placed last. A phone with [NFC-V support](https://developer.android.com/reference/android/nfc/tech/NfcV) can communicate with ISO 15693 tags. Rewriting the data leaves the tag’s radio protocol unchanged.

## What is known about the originals

The [PR03 startup replay](probe/PR03.md#reader-startup-and-peripheral-replay) selected preset `07` for both directions. [PR03’s detail request](stock_c/inventory.c#L60) reads 16 words from User bank 3. The [source analysis](ENGINEERING.md#native-tag-playback--2026-12-31-utc) leaves open whether that read matters for play or collection. The later [physical model read](ENGINEERING.md#dg01-confirmed-lock-reply) is stronger evidence for the sampled card than startup settings or the ICODE family name.

[RFID Journal’s DropMix report](https://www.rfidjournal.com/news/nfc-brings-music-mixing-to-dropmix-board-game/69098/) identifies NXP ICODE and describes a protocol outside both ISO 14443 and ISO 15693. It leaves the specific chip model open.

## Compare the chips

**How to read the numbers.** Peak link speed and inventory speed are manufacturer ratings. They measure kilobits per second and tags identified per second, respectively. The C3410 row shows the factory startup speed for Mode 3 and the available reader presets for other protocols. We have no measurements of replacement card latency, reliability or maximum stack size.

| Feature | [ILT-M](https://cache.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=2) | [ILT](https://cache.nxp.com/docs/en/data-sheet/SL2S1402_SL2S1502_SL2S1602.pdf#page=2) | [SLIX](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=2) | [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=1) | [ICODE 3](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=3) | [UID-OTP](https://cache.nxp.com/docs/en/brochure/75015977.pdf) |
| --- | --- | --- | --- | --- | --- | --- |
| Protocol | Mode 3 | Mode 3 | NFC-V | NFC-V | NFC-V | Legacy EPC |
| Peak link (kbps) | 848 | 848 | 53 | 53 | 212 | 53 |
| C3410 receive (kbps) | 212 at startup | 212 at startup | 26 or 53 | 26 or 53 | 26 or 53 | 26 |
| Max. inventory (tags/s) | 800 | 800 | 60 | 90¹ | 90¹ | 200 |
| User memory | 64 B | None | 112 B | 316 B | 300 B | 24 B total² |
| EPC identifier bank | Up to 30 B | Up to 30 B | None | None | None | — |
| Multi-tag feature | Mode 3 anti-collision | Mode 3 anti-collision | Fast anti-collision read | Persistent quiet | Persistent quiet | Legacy anti-collision |
| Physical write test | Locked on one original | Untested | Untested | Untested | Untested | Untested |
| Stacking on DropMix | Originals only³ | Unverified | Unverified | Unverified | Unverified | Unverified |
| Search by chip | `SL2S1412` | `SL2S1402` | `SL2S2002` | `SL2S2602` | `SL2S3003` | `SL2 ICS12` |

1. [NXP’s comparison, table 1](https://cache.nxp.com/docs/en/application-note/AN11809.pdf#page=3) specifies extended Fast Inventory Read for 90 tags/s. User memory excludes reserved blocks and counters. Of the 1,024 bits advertised for SLIX, 896 bits (112 bytes) hold user data.
2. UID-OTP allows one-time programming. NXP lists 24 bytes in total and a 53 kbps interface. The board’s legacy preset receives at 26 kbps.
3. The center slot reported **0 → 1 → 2 → 1 → 0** as two originals were added and removed. This established detection only. The count cannot tell us either card’s chip model or which card was on top. We identified ILT-M in a separate single-card test. All replacement stacks remain unverified.

## What to search for

For play, search for `DropMix` plus the printed card number or pack name. For experiments, look for a finished **sticker, inlay or card with an antenna**. A chip number alone may bring up bare silicon.

**Check the final digit.** `ISO18000-3M3` means Mode 3. `ISO18000-3M1` means Mode 1 (NFC-V). If a listing only says `ISO18000-3`, ask the seller for the exact chip and mode. Confirm which memory blocks are writable before ordering.

| Goal | Search phrase | What to check |
| --- | --- | --- |
| Closest match to the tested original | `NXP ICODE ILT-M ISO18000-3M3 wet inlay` | Confirm **writable EPC words 1–6**, including the length field. Writable User memory alone is insufficient. |
| Same radio protocol | `NXP ICODE ILT ISO18000-3M3 tag` | Plain ILT lacks the separate bank for the game’s 32-byte detail request. The effect on play and collection is unknown. |
| Basic NFC-V test | `ICODE SLIX ISO15693 sticker` | Sellers also use `SLI-X`. Check that the four-byte blocks are writable. |
| NFC-V test with overlapping cards | `ICODE SLIX2 SL2S2602 sticker` | At equal price and antenna design, prefer SLIX2 over SLIX for testing. Neither works in factory gameplay. |
| Automatic antenna tuning | `ICODE 3 SL2S3003 23.5 pF inlay` | Only the 23.5 pF version has SELFAdjust. [The 97 pF version](https://cache.nxp.com/docs/en/data-sheet/SL2S3103.pdf#page=3) lacks it. **ICODE 3 uses NFC-V**, despite the 3 in its name. |
| Identify older stock | `ICODE UID-OTP SL2 ICS12` | Skip one-time tags for repeated writing. UHF EPC Gen2 and `18000-6C` use a different frequency. |

**What could help a stack.** Overlapping antennas can shift each other’s tuning. [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=1) tolerates more detuning than SLIX. The 23.5 pF ICODE 3 can adjust its tuning. Both support persistent quiet mode so a reader can temporarily silence tags it has already counted. These features make them candidates for NFC-V experiments. Neither has demonstrated an advantage over ILT-M on DropMix.

**What would prove it.** Anti-collision helps separate replies. Their order alone cannot identify the top card. A replacement must play alone, take over when placed on an original and let the original resume when lifted. Repeat with the cards reversed and with two replacements.

### Other labels you may see

These are **untested on DropMix** for reading, writing and stacking. The search terms identify parts for research. Memory is in bytes. Some speeds require vendor-specific commands.

| Search term | Protocol | Link (kbps) | Memory | Inventory (tags/s) |
| --- | --- | ---: | ---: | ---: |
| [`ICODE SLIX-L`](https://cache.nxp.com/docs/en/data-sheet/SL2S5002_SL2S5102.pdf#page=10) / [`ICODE SLIX-S`](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=9) | NFC-V | 53 | 32 / 160 | — |
| [`ICODE DNA SL2S6002`](https://cache.nxp.com/docs/en/data-sheet/SL2S6002_SDS.pdf#page=2) | NFC-V | 53 | 252 | 90¹ |
| [`ICODE 3 TagTamper SL2S3003TT`](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=3) | NFC-V | 212 | 300 | 90¹ |
| [`NTAG 5 Switch`](https://cache.nxp.com/docs/en/data-sheet/NTP5210.pdf#page=3) / [`NTAG 5 Link`](https://cache.nxp.com/docs/en/data-sheet/NTP53x2.pdf#page=3) / [`NTAG 5 Boost`](https://cache.nxp.com/docs/en/data-sheet/NTA5332.pdf#page=3) | NFC-V | 53 | 512 / 2,048 / 2,048 | — |
| [`ST25TV512` / `ST25TV02K`](https://www.st.com/resource/en/datasheet/st25tv02k.pdf) | NFC-V | 53 | 64 / 256 | — |
| [`ST25DV04KC` / `ST25DV16KC` / `ST25DV64KC`](https://www.st.com/resource/en/datasheet/st25dv04kc.pdf) | NFC-V | 53 | 512 / 2,048 / 8,192 | — |
| [`ST LRI2K`](https://www.st.com/resource/en/datasheet/lri2k.pdf) | NFC-V | 53 | 256 | — |
| [`TI Tag-it HF-I Plus`](https://www.ti.com/lit/ug/scbu004b/scbu004b.pdf#page=12) | NFC-V | 26 | 256 | — |
| [`ICODE EPC SL2 ICS10` / `ICODE UID SL2 ICS11`](https://media.digikey.com/pdf/data%20sheets/nxp%20pdfs/ht2%20moa3%20s20.pdf#page=3) | Legacy EPC | 53 | 17 / 24 total | — |

A dash means we lack a comparable inventory rating. Grouped memory sizes follow the model order.

## Storage profiles in the prototype

The [portable controller](board.c) uses one [Golden card record](README.md#shared-sticker-format). This older simulation requires 45 usable bytes for mapped NFC-V. It has no DNA or TagTamper features. This prototype only inventories plain ILT. It writes the ILT-M User bank, whereas DG01 targets the EPC bank.

| Profile | What the writer can change | How the profile is selected |
| --- | --- | --- |
| Mapped NFC-V via board SDK | A single 45-byte NDEF message | Prefer an existing NDEF mapping. Require write access, sufficient usable space and a complete read. A rejected mapping cannot fall back to raw storage. An existing message over 314 bytes exceeds the inspection buffer. |
| Direct mapped NFC-V on the board | Same message, addressed blocks 1–12. Preserve the capability container and everything from byte 52 onward. | [Common four-byte Type 5 layout](#direct-type-5-access) with positive user-memory identification. The [ISO 15693 driver](SLRC610.md) was tested with a simulated bus. No NDEF library required. |
| Raw [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=12) | The full 316-byte image, blocks 0–78. Block 79 stays untouched. | Single supported layout, including supported empty containers. Check [page permissions](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=34) and individual block status first. Keep this profile fixed while creating a new container. |
| Compact [SLIX](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=12), [SLIX-S](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=9) or [SLIX-L](https://cache.nxp.com/docs/en/data-sheet/SL2S5002_SL2S5102.pdf#page=10) | First 12 bytes of dedicated, unformatted user storage. SLIX-L has 32 user bytes. | Read three four-byte blocks with lock status. Also check [SLIX-S block protection](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=17). Reject Type 5 container markers E1 and E2. The board driver must identify and authorize the layout independently. |
| [ILT-M](https://cache.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=14) | First six 16-bit words of the 64-byte User bank only | Board SDK callbacks require a confirmed model, selected serial and accessible User bank. Other banks are outside this interface. |

Compact writes clear the first unit, check that it cleared, write the rest and publish the first unit last. The raw SLIX2 writer uses a zero NDEF length during the same operation. Verify all intended data after writing. A lost connection can leave incomplete data or an unverified complete record. Always inspect again before reuse.

For an NFC-V prototype test, start with one expendable SLIX2 or a mapped sticker with sufficient space. Establish single-tag discovery and readback before testing stacks.

## Direct Type 5 access

The board driver chooses `MAPPED_V4` only after identifying a single compatible target with four-byte user blocks and addressed single-block operations. Supply the physical user capacity including the capability container. [ST AN5091, sections 3.3–3.5](https://www.st.com/resource/en/application_note/dm00442444-ndef-management-with-st25tvxxx-products-stmicroelectronics.pdf#page=4) describes Type 5 area length and access flags. [NXP SLIX2, section 9.5.2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=15) documents the block operations.

The implemented subset requires an E1 container, standard version 1.0, at least six eight-byte data units within the reported capacity, and feature byte 0 or 1. A successful complete read remains mandatory. The existing payload can contain unrelated bytes, a long message or an invalid length. Only the new message must fit in the 48-byte destination. Overwriting its beginning can invalidate a longer message without erasing the remainder. A native game record alone cannot prove or disprove the presence of this writable area.

The board may play a readable, write-locked record. Writing requires unrestricted access to all 12 destination blocks. Read the old message, clear and verify its length, update the body, verify it before publishing the length and then read back the finished record. Preserving block zero permits a locked container. No block beyond 12 is accessed. The [host test](../tools/test_type5.c) checks each addressed request with synthetic responses. The board's actual radio timing is still unknown.

On SLIX-S, a single [Get Multiple Block Protection Status request](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=17) checks blocks 1–12 for a mapped write or 0–2 for a compact write. The count in the request is one less than the number of blocks. A successful reply must contain one status octet per requested block after the flags. Any missing, extra or nonzero octet stops the write. Each data read still checks its individual lock indicator.

The controller reads the capability container separately. The [packed firmware](SLRC610.md#playback-timing) reads blocks 1–6 and 7–12. The portable comparison uses 1–8 and 9–12. Both use two addressed reads only when [MBREAD is set](https://www.st.com/resource/en/application_note/dm00442444-ndef-management-with-st25tvxxx-products-stmicroelectronics.pdf#page=5) and the physical layout matches [SLIX with 112 user bytes](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=13) or [SLIX2 with 316 ordinary user bytes](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=16). Both support the per-block status option on a multiple read. The [UID type bits](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=12) select this optimization together with the capacity and capability container. Eligibility for grouped reads grants no write permission. Other supported mapped layouts use individual reads. A failed grouped read ends the operation. There is no retry with fewer checks.

## Why NTAG213, NTAG215 and NTAG216 will not work

All three [NTAG21x chips](https://cache.nxp.com/docs/en/data-sheet/NTAG213_215_216.pdf#page=1) and the owner's [MIFARE Classic 1K](https://cache.nxp.com/docs/en/data-sheet/MF1S50YYX_V1.pdf#page=1) require ISO/IEC 14443 Type A. The SLRC610 has no supported Type A mode. See [NXP’s supported reader modes](https://cache.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=1). [Section 18.2, page 115](https://cache.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=115) explains why shared EEPROM presets can include unsupported protocols.

In a [physical recognition test](ENGINEERING.md#hardware-and-software-evidence), PR03 reported a card on 8/8 polls with an original, 0/20 with Classic alone and 9/9 with the original back in place. This measured game recognition. The reader specifications explain the protocol mismatch. NTAG 5 uses a different protocol from NTAG21x.

## Stacking and recovery

The [physical center slot](ENGINEERING.md#hardware-and-software-evidence) reported 0 → 1 → 2 → 1 → 0 with originals. [Mixed stacks](GAME.md#what-determines-the-top-card) require a separate NFC-V scan and a way to determine order across protocols. The writer requires a single isolated tag.

No change to PR03 is justified for Type A on this design. If a different production revision is identified, verify its reader before re-evaluating. See the [engineering log](ENGINEERING.md) for the separate Bluetooth recovery requirement.
