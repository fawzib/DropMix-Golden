# DropMix C3410 tag compatibility

**For play on factory PR03, use original DropMix cards.** No generic sticker has been verified for physical playback, stacking or collection.

## DG01 NFC preview

The private build supports **ISO/IEC 18000-3 Mode 3 only**. See the [DG01 board instructions](custom/README.md#dg01-board-nfc). The original observed with public model code `E2006883` and PC `2800` matches the ILT-M silicon version with subversion 1. The latest DG01 and Golden accept ILT and ILT-M subversions for review. This identifies the writer profile only. A scan cannot establish lock status. During a write the [new DG01 diagnostics](custom/README.md#board-and-app-contract) can distinguish a validated memory-locked reply from insufficient power or a timeout. The [tested original](ENGINEERING.md#dg01-confirmed-lock-reply) twice reported locked memory at EPC word 6 (code 4). This result cannot establish permanence or the state of other cards. Golden displays a known print separately from write eligibility. Only a recognized ICODE ILT or ILT-M can reach write review, including tags with existing non-game data. No replacement has verified physical write, playback or stacking results. The board alone scans. This build has no NFC-V fallback.

## Reader capabilities

The prototype profiles below describe earlier experiments. They do not extend the current DG01 writer.

[Hasbro's FCC internal photos](https://fccid.io/RS4-C3410/Internal-Photos/Internal-Photos-3517475) identify an NXP **SLRC610** on the submitted C3410. Look for the printed `SLRC610` labels in the lower photos on pages 5 and 9. The reader U11 near the antenna components on page 6 has a marking consistent with this family. The suffix and the owner's specific hardware revision remain unverified.

These are all three radio families in [NXP's SLRC610 data sheet, §1 and tables 40–41](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=48). Tag examples are representative. The radio's protocol list cannot establish which modes PR03 polls, which stickers can be written or which will play.

| Radio family | Examples | Golden development status |
| --- | --- | --- |
| ISO/IEC 15693, called NFC-V on Android | [ICODE SLIX, SLIX2, 3 and DNA](https://www.nxp.com/docs/en/application-note/AN11809.pdf), [SLIX-S and SLIX-L](https://www.nxp.com/products/rfid-nfc/nfc-hf/icode%3AMC_42024), [ICODE 3 TagTamper](https://www.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf) | Standard writable NDEF mapping with 45 usable bytes. Raw layouts limited to the profiles below. No tag-specific features for DNA or TagTamper. |
| Other ISO/IEC 15693 product lines | [NTAG 5 link, switch and boost](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/tech-days/20/1/EUF-SMH-T3865.pdf), [ST25TV](https://www.st.com/en/nfc/st25tv-series-nfc-tags.html), [ST25DV04KC, 16KC and 64KC](https://www.st.com/resource/en/datasheet/st25dv04kc.pdf), [LRI2K](https://www.st.com/en/nfc/lri2k.html), [TI Tag-it HF-I](https://www.ti.com/lit/ug/scbu004b/scbu004b.pdf) | Candidates for the mapped NDEF interface where available. A model name alone never selects a raw layout. No per-model tests. |
| ISO/IEC 18000-3 Mode 3, EPC Class-1 HF | [ICODE ILT](https://www.nxp.com/docs/en/data-sheet/SL2S1402_SL2S1502_SL2S1602.pdf#page=12) and [ICODE ILT-M](https://www.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=14) | Board-side ILT-M User-bank interface tested with synthetic words. Plain ILT lacks this separate area and is inventory only. No Android Mode 3 path. |
| Legacy ICODE EPC UID / EPC OTP | [NXP’s EPC/UID family](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=1) | Inventory category only. No Golden write path or individual model identification. |

## What is known about the originals

The [Settings PR03 startup replay](probe/PR03.md#reader-startup-and-peripheral-replay) shows an initial reader selection of 07 for both receive and transmit. For the documented SLRC610, this is **ISO/IEC 18000-3 Mode 3**. The [NXP protocol tables](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=48) distinguish that mode from ISO 15693. This supports investigating Mode 3 media for native discovery. It does not identify the exact chip in an original or demonstrate that a replacement will play or stack. A mapped Type 5 sticker needs a separate verified ISO 15693 window.

[Paragon ID](https://www.paragon-rfid.com/en/hasbro-chooses-paragon-id-to-supply-nfc-cards-for-new-music-mixing-game-dropmix/) identifies the NXP ICODE family. [RFID Journal’s DropMix report](https://www.rfidjournal.com/news/nfc-brings-music-mixing-to-dropmix-board-game/69098/) describes a protocol outside both ISO 14443 and ISO 15693. This is trade reporting, without a physical trace or an exact chip model. It neither identifies a specific ICODE variant nor rules out other polling modes in PR03.

The SLRC610's [radio modes](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=1) and [protocol selection](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=48) are separate from application support. An NFC-V replacement may need its own discovery pass, even if native originals work. An empty slot report for the owner's MIFARE Classic sticker cannot answer that question. No replacement tag has demonstrated physical stacking.

## Storage profiles in the prototype

The [portable controller](board.c) uses one [Golden card record](README.md#shared-sticker-format). The board currently has simulated drivers only. No row below represents a successful test with a physical sticker.

| Profile | What the writer can change | How the profile is selected |
| --- | --- | --- |
| Mapped NFC-V via board SDK | A single 45-byte NDEF message | Prefer an existing NDEF mapping. Require write access, sufficient usable space and a complete read. A rejected mapping cannot fall back to raw storage. An existing message over 314 bytes exceeds the inspection buffer. |
| Direct mapped NFC-V on the board | Same message, addressed blocks 1–12. Preserve the capability container and everything from byte 52 onward. | [Common four-byte Type 5 layout](#direct-type-5-access) with positive user-memory identification. The [ISO 15693 driver](SLRC610.md) was tested with a simulated bus. No NDEF library required. |
| Raw [SLIX2](https://www.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=12) | The full 316-byte image, blocks 0–78. Block 79 stays untouched. | Single supported layout, including supported empty containers. Check [page permissions](https://www.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=34) and individual block status first. Keep this profile fixed while creating a new container. |
| Compact [SLIX](https://www.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=12), [SLIX-S](https://www.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=9) or [SLIX-L](https://www.nxp.com/docs/en/data-sheet/SL2S5002_SL2S5102.pdf#page=10) | First 12 bytes of dedicated, unformatted user storage. SLIX-L has 32 user bytes. | Read three four-byte blocks with lock status. Also check [SLIX-S block protection](https://www.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=17). Reject Type 5 container markers E1 and E2. The board driver must identify and authorize the layout independently. |
| [ILT-M](https://www.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=14) | First six 16-bit words of the 64-byte User bank only | Board SDK callbacks require a confirmed model, selected serial and accessible User bank. Other banks are outside this interface. |

Compact writes clear the first unit, check that it cleared, write the rest and publish the first unit last. The raw SLIX2 writer uses a zero NDEF length during the same operation. Verify all intended data after writing. A lost connection can leave incomplete data or an unverified complete record. Always inspect again before reuse.

For an initial future hardware test, use an expendable SLIX2 or an already mapped NFC-V sticker with sufficient space. Establish single-tag discovery and readback first. Verify lower card, upper card and removal in both original and replacement order before treating stacking as supported.

## Direct Type 5 access

The board driver chooses `MAPPED_V4` only after identifying a single compatible target with four-byte user blocks and addressed single-block operations. Supply the physical user capacity including the capability container. [ST AN5091, sections 3.3–3.5](https://www.st.com/resource/en/application_note/dm00442444-ndef-management-with-st25tvxxx-products-stmicroelectronics.pdf#page=4) describes Type 5 area length and access flags. [NXP SLIX2, section 9.5.2](https://www.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=15) documents the block operations.

The implemented subset requires an E1 container, standard version 1.0, at least six eight-byte data units within the reported capacity, and feature byte 0 or 1. A successful complete read remains mandatory. The existing payload can contain unrelated bytes, a long message or an invalid length. Only the new message must fit in the 48-byte destination. Overwriting its beginning can invalidate a longer message without erasing the remainder. A native game record alone cannot prove or disprove the presence of this writable area.

The board may play a readable, write-locked record. Writing requires unrestricted access to all 12 destination blocks. Read the old message, clear and verify its length, update the body, verify it before publishing the length and then read back the finished record. Preserving block zero permits a locked container. No block beyond 12 is accessed. The [host test](../tools/test_type5.c) checks each addressed request with synthetic responses. The board's actual radio timing is still unknown.

On SLIX-S, a single [Get Multiple Block Protection Status request](https://www.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=17) checks blocks 1–12 for a mapped write or 0–2 for a compact write. The count in the request is one less than the number of blocks. A successful reply must contain one status octet per requested block after the flags. Any missing, extra or nonzero octet stops the write. Each data read still checks its individual lock indicator.

The controller reads the capability container separately. The [packed firmware](SLRC610.md#playback-timing) reads blocks 1–6 and 7–12. The portable comparison uses 1–8 and 9–12. Both use two addressed reads only when [MBREAD is set](https://www.st.com/resource/en/application_note/dm00442444-ndef-management-with-st25tvxxx-products-stmicroelectronics.pdf#page=5) and the physical layout matches [SLIX with 112 user bytes](https://www.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=13) or [SLIX2 with 316 ordinary user bytes](https://www.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=16). Both support the per-block status option on a multiple read. The [UID type bits](https://www.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=12) select this optimization together with the capacity and capability container. Eligibility for grouped reads grants no write permission. Other supported mapped layouts use individual reads. A failed grouped read ends the operation. There is no retry with fewer checks.

## Why NTAG213, NTAG215 and NTAG216 will not work

All three [NTAG21x chips](https://www.nxp.com/docs/en/data-sheet/NTAG213_215_216.pdf#page=1) and the owner's [MIFARE Classic 1K](https://www.nxp.com/docs/en/data-sheet/MF1S50YYX_V1.pdf#page=1) require ISO/IEC 14443 Type A. The SLRC610 has no supported Type A mode. NXP's [reader comparison](https://www.nxp.com/products/CLRC66303HN) and [earlier SLRC61002 product chart](https://community.nxp.com/pwmxy87654/attachments/pwmxy87654/nfc/2702/2/Reader%20ic%20portfoliyo.pdf#page=1) agree. [Section 18.2, page 115](https://www.nxp.com/docs/en/data-sheet/SLRC610.pdf#page=115) explains why shared EEPROM presets can include unsupported protocols.

A successful read on another reader does not establish board compatibility. Neither adding capacity nor formatting changes the radio protocol. NTAG 5 uses a different protocol from NTAG21x.

## Stacking and recovery

The physical board reported two original cards together. Multiple-tag detection cannot establish which tag is on top. No replacement has passed the required sequence of playing the lower card, adding a second on top, then removing it and resuming the lower one. The writer requires a single isolated sticker.

No change to PR03 is justified for Type A on this design. If a different production revision is identified, verify its reader before re-evaluating. See the [engineering log](ENGINEERING.md) for the separate Bluetooth recovery requirement.
