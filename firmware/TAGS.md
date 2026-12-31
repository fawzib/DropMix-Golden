# DropMix C3410 tag compatibility

**For play on factory PR03, use original DropMix cards.** The [released app](https://github.com/fawzib/DropMix-Golden/wiki/NFC-and-RFID-compatibility) has no tag writer. No generic sticker has verified physical write, playback, stacking or collection results. [Compare chip specifications](#compare-the-chips) and [see what to search for](#what-to-search-for) before ordering test samples.

## DG01 NFC preview

- **New offline candidate.** The [dual reader](custom/README.md#dg01-dual-reader) adds experimental ISO 15693 reads and confirmed writes of four-byte block 1 on compatible tags, regardless of model. Extended Compatibility scans both families for gameplay. Maximum Performance stays Mode 3 only. [Replay results](ENGINEERING.md#clone-card-sanity-review) apply to the new source. The physical results below concern the earlier Mode 3 build.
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

For mixed stacks the candidate scans Mode 3 and NFC-V separately. Game history can distinguish successive placements. A simultaneous inventory cannot reveal physical order. A phone with [NFC-V support](https://developer.android.com/reference/android/nfc/tech/NfcV) can communicate with ISO 15693 tags. Rewriting the data leaves the tag’s radio protocol unchanged.

## What is known about the originals

The [PR03 startup replay](probe/PR03.md#reader-startup-and-peripheral-replay) selected preset `07` for both directions. [PR03’s detail request](stock_c/inventory.c#L60) reads 16 words from User bank 3. The [source analysis](ENGINEERING.md#native-tag-playback--2026-12-31-utc) leaves open whether that read matters for play or collection. The later [physical model read](ENGINEERING.md#dg01-confirmed-lock-reply) is stronger evidence for the sampled card than startup settings or the ICODE family name.

[RFID Journal’s DropMix report](https://www.rfidjournal.com/news/nfc-brings-music-mixing-to-dropmix-board-game/69098/) identifies NXP ICODE and describes a protocol outside both ISO 14443 and ISO 15693. It leaves the specific chip model open.

## Chip names and ISO codes

**SLIX and SLIX2 both use ISO/IEC 15693 at 13.56 MHz.** A listing that says only `ISO15693` could be either chip or another tag in the same family. [NXP also specifies ISO/IEC 18000-3 Mode 1](https://cache.nxp.com/docs/en/application-note/AN11809.pdf#page=2) for these chips. The original DropMix card we checked uses **Mode 3**.

- **NFC-V** is the radio technology. Android displays it as `NfcV`. Sellers use `ISO 15693`, `ISO15693` or *vicinity card*. [ISO/IEC 15693-3](https://www.iso.org/standard/90286.html) covers anti-collision and commands. The final 3 refers to a part of the standard. These tags still use Mode 1.
- **[NFC Forum Type 5 Tag](https://nfc-forum.org/build/specifications/type-5-tag-specification/)**, also called `T5T`, uses NFC-V and defines how a device accesses an NDEF message. A blank NFC-V tag may have no NDEF message at all.
- **EPC Class 1 HF** is the Mode 3 label to look for. Always check the frequency and mode when a page just says `EPC` or `ISO18000-3`.

### Look up an NXP part number

All chips in this table operate at **13.56 MHz**. Sellers write the brand as `ICODE`, `I CODE`, `I-CODE`, `I·CODE` or `I*CODE`. Search spellings vary. The linked NXP ordering tables identify the parts. **pF** measures the chip’s input capacitance, which affects antenna tuning. A different pF value does not change the radio frequency or ISO code.

| ICODE chip | Search variants | ISO/IEC | 18000-3 mode | 0 pF | 23.5 pF | 97 pF |
| --- | --- | --- | --- | --- | --- | --- |
| [SLIX](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=4) | `SLI-X`, `SLIX 1K` | 15693 | Mode 1 | — | `SL2S2002` | `SL2S2102` |
| [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=5) | `SLIX 2`, `SLIX-2`, `SLIX2 2.5K` | 15693 | Mode 1 | — | `SL2S2602` | — |
| [ILT-M](https://cache.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=4) | `ILT M`, `ILTM` | 18000-3 | Mode 3 | `SL2S1412` | `SL2S1512` | `SL2S1612` |
| [ILT](https://cache.nxp.com/docs/en/data-sheet/SL2S1402_SL2S1502_SL2S1602.pdf#page=4) | `ICODE ILT`, `EPC Class-1 HF` | 18000-3 | Mode 3 | `SL2S1402` | `SL2S1502` | `SL2S1602` |
| [SLIX-L](https://cache.nxp.com/docs/en/data-sheet/SL2S5002_SL2S5102.pdf#page=3) | `SLIX L`, `SLIX-L 512 bit` | 15693 | Mode 1 | — | `SL2S5002` | `SL2S5102` |
| [SLIX-S](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=3) | `SLIX S`, `SLIX-S 2K` | 15693 | Mode 1 | — | `SL2S5302` | `SL2S5402` |
| [DNA](https://cache.nxp.com/docs/en/data-sheet/SL2S6002_SDS.pdf#page=3) | `ICODE DNA` | 15693 | Mode 1 | — | `SL2S6002` | — |
| [ICODE 3](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=5) | `ICODE3`, [`ICODE 3 High-cap`](https://cache.nxp.com/docs/en/data-sheet/SL2S3103.pdf#page=5) | 15693 | Mode 1 | — | `SL2S3003` | `SL2S3103` |
| [ICODE 3 TagTamper](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=5) | `ICODE 3 TT`, `ICODE3TT` | 15693 | Mode 1 | — | `SL2S3003TT` | — |

Sellers use `3M1` and `3M3` to abbreviate ISO/IEC 18000-3 Mode 1 and Mode 3. A dash means the linked ordering table lists no such part. The 3 in **ICODE 3** is a product name. The 2 in **SLIX2** identifies a generation.

### How to tell SLIX from SLIX2

**Example from a 50 × 50 mm listing.** The selector says `50 50mm SLIX2`, but the description gives **1,024 bits in 32 blocks of four bytes** and mentions **2,048 bits for SLIX-S**. Those figures describe SLIX and SLIX-S. A single description can cover several sizes. Treat the 50 mm chip as unconfirmed until the seller verifies the exact variant.

| Chip | Listed bits | Listed bytes | Four-byte blocks | User blocks | User bytes | What accounts for the difference |
| --- | ---: | ---: | ---: | --- | ---: | --- |
| [SLIX](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=11) | 1,024 | 128 | 32 | 0–27 | **112** | Only 28 blocks hold user data. |
| [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=12) | 2,560 | 320 | 80 | 0–78 | **316** | Block 79 holds the 16-bit counter and its protection flag. |
| [SLIX-S](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=9) | 2,048 | 256 | 64 | 0–39 | 160 | 40 user blocks. This is a separate model. |
| [SLIX-L](https://cache.nxp.com/docs/en/data-sheet/SL2S5002_SL2S5102.pdf#page=10) | 512 | 64 | 16 | 0–7 | 32 | 8 user blocks. |
| [DNA](https://cache.nxp.com/docs/en/data-sheet/SL2S6002_SDS.pdf#page=5) | 2,048 | 256 | 64 | 0–62 | 252 | Block 63 is reserved for the counter. |
| [ICODE 3 and 3 TT](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=12) | 2,432 | 304 | 76 | 0–74 | 300 | Block 75 holds the 24-bit counter and its protection flag. |

A byte is eight bits. If a seller writes “2K”, confirm whether they mean 2,048 bits (256 bytes) or 2,048 bytes. A scanner may show only the accessible blocks. Formatting, passwords and locks can further reduce writable space.

| Claim in a listing | [SLIX](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=2) | [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=3) | What it tells you |
| --- | --- | --- | --- |
| Frequency and standard | 13.56 MHz, ISO 15693 | 13.56 MHz, ISO 15693 | Same family. Neither works in factory gameplay. |
| Read/write range | Up to 1.5 m | Up to 1.5 m | Antenna-dependent gate rating. Both list equal read and write distance. No DropMix distance guarantee. |
| Fast transfer | Up to 53 kbps | Up to 53 kbps | “Over 53 kbps” exceeds both published ratings. |
| Frame check and identification | 16-bit CRC, 64-bit UID | 16-bit CRC, 64-bit UID | Both check for transmission errors and have a factory-set unique identifier. |
| Anti-collision and fast inventory | Yes, up to 60 tags/s | Yes, up to 90 tags/s | [Extended Fast Inventory Read](https://cache.nxp.com/docs/en/application-note/AN11809.pdf#page=3) is required for 90 tags/s. Only SLIX2 has persistent quiet in this pair. |
| EAS, AFI and DSFID | All three | All three | Both support locking these fields and a 32-bit password for EAS and AFI. |
| User data protection | Per-block write locks | Per-block locks plus read/write passwords | An EAS password alone tells you nothing about write access to user data. |
| Retention and endurance | 50 years, 100,000 writes | 50 years, 100,000 writes | Manufacturer ratings shared by both chips. |

**Reading the abbreviations.** EAS means electronic article surveillance. AFI means application family identifier. “AFC” in this listing appears to be a typo for AFI. DSFID means data storage format identifier. CRC stands for cyclic redundancy check.

**Checking a sample without writing.** Ask for the chip model and memory map from a read-only scan. Among SLI, SLIX and SLIX2, the NXP tag type `01` alone is ambiguous. [NXP’s type table](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=12) gives UID bits 37 and 36, in that order, as `00` for SLI, `10` for SLIX and `01` for SLIX2. Use that test only within those three models. [ICODE 3](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=13) also uses type `01` and needs a wider model check. No need to share the full serial number.

## Compare the chips

**How to read the numbers.** Peak link speed and inventory speed are manufacturer ratings. They measure kilobits per second and tags identified per second, respectively. The C3410 row shows the factory startup speed for Mode 3 and the available reader presets for other protocols. We have no measurements of replacement card latency, reliability or maximum stack size.

| Feature | [ILT-M](https://cache.nxp.com/docs/en/data-sheet/SL2S1412_SL2S1512_SL2S1612.pdf#page=2) | [ILT](https://cache.nxp.com/docs/en/data-sheet/SL2S1402_SL2S1502_SL2S1602.pdf#page=2) | [SLIX](https://cache.nxp.com/docs/en/data-sheet/SL2S2002_SL2S2102.pdf#page=2) | [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=1) | [ICODE 3](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=3) | [UID-OTP](https://cache.nxp.com/docs/en/brochure/75015977.pdf) |
| --- | --- | --- | --- | --- | --- | --- |
| ISO/IEC | 18000-3 Mode 3 | 18000-3 Mode 3 | 15693 | 15693 | 15693 | — |
| Radio family | EPC Class 1 HF | EPC Class 1 HF | NFC-V | NFC-V | NFC-V | Legacy EPC |
| Carrier | 13.56 MHz | 13.56 MHz | 13.56 MHz | 13.56 MHz | 13.56 MHz | 13.56 MHz |
| Tag identifier | 96-bit TID | 96-bit TID | 64-bit UID | 64-bit UID | 64-bit UID | 40-bit UID |
| Peak link (kbps) | 848 | 848 | 53 | 53 | 212 | 53 |
| C3410 receive (kbps) | 212 at startup | 212 at startup | 26 or 53 | 26 or 53 | 26 or 53 | 26 |
| Max. inventory (tags/s) | 800 | 800 | 60 | 90¹ | 90¹ | 200 |
| User memory | 64 B | None | 112 B | 316 B | 300 B | 24 B total² |
| EPC identifier bank | Up to 30 B | Up to 30 B | None | None | None | — |
| Multi-tag feature | Mode 3 anti-collision | Mode 3 anti-collision | Fast anti-collision read | Persistent quiet | Persistent quiet | Legacy anti-collision |
| Physical write test | Locked on one original | Untested | Untested | Untested | Untested | Untested |
| Stacking on DropMix | Originals only³ | Unverified | Unverified | Unverified | Unverified | Unverified |
| [Part numbers](#look-up-an-nxp-part-number) | SL2S1412, SL2S1512, SL2S1612 | SL2S1402, SL2S1502, SL2S1602 | SL2S2002, SL2S2102 | SL2S2602 | SL2S3003, SL2S3103 | SL2 ICS12 |

1. [NXP’s comparison, table 1](https://cache.nxp.com/docs/en/application-note/AN11809.pdf#page=3) specifies extended Fast Inventory Read for 90 tags/s. User memory excludes reserved blocks and counters. Of the 1,024 bits advertised for SLIX, 896 bits (112 bytes) hold user data.
2. UID-OTP allows one-time programming. NXP lists 24 bytes in total and a 53 kbps interface. The board’s legacy preset receives at 26 kbps.
3. The center slot reported **0 → 1 → 2 → 1 → 0** as two originals were added and removed. This established detection only. The count cannot tell us either card’s chip model or which card was on top. We identified ILT-M in a separate single-card test. All replacement stacks remain unverified.

## What to search for

For play, search for `DropMix` plus the printed card number or pack name. For experiments, look for a finished **sticker, inlay or card with an antenna**. A chip number alone may bring up bare silicon.

**Check the frequency and the final digit.** Choose 13.56 MHz. `ISO18000-3M3` is the original card protocol. `ISO18000-3M1` is for NFC-V experiments. Confirm which memory blocks are writable before ordering.

| Chip | Search phrase | Frequency | Required protocol | What to confirm before ordering |
| --- | --- | --- | --- | --- |
| ILT-M | `NXP ICODE ILT-M ISO18000-3M3 wet inlay` | 13.56 MHz | 18000-3 Mode 3 | Closest match to the sample. Ask for **writable EPC words 1–6**, including the length field. Writable User memory alone is insufficient. |
| ILT | `NXP ICODE ILT ISO18000-3M3 tag` | 13.56 MHz | 18000-3 Mode 3 | Check the EPC bank. Plain ILT lacks the separate bank for the game’s 32-byte detail request. The effect on play and collection is unknown. |
| SLIX | `ICODE SLIX ISO15693 50x50mm sticker` | 13.56 MHz | 15693 / NFC-V | For experiments. Confirm 112 user bytes and unlocked four-byte blocks. |
| SLIX2 | `NXP SL2S2602 50x50mm ISO15693 sticker` | 13.56 MHz | 15693 / NFC-V | For experiments. Confirm 316 user bytes, counter block 79 and write access. At equal price and antenna design, prefer SLIX2 for overlap tests. |
| ICODE 3 | `ICODE 3 SL2S3003 23.5 pF inlay` | 13.56 MHz | 15693 / NFC-V | For experiments. Only the 23.5 pF version has SELFAdjust. [The 97 pF version](https://cache.nxp.com/docs/en/data-sheet/SL2S3103.pdf#page=3) lacks it. |
| UID-OTP | `ICODE UID-OTP SL2 ICS12` | 13.56 MHz | Legacy EPC | One-time programming. Skip for replacement cards. |

**Check the selected size.** `I45 coated paper` and `50 × 50 mm wet inlay` describe the label. `ICODE X` and `ICODE 2` are too ambiguous to confirm SLIX2. One product page can offer a different chip for each size, or mix HF and UHF options.

**Message for a seller offering SLIX2**

> Can you confirm that the 50 × 50 mm option uses NXP ICODE SLIX2 (SL2S2602), 13.56 MHz ISO 15693, with 80 four-byte blocks and 316 user bytes? Is user block 1 writable without a password? Could you send a photo of the chip model and memory size from a scan, with the serial number covered?

**What could help a stack.** Overlapping antennas can shift each other’s tuning. [SLIX2](https://cache.nxp.com/docs/en/data-sheet/SL2S2602.pdf#page=1) tolerates more detuning than SLIX. The 23.5 pF ICODE 3 can adjust its tuning. Both support persistent quiet mode so a reader can temporarily silence tags it has already counted. These features make them candidates for NFC-V experiments. Neither has demonstrated an advantage over ILT-M on DropMix.

**What would prove it.** Anti-collision helps separate replies. Their order alone cannot identify the top card. A replacement must play alone, take over when placed on an original and let the original resume when lifted. Repeat with the cards reversed and with two replacements.

### Other labels you may see

These are **untested on DropMix** for reading, writing and stacking. The search terms identify parts for research. Some speeds require vendor-specific commands. Memory is available user space unless marked as a total.

| Search term | Part number or variant | ISO/IEC | Radio family | Link (kbps) | Memory (bytes) | Inventory (tags/s) |
| --- | --- | --- | --- | ---: | ---: | ---: |
| [ICODE SLIX-L](https://cache.nxp.com/docs/en/data-sheet/SL2S5002_SL2S5102.pdf#page=10) | SL2S5002 / SL2S5102 | 15693 | NFC-V | 53 | 32 | — |
| [ICODE SLIX-S](https://cache.nxp.com/docs/en/data-sheet/SL2S5302_SL2S5402.pdf#page=9) | SL2S5302 / SL2S5402 | 15693 | NFC-V | 53 | 160 | — |
| [ICODE DNA](https://cache.nxp.com/docs/en/data-sheet/SL2S6002_SDS.pdf#page=2) | SL2S6002 | 15693 | NFC-V | 53 | 252 | 90¹ |
| [ICODE 3 TagTamper](https://cache.nxp.com/docs/en/data-sheet/SL2S3003_SL2S3003TT.pdf#page=3) | SL2S3003TT | 15693 | NFC-V | 212 | 300 | 90¹ |
| [NTAG 5 Switch](https://cache.nxp.com/docs/en/data-sheet/NTP5210.pdf#page=3) | NTP5210 | 15693 | NFC-V | 53 | 512 | — |
| [NTAG 5 Link](https://cache.nxp.com/docs/en/data-sheet/NTP53x2.pdf#page=3) | NTP5312 / NTP5332 | 15693 | NFC-V | 53 | 2,048 | — |
| [NTAG 5 Boost](https://cache.nxp.com/docs/en/data-sheet/NTA5332.pdf#page=3) | NTA5332 | 15693 | NFC-V | 53 | 2,048 | — |
| [ST25TV](https://www.st.com/resource/en/datasheet/st25tv02k.pdf) | ST25TV512 | 15693 | NFC-V | 53 | 64 | — |
| [ST25TV](https://www.st.com/resource/en/datasheet/st25tv02k.pdf) | ST25TV02K | 15693 | NFC-V | 53 | 256 | — |
| [ST25DV](https://www.st.com/resource/en/datasheet/st25dv04kc.pdf) | ST25DV04KC | 15693 | NFC-V | 53 | 512 | — |
| [ST25DV](https://www.st.com/resource/en/datasheet/st25dv04kc.pdf) | ST25DV16KC | 15693 | NFC-V | 53 | 2,048 | — |
| [ST25DV](https://www.st.com/resource/en/datasheet/st25dv04kc.pdf) | ST25DV64KC | 15693 | NFC-V | 53 | 8,192 | — |
| [ST LRI2K](https://www.st.com/resource/en/datasheet/lri2k.pdf) | LRI2K | 15693 | NFC-V | 53 | 256 | — |
| [TI Tag-it](https://www.ti.com/lit/ug/scbu004b/scbu004b.pdf#page=12) | HF-I Plus | 15693 | NFC-V | 26 | 256 | — |
| [ICODE EPC](https://media.digikey.com/pdf/data%20sheets/nxp%20pdfs/ht2%20moa3%20s20.pdf#page=3) | SL2 ICS10 | — | Legacy EPC | 53 | 17 total | — |
| [ICODE UID](https://media.digikey.com/pdf/data%20sheets/nxp%20pdfs/ht2%20moa3%20s20.pdf#page=3) | SL2 ICS11 | — | Legacy EPC | 53 | 24 total | — |

All rows use 13.56 MHz. A dash means the source gives no comparable rating or ISO code. The legacy tags use the reader’s separate EPC/UID mode.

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
