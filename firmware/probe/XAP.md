# Building the XAP compiler for offline measurements

For the current factory build, start with [Rebuilding the stock application](#rebuilding-the-stock-application). The [reference link test](#reference-link-test) and the GD01 measurements later on this page are separate experiments.

The Settings PR03 asset identifies the SDK family. Its Bluetooth declarations supply an application interface to preserve. It contains no compiler project. The [SDK make rules](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules#L81-L96) informed the C options in [check_firmware.py](../../tools/check_firmware.py). Both the standalone object check and [reference link test](#reference-link-test) use the source-built compiler. Neither requires a connection or tag.

## Before changing firmware

Use the [locked C build and comparison workflow](../baselines/PR03/README.md). It verifies the stored PR03 image, the pinned source and toolchain, and the exact functions changed by a variant. The standalone commands below reproduce the earlier stock build.

## Rebuilding the stock application

The [PR03 C project](../stock_c/README.md) reproduces the full C3410 update. Use PowerShell in the NFC worktree. The [build script](../../tools/build_pr03_c.ps1) reads the local XAP toolchain settings and the protected factory profile for this Windows account. No board, APK, original firmware image or recovered assembly listing is needed for the default build.

```powershell
# Verify in memory.
uv run --offline firmware/build.py Standalone -CheckOnly

# Save a new verified stock image in a dated folder.
uv run --offline firmware/build.py Standalone
```

The default build checks [371 reference digests](../../tools/pr03_functions.sha256), 12 switch tables, six XUV regions, the transfer hash and the full file hash. For a direct comparison after **each** function, pass the independent frozen image. The audit also verifies the final image built from the protected profile.

```powershell
$root = Join-Path $env:LOCALAPPDATA 'DropMix-Golden\stock-rebuild'
$image = Join-Path $root 'PR03\C3410_CSR_PR03_update.img'
uv run --offline firmware/build.py Standalone -CheckOnly -ReferenceImage $image
```

| Contents of the current build | Size | Source |
| --- | ---: | --- |
| XAP application and SDK callbacks | 16,856 words | 355 C functions including the 19 in [pr03_control.c](../stock_c/pr03_control.c) |
| Auxiliary and I/O processors | 725 words | [Two C programs](../stock_c/8051.md) of 912 and 534 bytes plus two length words |
| Program header | 8 words | Two relocated A05 pointers and six bitmap words |
| Reconstructed data | 1,445 words | [Data definitions](../../tools/pr03_data_control.py) including 48 configuration words |
| Private factory settings | 27 words | [Protected profile](../../tools/pr03_profile.py) for the other four configuration fields |
| Control header and descriptors | 27 words | Layout, lengths and fixed stock control tags checked against the SDK converter |
| **Total** | **19,088 words** | **38,176 binary transfer bytes or 305,427 bytes in the formatted file** |

The 27 configuration words and 27 packaging words serve different purposes. The [current build record](../ENGINEERING.md#pr03-build-without-an-image-input--2026-12-30) gives the image digest and the scope of the tests. The program digest below covers only the 17,589 program words.

### Historical assembly comparison

The [earlier reconstruction](../../tools/pr03_rebuild.py) compiled 19 functions from C and assembled the remaining XAP and 8051 code. Use this procedure only to reproduce the [frozen baseline](../ENGINEERING.md#stock-reconstruction-before-changes--2026-12-30). Its first step needs the verified local APKs. The private engineering notes define the paths.

```powershell
$common = @("--compiler", $compiler, "--binutils", $bins, "--reference", $sdk)
uv run --offline python -B tools/pr03_rebuild.py @common --recover "$original" --stock-apk "$previewApk"
uv run --offline python -B tools/pr03_rebuild.py @common
```

The first invocation recovers the symbolic XAP source in `.cache/pr03-stock/stock.s` from a pinned original. It refuses to replace a different local file. The second invocation uses the saved assembly and no APK. There are no extracted binary chunks in the source. The clean program digest is `8a556af2a2b03a2da4e253ddba2255b6f3e044e00dc3740719ea92574d8d546f` in big-endian XAP word order. The firmware file and transfer use different representations and have different digests.

The historical split was 634 XAP words from C and 16,222 from symbolic assembly. [The MCS-51 assembler](../../tools/pr03_io_control.py) supplied both programs and their lengths. The current C build uses the same instruction encoder for the peripherals. It never reads the mnemonic listings.

The original assembly recovery accounted for 13,275 decoded XAP instructions before moving 19 functions to C. All 2,226 direct branch targets resolve, including 319 references to 126 A05 ROM entries. The test checks all 12 indexed branch tables against instruction boundaries and checks 37 fixed SDK destinations. Many labels in that listing were generated. The C names and types are inferred. An exact link does not establish the behavior of all indirect calls, timing, memory-mapped peripherals or code outside the update.

[The 19-function comparison](../../tools/pr03_control.py) remains a negative control that rejects a one-tick change. The earlier private `--rebuild --android` test used the SDK converter and simulated the Android transfer. The current PowerShell build formats and verifies the image locally. A separate SDK run independently reproduced the control header and all 19,088 records.

## Source record

The [historical project list](https://github.com/lorf/csr-spi-ftdi/wiki/RelatedProjects) pointed to CSR's XAP patches in the Code Aurora project `external/qtil/sba_patches`. Software Heritage archived the [origin](https://archive.softwareheritage.org/api/1/origin/https://source.codeaurora.org/external/qtil/sba_patches/visit/latest/) in [snapshot 8fd0d62e](https://archive.softwareheritage.org/api/1/snapshot/8fd0d62e3f3f55e6ea9fd83999c379b9482f6ea8/). The revision used here is [401b8fa3](https://archive.softwareheritage.org/api/1/revision/401b8fa3177c56d68a4b8cdf0e95230f0b268b77/).

| Input | SHA-256 of downloaded archive |
| --- | --- |
| [csr-xap-gcc-src-434.tgz](https://archive.softwareheritage.org/api/1/content/sha1_git:3b76c895478eb9b5cb90eee7e9340519e596f7d9/) | `c7c865af1c17109924715d03a7e7f8aa8c95f703e920a7f7c4b7a1bf2ff198d1` |
| [gcc-core-4.3.4.tar.gz](https://ftp.gnu.org/gnu/gcc/gcc-4.3.4/gcc-core-4.3.4.tar.gz) | `0a0698a1cd77bbfe8449a9239ef909f19c214116b1bebd859de7aa55af8edfa3` |
| [binutils-2.17.tar.bz2](https://ftp.gnu.org/gnu/binutils/binutils-2.17.tar.bz2) | `b8b6363121a99aaf0309d0a6f63a18c203ddbb34f53683c9a56d568be2b6a549` |
| [gmp-4.3.1.tar.gz](https://ftp.gnu.org/gnu/gmp/gmp-4.3.1.tar.gz) | `7ffa2ee7c85f998844c107db2ecce55ab4b7398f49a2fc0d7308e3e6c74fd1e6` |
| [mpfr-2.4.2.tar.gz](https://ftp.gnu.org/gnu/mpfr/mpfr-2.4.2.tar.gz) | `246d7e184048b1fc48d3696dd302c9774e24e921204221540745e5464022b637` |

All four GNU inputs also matched the digests in CSR's README. The archive contains GCC and binutils changes and their build script. It does not supply the C3410 sources, Bluetooth libraries, memory configuration, I/O program or an emergency loader.

## Host build notes

Use a separate work directory without any board image. This Windows build used a private [MSYS2](https://www.msys2.org/docs/environments/) environment, its native GCC 16.2.0, GNU make 4.4.1 and patch 2.8.1. Package sizes and SHA-256 digests were checked against the MSYS repository database. No system compiler or global path was changed.

1. Unpack the inputs according to CSR's `build.sh`. In the work directory the source roots are `gcc`, `xapbinutils`, `gcc/gmp` and `gcc/mpfr`. Dry-run both patch commands before applying them. Apply `patch -p6 < gcc-xap.diff` and `patch -p5 < binutils-xap.diff`, then expand both extra archives. Use the host GMP 6.3.0 and MPFR 4.2.2 development packages by moving the two older library trees out of the GCC source directory.
2. The vendor script selects `xap-local-xap`. The archived `gcc/gcc/config.gcc` uses only the pattern `xap2*)` for its XAP backend. Add the original script's alias to that case as `xap2* | xap-local-xap)`. Confirm the generated GCC makefile selects `xap/local-xap.h`, `xap/xap.md`, `xap/xap.c` and `xap/xap.opt`.
3. Use separate build directories and local install prefixes. Use `--host=x86_64-pc-cygwin --build=x86_64-pc-cygwin` with these older configure scripts on the MSYS host. The cross targets are `xap2` for binutils and `xap-local-xap` for GCC. Use `--disable-nls --disable-werror --disable-shared`, host C flags `-std=gnu89 -O1 -g0 -fcommon` with legacy implicit declarations and pointer conversions allowed as warnings, and `MAKEINFO=true`. For the older binutils `intl` subdirectory run its configure directly with the same triplets and prefix to avoid passing newer Autoconf alias arguments.
4. Build the assembler, linker and binutils. For GCC use `TCFLAGS=-mas-mode`, `--enable-languages=c --disable-libssp --disable-libgomp --disable-multilib --disable-bootstrap --disable-libmudflap`. Only the C compiler and assembler are needed for the object measurements.

This procedure does not establish which compiler revision or local build options Near Field Solutions used. Preserve PR03 unchanged in Settings. No tool from this experiment is part of a Golden release.

## Object verification

Install the GNU cross tools only inside the build prefix. Follow CSR's script for placing the XAP assembler and linker under the compiler's own `libexec/gcc/xap-local-xap/4.3.4` directory. The installed C driver reported `xap-local-xap` and version `4.3.4`. Both the assembler and linker reported GNU 2.17. On Windows, expose the host MSYS runtime on the current shell's path. Run these commands from the NFC project root, substituting local tool locations.

```sh
python -B tools/xap_objects.py /path/to/xap-local-xap-gcc --binutils /path/to/binutils/bin
python -B tools/xap_objects.py /path/to/xap-local-xap-gcc --binutils /path/to/binutils/bin --api /path/to/CSR101x_A05
```

The [checker](../../tools/xap_objects.py) uses a temporary directory. The first run uses the test declarations. The second requires the A05 interface headers with the same build label as PR03. It supplies no mock CSR declarations in this mode. Both use temporary C library declarations, GCC's own `stdbool.h` and `stddef.h`, and the same flags. This object check measures the experimental modules. The [stock build](#rebuilding-the-stock-application) uses the pinned A05 reference files and the reconstructed application.

The calibration requires a 16-bit character, integer, data pointer and small function pointer, plus a 32-bit long and a seven-word read-only array occupying 14 octets. It checks the access indication offsets and failure codes from the reference [event](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/bt_event_types.h#L596-L613) and [status](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/status.h) declarations. Each module must emit the XAP2+ variant, an ELF32 big-endian relocatable object with machine 0x9BA0, flags 2 and no program headers.

For the optional partial link the checker explicitly selects `OUTPUT_ARCH("xap2+")`. It checks the allocated totals again and requires the full 440-ID catalog, format marker and MIME type exactly once in allocated read-only sections. The target flag `GOLDEN_SLRC610_ONLY` restricts registration to the SLRC610, omits Type A dispatch and selects a 268-word table. Two unsigned increments fit in each word. A zero continues a gap by 255 without accepting the intermediate ID. The packer checks [the packed table](../catalog_packed.inc) against [the original ID list](../catalog.inc). The simulated lookup checks every 16-bit input against the catalog. The generic host build keeps the sorted list and binary search. No device addresses are assigned and no entry point is supplied.

## Measurements on 2026-12-30

| Module group | Code | Read-only data | Initialized data | Zeroed data |
| --- | ---: | ---: | ---: | ---: |
| Sticker state machine | 2,593 | 55 | 0 | 0 |
| Board controller and game reporting | 5,945 | 273 | 8 | 786 |
| SLRC610 transport | 2,283 | 41 | 0 | 55 |
| CSR startup, event routing, access and timer | 861 | 0 | 0 | 9 |
| Optional PIO | 500 | 0 | 0 | 10 |
| Inventory and passive profile diagnostic | 417 | 0 | 0 | 0 |
| Optional packed peripheral and mailbox | 305 | 0 | 0 | 3 |
| **Total in 16-bit words** | **12,904** | **369** | **8** | **863** |

The test declarations and the A05 headers both produced the same per-module section counts, 14,144 words before final linking. The optional PIO adapter now [rejects reserved pin assignments](../SLRC610.md#optional-csr-pio-transport). The complete development object includes alternative transports and diagnostics. The final link can discard unused sections or add code, padding and data. Do not subtract PR03 file length from the device's RAM capacity to predict fit.

The six largest observed assembly `enter` operands were 67 for `inventory`, 65 for `slrc610_exchange`, 64 for `read_many`, 56 for `slrc610_command`, 49 for `golden_tick` and 35 for `board_game_discover_v`. These individual amounts exclude deeper calls and interrupt activity. The actual stack margin is unknown.

The partial link leaves 17 external symbols. These comprise four XAP register symbols, two compiler arithmetic routines, two C memory functions and nine CSR functions for Bluetooth replies, fault records, the clock, timers and PIO. The earlier build needed `memcmp`, which the reference ROM did not export under that name. [golden_equal](../golden.c) now compares the full storage word of each element.

## Reference link test

With a trusted local A05 developer tree, run the following command in the NFC worktree. The reference path points to the directory containing `include/CSR101x_A05`, `lib/gcc/xap-local-xap/4.3.4`, `lib/CSR101x_A05` and `lib/otau/v6`.

```sh
python -B tools/xap_objects.py /path/to/xap-local-xap-gcc --binutils /path/to/binutils/bin --reference /path/to/xIDE/tools --stock-apk /path/to/DropMix-Golden.apk
```

The [link test](../../tools/xap_link.py) checks seven reference files against recorded SHA-256 values. It uses the target's own C headers, the A05 application headers and `HAVE_ROM`. It follows the [A05 linker settings](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules.CSR101x_A05#L3-L16) with `rom_img.elf` supplying symbols only. The test retains [the v6 update functions](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/otau/v6/csr_ota.h#L60-L160) in every linked program. It never calls them. Traces of the generated test programs stay in temporary files and no executable is retained.

First the test deliberately omits the application. All 17 controller references resolve. The four linker errors name the missing [power, initialization and system event callbacks](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/main.h#L20-L77) and [link manager callback](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/ls_app_if_event.h#L19-L42). They are `AppPowerOnReset`, `AppInit`, `AppProcessSystemEvent` and `AppProcessLmEvent`.

Next a [link fixture](../../tools/xap_link_test.c) supplies those exact callback signatures. It has no real hardware inputs and counts events in place of the original application. The same reference ROM, RAM library, linker script and v6 application library are used in both measurements. The extended case retains the writer, normal play, inventory, button, disconnect, bus and update handoff paths. All 440 IDs, both sticker constants and the three v6 updater functions survived linking. Both the control and extended ELF tables still list `persistent_mem` and `ptest_slut` as undefined. Both names are already present in the reference ROM's undefined list and [forced by the vendor script](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/external_syms.ld). No values were invented for them.

### Playback-only comparison

Run the same reference command with `--stock-apk`. The current check uses the Settings PR03 asset from Golden 1.3.1. The supplied file is read only. The resulting [public API comparison](PR03.md#scope-of-a-playback-only-change) runs against the control case. The new measurements all use that same baseline fixture with the reference OTA functions retained. They omit the optional writer service and its timer.

| Alternative under test | Added program words | Added words through application data | Input still required |
| --- | ---: | ---: | --- |
| Ten-word playback adapter | 359 | 663 | Known replacement, two preserved prefix words and complete 12-byte compact or 45-byte NDEF record |
| Playback with complete-frame exchange | 2,864 | 3,948 | Native inventory, selected antenna, configured reader and bounded exchange |
| Playback with register exchange | 3,418 | 4,520 | Native inventory, selected antenna, configured reader and verified bus |
| Type 5 discovery and complete frames | 3,021 | 4,105 | Exclusive ISO 15693 window, native order and bounded exchange |
| Type 5 discovery and registers | 3,575 | 4,677 | Exclusive ISO 15693 window, native order and verified bus |
| Type 5 discovery and protocol switch | 4,112 | 5,260 | Exclusive bus, native tuning and readback |
| Same with `--mapped-only` | 3,556 | 4,175 | Same native dependencies, mapped Type 5 stickers only |
| Type 5 discovery, protocol switch and mailbox | 4,238 | 5,387 | Exclusive native start, valid buffers and native tuning |
| Same with `--mapped-only` | 3,682 | 4,302 | Same native dependencies, mapped Type 5 stickers only |

The [adapter](../playback.c) replaces the previous eight-octet test routine. The isolated object retains the catalog and record helpers. The other builds retain the existing play lifecycle, per-card resolution, service loss, disconnect, update revocation and reader fault handlers. The last two add [Type 5 discovery](../SLRC610.md#read-only-type-5-discovery). The checker rejects unexpected named writer paths. Each row represents a separate alternative. The measurements do not establish available space in PR03. They exclude the C3410 bindings, mode switching and any changes needed to install an application.

The partial link contains 524 program words and 304 read-only data words before link relaxation, with zero allocated mutable data or BSS. It imports four XAP register symbols and `memcpy`. Only locally compiled controller objects enter that link. After the reference linker shortens branches and references, the measured increase is 359 program words plus 304 data words. Stack and caller storage are additional. The linked test program with the SDK, control callbacks and updater is temporary.

To repeat the [instruction replay](../../tools/pr03_play.py), set `GOLDEN_REPLAY_OUT` to a new directory before [running the host tests](../GAME.md#offline-reproduction). For the standalone source archive, set the same variable before running `simulate.py`. The three synthetic card files and the first simulated reader cycle are exported. The latter enables [ordered mailbox replay](../SLRC610.md#bounded-mailbox) in addition to the fixed register tests. Append the following arguments to the reference command with `--stock-apk`, substituting the same directory and a new object path.

```text
--replay-inputs /path/to/synthetic-data --record-object /path/to/playback.o --controller-object /path/to/controller.o
```

The standalone playback test runs seven compiled adapter functions and supplies a bounded model of the four-octet copy. It compares the results to the desktop C output and feeds the target results into the [PR03 game replay](PR03.md#reader-to-game-handoff). Both formats passed for all 440 choices. The 6,160 negative cases cover truncation, insufficient space, corrupt messages, original and Type 2 profiles, and out-of-range prefix or identity words. This subset interpreter models the exercised branches and synthetic RAM. It does not model real interrupts, instruction timing, the radio, RAM availability or crash recovery. The optional relocatable object cannot be installed by Settings.

The [host run](../../tools/board_writer_sim.py) checks both record formats against 440 independently generated catalog vectors. The resulting eight-byte identities match the full simulated report in five slots with each replacement alone, before an original and after an original. It also checks wrong lengths, unsupported profiles, corrupted records, invalid identity length and different physical serials for one printed ID. The test supplies order. It cannot measure physical stack behavior.

### Compare with the Settings image

The optional `--stock-apk` input verifies [the six stock ranges](PR03.md#settings-pr03-load-ranges). It reads the application endpoint from that image and the strict limit from the reference map. With those assumptions the maximum growth is 7,981 words. The final column subtracts the measured growth and the incremental service and timer costs. The [new application service](../golden_service.db) uses 35 words with the reference database generator. Allow 18 octets for one primary service, 21 per 128-bit characteristic declaration and five per padded single-octet value. Neither requests a client configuration. The [SDK timer](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/timer.h#L23-L70) takes six words. The [combined test](#service-and-timer-placement) accounts separately for a new full table, an eleven-slot pool and the application callbacks.

| Play handling | Reader entry | Added program words | Added words through application data | Estimated words left before native integration |
| --- | --- | ---: | ---: | ---: |
| Native game | Complete frame | 6,307 | 7,446 | +494 |
| Native game | Register | 6,861 | 8,018 | −78 |
| Native game | PIO | 7,222 | 8,389 | −449 |
| Complete reports | Complete frame | 6,883 | 8,022 | −82 |
| Complete reports | Register | 7,433 | 8,590 | −650 |
| Complete reports | PIO | 7,797 | 8,964 | −1,024 |
| Native game with Type 5 discovery | Complete frame | 6,462 | 7,601 | +339 |
| Native game with Type 5 discovery | Register | 7,014 | 8,171 | −231 |
| Native game with Type 5 discovery | Packed peripheral | 7,090 | 8,249 | −309 |
| Native game with Type 5 discovery | Packed peripheral and protocol switch | 7,550 | 8,753 | −813 |
| Same with `--mapped-only` | Packed peripheral and protocol switch | 6,371 | 7,038 | +902 |
| Native game with Type 5 discovery | Mailbox and protocol switch | 7,676 | 8,880 | −940 |
| Same with `--mapped-only` | Mailbox and protocol switch | 6,497 | 7,165 | +775 |
| All sections retained | All | 9,064 | 10,279 | −2,339 |

In the first three rows [the native game](../GAME.md#native-game-lookup) handles ordering, duplicate checks and reports. The next three retain the whole report encoder. Each row with unused sections removed requires exactly the intended game and reader entry points to survive. [Whole-frame exchange](../SLRC610.md#complete-frame-interface) assumes a synchronous native callback and a last-moment cancellation check. Its presence in PR03 is unverified. The register path needs a known bus. The PIO path needs verified pins. Negative margins would overflow this model. Positive margins allow further investigation only.

### Mapped Type 5 build

The full writer measurements include the [power-up selector](PR03.md#power-button-and-advertising), the native [reader wrapper](../csr_boot.c) and cancellation on the link-complete event that PR03 uses for its [stock update transition](PR03.md#stock-update-event-path). With the Settings APK and synthetic replay inputs, the link test also runs the [selected-slot playback check](PR03.md#selected-slot-playback-check), [shared peripheral checks](PR03.md#shared-status-transfers) and the timeout-to-reset-request test. These tests reuse the compiled instructions from independent temporary programs. No application image is exported.

Add `--mapped-only` to the reference command and use new output filenames. This defines `GOLDEN_MAPPED_ONLY=1` for the SLRC610 build. Apply the same definition to every translation unit because it changes the size of `Golden`. The two buffers each use 52 elements instead of 316, saving 528 XAP words. Omitting the other sticker paths saves another 1,179 program words in the link with both [protocol switching](../SLRC610.md#borrowing-the-reader) and the mailbox. The capability mask allows only `CAP_V4` and `WRITE_V4`. The native game still owns the originals. Raw SLIX2, compact blocks, ILT-M and external NDEF callbacks are unavailable in this build. A mapped SLIX2 can still qualify via its normal four-byte Type 5 blocks.

The mailbox estimate is 7,165 + 35 + 6 = 7,206 words against 7,981. The reference link retains the three v6 functions and uses four test application callbacks. This 775-word difference excludes native integration and cannot establish sufficient memory, runtime stack or updater recovery. With all alternatives present before final linking the mapped object totals 11,264 program, 336 constant, 8 initialized and 335 zero-initialized words. Neither the optional playback adapter nor the controller object contains a replacement PR03 application.

The two measured columns compare `PROG_APPCODE_END` and `DATA_DATA_END` between test programs. A final C3410 map could differ due to shared routines, alignment, branch sizes or different memory settings. The native application must still implement reader inventory, antenna selection, bus ownership, game state, owner connection, button, light control and update handoff. Its callbacks are passed at runtime and do not appear in the linker’s undefined symbol list. The [embedded peripheral program](PR03.md#reader-startup-and-peripheral-replay) is now identified. Its complete integration, application linker map, storage layout and recovery remain unverified.

The optional `--controller-object` saves the unbound controller modules from the partial link, including the writer, reader, discovery, game and handoff code. It contains no PR03 bytes, SDK libraries, application fixture or updater implementation. The small `--record-object` is a separate decoder experiment. Both review objects are **unbootable**. Do not use the updater to test them. The [startup requirements](../STARTUP.md) and [recovery checks](PR03.md#what-can-be-restored) still apply.

### Service and timer placement

The [combined reference link](../../tools/pr03_start.py) occupies `0x6FD2` to `0x8EB8` exclusive in addition to the reassignment below. The reference data end must be strictly below `0x8F00`, leaving **71 words** before the high limit. The two words below the reader data are padding. The table is now present once. The earlier two-table test did not include all the connection and switch callbacks.

| Allocation | Words, end excluded | Purpose |
| --- | --- | --- |
| Original timer storage | `0x6598–0x65D4` | Preserved. The reader context starts immediately afterwards. |
| Catalog | `0x6E63–0x6F6F` | The 268 words of sorted, compressed IDs occupy part of the old table range. |
| Board interface | `0x6F6F–0x6F7A` | Eleven words of compiled `BoardIO`. The test supplies inventory and exclusive access. |
| Padding | `0x6F7A–0x6F7C` | Neither word controls the reader. New Golden entries use [two leading zeroes](../GAME.md#leading-bytes-in-a-golden-report). |
| Reader data | Starts at `0x6F7C` | No change to the completion pointer or antenna selectors. |
| Timer pool | `0x8BE1–0x8C23` | Eleven zeroed slots, six words each. The original TimerInit is called once. |
| Application database | `0x8D62–0x8E9E` | 281 standard service words with the GD01 revision, then the 35-word Golden service. |
| Radio interface | `0x8B81–0x8B84` | The compiled configuration callback is present. Ownership and release default to zero. |
| Type 5 antenna table | `0x8EA6–0x8EB8` | Eighteen reserved words. Only the simulation supplies values. |

The earlier two-table implementation copied all 281 words on first use. Moving to one table saved 280 words including code changes. Before adding the new behavior, the margin rose from 13 to 293 words. The [connection and switch callbacks](../STARTUP.md#game-connection-and-idle-timer) and board interface previously reduced that margin to one word.

The [reader](../slrc610.c) now checks the shared idle registers and the cleanup tail in order from two constant tables. Their 17 words replace repeated instructions. The [sticker encoder](../golden.c) fills the body separately from the capability container. With the mapped command limits, these changes removed 230 linked program words, for a net saving of 213 words. Adding a current-time and owner check and deferring game scans and light modes during a write consumed 38 words. The slot callback and scan scope took 118 of the remaining 176 words. The fault-only exit and report guard took another 27, leaving 31 words at that stage.

In the combined link, the [direct register binding](../STARTUP.md#compiled-register-path) replaces the portable mailbox descriptor path. The new binding includes the clock, control pair, ownership checks and shared fault guard. That version left 78 words. The combined [status guard and slot light path](../STARTUP.md#direct-game-lights-and-writer-isolation) share the bounded submission and use the remaining room after simplifying mapped-only checks. At that point the allocation used all 7,981 words. Sharing the command parser and reusing the validated wire UID in discovery saved enough for the antenna configuration routine, table and readback, leaving 28 words. Including held warm reset in the early selector costs two words. That version used 7,955 words.

The current adapter also compiles [the reader driver](../slrc610.c) with `GOLDEN_PR03_DIRECT`. It binds the bounded register routine and the live game clock directly and checks the loaded protocol values. The adapter object includes this fixed port. The portable controller still contains other transports for the separate tests. The PR03 link rejects any retained portable `slrc610_` symbol so that two controllers cannot own the reader. This saved 169 words. [Writer antenna control](../STARTUP.md#writer-antenna-selection) then added 93 words. The [live target check](../SLRC610.md#checking-the-selected-sticker-before-a-write) added 49 words by sharing the system information parser with the game. Removing the second copy of the modem settings freed eight program words in this build and five words of working RAM. Removing the separate sticker enable check saved another five program words. The high range uses 7,910 words and still needs the missing physical board callbacks. This calculation does not establish real bus ownership, storage fit or a safe runtime stack.

The [timer replay](../../tools/pr03_writer.py) runs the combined writer with independent fixture inputs. It supplies only modeled platform responses and selected library operations. With `--replay-inputs` it checks all 2,200 writes and fresh game reads against the Java vectors and the single-card PR03 report fixtures. The [native slot test](../STARTUP.md#native-slot-and-reader-fault) reads the A4 and A5 data from the same memory that produced the A3 report. See [what runs and what is modeled](../STARTUP.md#compiled-writer-and-fresh-game).

### Permanent storage budget

[The combined link](../../tools/pr03_start.py) now reports permanent storage separately from RAM. It checks each allocated section of the temporary ELF, its load flag and word count. It compares the resulting total with the linker symbols. This is an optimistic budget for keeping the PR03 sections and adding the current compiled code without compression. No update is generated.

| Item | Added words | Added bytes |
| --- | ---: | ---: |
| Verified Settings PR03, including its existing descriptors | 19,088 | 38,176 |
| Additional compiled code | 7,081 | 14,162 |
| Additional constants | 101 | 202 |
| Initialized data including the relocated service table | 342 | 684 |
| Catalog and interface in the former table space | 0 | 0 |
| Zeroed working memory and one-word gap | 0 | 0 |
| **Total** | **26,612** | **53,224** |

The `.catalog` section uses 281 existing initialized words that were already counted in PR03. The 385 zeroed words and the one-word gap consume RAM only. Moving 36 of the zeroed words into the previous timer allocation would leave the same permanent storage requirement. New descriptors, alignment and missing hardware code could increase the total.

The [PR03 application store](PR03.md#application-storage-in-pr03) leaves at most 48,640 contiguous bytes on the 64 KiB reference. This would permit adding at most **5,232 loaded words** to PR03. The combined program needs 7,524. The shortfall is **2,292 words or 4,584 bytes** before any further reservations. In this model even the extra code alone exceeds the available growth. The 71 unused RAM words are unrelated to this limit.

As a separate check, the [public SDK v6 reference loader](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/otau/v6/bootloader.img) has 7,646 consecutive word records, or 15,292 bytes. The reference file matched the pinned repository entry and SHA-256 `53e26608245a6cde2710a979e5d76262b4339ffa8046cab498a5127357534f7d`. Even disregarding placement, 53,224 plus 15,292 exceeds 65,536 by 2,980 bytes. This is a separate comparison. Do not subtract the loader twice. The board's installed loader has never been identified and the reference file was neither installed nor included in the project.

#### Smaller compiled build

For the same combined link, add `--optimize-storage` to the [reference command](#reference-link-test) with `--mapped-only`, `--stock-apk` and `--reference`. The option adds GCC 4.3.4 flags `-ftree-pre -fno-tree-sink` to all translation units before compilation. The original flags remain the default so the earlier tests stay reproducible. The option leaves the application features, reader checks and card catalog intact.

| Measurement | Default | Smaller build |
| --- | ---: | ---: |
| Added loaded words | 7,524 | 7,470 |
| End of RAM allocation, exclusive | `0x8EB8` | `0x8E82` |
| Remaining reference RAM words | 71 | 125 |
| Estimated packed bytes | 53,224 | 53,116 |
| Bytes over the contiguous EEPROM ceiling | 4,584 | 4,476 |

Of 35 alternative flag sets tried, 34 compiled. The best reduced the earlier link by 52 words. With the smaller reader the same flags save 54 words. The remaining space in the smaller build is insufficient for the projected application. Both runs of the short reference replay tested 440 selections across five slots, individual writes and overwrites, recovery startup and 148 simulated update outcomes. The earlier full 2,200 write and readback cases belong to the default compiler configuration. These experimental compiler tests produced no installable GD01 image and did not measure physical EEPROM capacity.

#### Active survey link

Use `--check-survey` with `--mapped-only --optimize-storage --check-packing` and the local compiler, SDK and Settings APK used in the [reference link test](#reference-link-test). This selects the [five-antenna inventory](../SLRC610.md#five-antenna-nfc-v-survey) in the packed program. The ordinary uncompressed comparison stays separate. Both packed configurations use the same startup selector. The command creates temporary reference links only.

| Item | Earlier supplied inventory | Active survey |
| --- | ---: | ---: |
| Program before packing, words | 6,741 | 6,949 |
| Packed program, words | 3,874 | 3,942 |
| Other loaded data, words | 466 | 476 |
| Decoder metadata, decoder, resident code and route tables, words | 560 | 548 |
| Padding and guard inside the load, words | 214 | 8 |
| Contiguous addition, words | 5,114 | 4,974 |
| PR03 plus one padding word, bytes | 38,178 | 38,178 |
| Estimated total, bytes | 48,406 | 48,126 |
| Margin under the hypothetical limit, bytes | 234 | 514 |
| High RAM words available within padding | 212 | 6 |

The survey configuration uses [grouped reads](../SLRC610.md#reading-the-writable-area) for the body of eligible SLIX and SLIX2 tags. The container and immediate pre-write destination checks still use single-block reads. Both forms require one security byte per block. The survey writer compiles without tree PRE and accepts commands exclusively through the paired GATT path. The mapped reader checks the capability container, bounds and access for every snapshot. The survey uses the same encoder for the write target and for a full 48-byte TLV comparison in preview and game discovery. This eliminates a second copy of the NDEF parsing logic. Unrecognized data needs explicit overwrite consent. The [live permission checks](../SLRC610.md#sticker-permissions-before-each-block) run immediately before each block is written. The register driver shares ordered tables of required register bits. Each check still verifies the live frame and deadline. The active build fits the same memory range with less unused space after its resident code. The survey includes [idle button sampling](../STARTUP.md#sampling-the-button-during-preview) and [transmitter drive checks](../SLRC610.md#pr03-transmitter-drive). Both columns include 130 metadata words, 143 resident words and 48 route words. The earlier reference used a 239-word decoder. The current survey uses 227. This includes the [system event handler](../STARTUP.md#recovery-when-the-button-is-released). The active survey uses the native ordered lists. A single word records a clear scan, one candidate slot or an unsafe observation. A partial scan always refuses a writer request. The report and writer share the [same expiration check](../STARTUP.md#shared-port-and-game-reports). The A05 compiler produces smaller code with tree DCE disabled on the startup, board, writer and message objects. The survey build also omits tree PRE for the message object and tree loop optimization and reassociation for the board object. On the A05 survey build the writer and startup objects omit common subexpression elimination across jumps. The mapped snapshot replaces all 52 bytes on success. The [receiver check](../SLRC610.md#receiver-and-collisions) remains active.

**Sharing memory with startup.** The [direct reader](../slrc610.c) compares the native modem to the same fixed preset before and after NFC-V. It now saves just 18 antenna settings. Omitting 23 duplicate modem values and a reserved position reduced the earlier runtime from 390 to 366 words. The current survey link uses 365 runtime words. The first smaller link failed the decoder size check. Compiling only the decoder with `-fno-regmove -fno-tree-loop-optimize` saves 12 words on the reference A05 tools. Startup needs 130 metadata words, 227 decoder words and 16 normal destinations simultaneously. The [linker script](../../tools/pr03_start.py) reserves 373 words and reuses them for runtime after clearing. Both overlap checks remain active. The current runtime leaves eight words in this region. Six spare high words remain in the guarded survey layout. These two areas are separate.

The [GD01 revision comparison](../ENGINEERING.md#identifying-gd01-and-testing-the-android-transfer--2026-12-30) found only two initialized data words changed in the survey link. The code, catalog and section sizes matched the prior build.

The survey inspects a single game observation at its own position and supports confirmed replacement of unrecognized data. Sharing the timeout check made room for the [failed-copy waiting phase](../WRITER.md#waiting-after-a-copy-failure). The emulator compared all 6,949 words with the compiler output after 7,884,789 simulated decoder instructions. The [addressed antenna check](../SLRC610.md#two-tags-in-the-writing-slot) fits by building only transmitted command bytes and checking reply bounds and octets once in the common exchange function. On the survey build the message, startup and board objects also omit IPA pure/const inference, register moves and sibling call optimization respectively. The other storage, ROM, loader and timing assumptions below remain unverified.

#### One contiguous controller load

The [call-site link](../../tools/pr03_start.py) assembles only Golden instructions using the XAP tools. The packed version has 31 sites totaling 65 program words. Their destinations include the registered Bluetooth event handlers, the timer pool, the database getter and the callback for an empty scan. They replace the same number of words in volatile memory. The replay checks all 17,524 other words in the Settings program, including those outside its instruction coverage. The relocated service table and the catalog are separate data changes.

The [startup test](../../tools/pr03_packing.py) places the seven components in one span. The active survey occupies `0x7B91` through `0x8EFE` inclusive. The earlier supplied-inventory comparison starts at `0x7B05`. The lower end of the expanded program at `0x6FD2` needs no initial payload. The decoder creates it. The simulation discards the expanded program and controller instructions before registering the callbacks. It then decodes the resident code and the native calls from their actual word addresses. Only a successful unpack makes the controller instructions available again. The active survey compares all 6,949 expanded words and decodes 5,800 controller instructions in the covered routines.

The [reference A05 linker](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/lib/CSR101x_A05/xap_ram_rom.ld#L55-L84) inserts one word before the read-only data. The [Settings ranges](PR03.md#settings-pr03-load-ranges) leave the corresponding address `0x64BD` unused. The replay includes that padding in one copy of the program and constants, leaving their addresses unchanged. This keeps the count at six destinations, with no assumptions about a seventh. The [XUV comparison](#a05-application-and-configuration-xuvs) now reloads the configuration store, radio data and lookup entries as opaque words. Their hardware operation is outside the replay.

For the survey, the 4,974 words add 9,948 bytes. Adding the two-byte program alignment word and 38,176 stock bytes gives **48,126 bytes**. The [transmitter change](../SLRC610.md#pr03-transmitter-drive) added 13 program words and six packed words. The shorter decoder and two fewer padding words reduced the delivery size by 16 bytes. The final packet contains six bytes without a lead word. The previous grouped-read link needed an extra lead word to avoid a 48,200-byte total. That exact multiple of 20 triggers an [empty Android data request](PR03.md#when-android-marks-the-last-data-packet). When necessary the build includes a zero word immediately before the packed stream, within memory later overwritten by the expanded program. This preserves all entry points, the decoder input, the upper guard and the six ranges. The test verifies XUV addresses, RAM contents and range arithmetic. The ordinary replay stops at the XUVs. A separate emulator compared the SDK application records in memory. The loader's acceptance of a different layout, the meaning of the fourth field of each descriptor, the actual storage available and physical recovery are all unverified.

#### A05 application and configuration XUVs

The [SDK rules](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules#L537-L543) use two passes of the target objcopy tool. The [A05 address rule](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules.CSR101x_A05#L11-L14) moves program addresses into the data map. The [local conversion](../../tools/pr03_xuv.py) uses the source-built XAP assembler, linker and objcopy on sections that already contain the linked words. The compiler inputs are temporary. The verified Settings application supplies all original regions. No connected board supplies configuration.

1. Recreate the unmodified six regions. Translate the program base from program word 8 to data word `0x2008`. Emit `CONFIG_STORE` alone in the configuration XUV and exclude it from the application XUV. The two files must contain 75 and 18,986 words respectively.
2. Repeat for the packed controller. Keep the configuration, radio and lookup words identical. Check every value and address, including both edges of every section. XUV addresses advance in words. The Settings file uses byte offsets. On the survey build the two XUVs contain 75 and 23,961 words. The 24,036 words exclude the assumed 54-byte EEPROM header and descriptors.
3. Discard the compiler's expanded program. Fill the simulated destination with unrelated data and load the parsed XUV words. Register the callbacks and run the startup, writer and return-to-stock checks on this state. The decoder still has to restore the complete controller. Each of the four intermediate XUVs also has five negative tests for a missing line, duplicate, wrong base, invalid syntax and changed value.

For a standalone stock check, use the same `$bins` directory as the [reference link](#reference-link-test). The standalone command needs no controller link or device. It checks the 19,061 payload words and compares the parser against the existing 19,088-word PR03 file, including both header styles and eight damaged copies held in memory.

```powershell
uv run python -B tools/pr03_xuv.py "$apk" --binutils "$bins"
```

**SDK rules.** The [EEPROM update target](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.uenergy#L272-L290) uses `gennvsimage` before any optional application configuration merge. The combined [factory target](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.uenergy#L314-L325) is separate. The [v6 branch](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.uenergy#L216-L225) ignores the newer configurable slot properties. The [makefile's clock settings](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.uenergy#L15-L27) agree with the third PR03 header word. The example application offset `0x4200` is commented out. It agrees with the end of the [application store](PR03.md#application-storage-in-pr03) but cannot establish the real start address.

**Application comparison in memory.** The [archived converter](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/bin/gennvsimage.exe) ran in an isolated x86 emulator with virtual input and output. With an explicit settings store at byte `0x4100` the converter rejected placing unmodified PR03 at byte zero. The application alone would occupy `0x0000–0x951F`. This excludes a raw write at zero. It does not identify the Bluetooth loader's actual destination.

The [makefile](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules#L262-L267) derives the store argument from a separate configuration file. The comparison used the application rule without that separate file, retaining all 75 embedded configuration words. The stock result matched all 19,088 byte offsets and word values. The converter adds two section comments at the descriptor and data boundaries. The parser permits those markers together in exactly those positions. It still validates every address and word.

The same emulator serialized the six experimental ranges as a 48,126-byte application. In the [Android delivery test](PR03.md#compiled-application-through-the-android-adapter) the ARM64 file parser, configuration merge and complete adapter payloads are also in the path to the XAP startup replay. After checking the offset and size of every region and comparing all the words with the XUVs, the emulator supplied the recovered RAM regions to the startup test. Simulated overwrite, fresh game read and both update decisions passed. There was no factory merge, stored application file or connection to a board. Loader placement, capacity, tuning, independent clearance and crash recovery still require hardware evidence.

To check a trusted local SDK, append `--gennvsimage <full-path-to-the-SDK-tool>` to the stock command. The native CLI path has not run here. It requires both the specific overlap refusal and exact stock comparison. It accepts only the stock pair and leaves no image.

#### Compiled port and game reports

The earlier [reference link](../../tools/pr03_packing.py) uses the SLRC610-specific [board controller](../board.c), the [shared port callbacks](../STARTUP.md#shared-port-and-game-reports) and a smaller target [millisecond clock](../csr_runtime.c). The portable build retains the raw inventory API. Only the packed build generates its report from PR03 game results. The link still needs a real inventory provider for writing.

| Item | Size |
| --- | ---: |
| Factory PR03 asset | 38,176 bytes |
| Controller instructions before packing | 6,899 words |
| Packed instructions | 3,997 words |
| Constants and other loaded data | 441 words |
| Decoder tables and code | 130 + 239 words |
| Resident code and three route tables | 120 + 48 words |
| Allowance for seven extra descriptors | 56 bytes |
| Modeled total | 48,182 bytes |
| Margin below the assumed 48,640-byte limit | 458 bytes |
| Guarded upper RAM remaining after expansion | 97 words |

The packed clock divides the 48-bit microsecond count by 1,000 in three unsigned steps. Each step carries the remainder into the next 16-bit word. The test supplies the clock input and compares the compiled result with the low 32 bits of the full quotient. All 6,328 inputs matched, including the 65 millisecond counter rollovers in the 48-bit time range.

To repeat this check, add `--mapped-only --optimize-storage --check-packing` to the [reference link test](#reference-link-test) with the local Settings APK. The check includes interrupted blank writes and overwrites. Add `--replay-inputs` with the catalog fixture directory for every card and slot. Use [the Android replay](../../tools/pr03_android.py) with `--also-packed` and `--jdk-bin` for the Java clients.

The decoder restored every instruction in 8,526,233 simulated instructions. This gives no measurement of board startup time, watchdog margin or electrical behavior. The layout assumes contiguous 64 KiB storage and the reference RAM limit. It omits final loader and board integration costs. This GD01 layout test produced no installer or flash image.

#### Resident callback link

The figures below record the earlier startup layouts. For the current results see the [active survey](#active-survey-link). The first `--check-packing` comparison used a separate controller link. The [registered startup test](../STARTUP.md#registered-recovery-and-bluetooth-callbacks) wraps the factory power callback and makes the one-time decision outside the compressed controller. The ordinary controller's reset wrapper and separate gesture function are discarded only in this configuration. The packed initializer still samples the fault records. The allocation reserves the old one-word recovery flag to retain the 390-word RAM layout.

| Component | Initial packing test | Registered callbacks | With retained RAM recovery |
| --- | ---: | ---: | ---: |
| Controller program before packing, words | 7,042 | 6,991 | 6,991 |
| Packed program, words | 4,052 | 4,017 | 4,017 |
| Decoder and metadata, words | 369 | 369 | 369 |
| Resident code, words | 86 | 106 | 120 |
| Callback data, words | 32 | 32 | 48 |
| Allowance for extra descriptors, bytes | 48 | 48 | 56 |
| Storage estimate including PR03, bytes | 48,188 | 48,158 | 48,226 |
| Conditional storage margin, bytes | 452 | 482 | 414 |
| Free high words with boundary guards | 2 | 33 | 3 |

The decoder and metadata occupy the first 369 words of the 390-word working area. Five unused words separate them from the 16 normal callback addresses. The active table and a separate quiet copy sit above the resident program and survive clearing of the working area. The [reference link](../../tools/pr03_packing.py) compares all 48 compiler-generated entries to independent expectations, checks for overlap and rejects unexpected loaded sections. The resident file alone uses `-fno-tree-pre` to fit this layout. The 6,991-word program expanded exactly in 8,628,370 simulated instructions.

For the final column, start with 38,176 PR03 bytes and 443 added words of constants and initialized data. Include 4,017 packed words, 130 metadata words, 239 decoder words, 120 resident words and 48 callback words. Seven additional eight-byte descriptors are an allowance. Actual loader records, integration cost and physical capacity are unknown. Three free high words leave almost no room for the missing board interfaces. No target timing, watchdog setting, accepted load configuration or recovery procedure has been measured.

#### Initial packed program experiment

The [reference link test](#reference-link-test) with `--mapped-only --optimize-storage --check-packing` now uses the [latest controller link](#compiled-port-and-game-reports) above. The following figures record its predecessor. The option needs the verified Settings APK and the A05 reference tree. The [storage experiment](../../tools/pr03_packing.py) reads **only the added controller's program section** from the temporary test link. It does not compress PR03, make an update or change the input APK. The reference route addresses and service prefix are simulator inputs.

| Estimated storage | Words | Bytes |
| --- | ---: | ---: |
| PR03 including its existing descriptors | 19,088 | 38,176 |
| Extra constants and initialized data | 443 | 886 |
| Golden program after packing | 4,052 | 8,104 |
| Two sums and 128 classification words | 130 | 260 |
| Temporary [decoder](../golden_unpack.c) | 239 | 478 |
| Resident [startup and quiet handlers](../golden_rescue.c) | 86 | 172 |
| Two tables of 16 callback addresses | 32 | 64 |
| Allowance for six additional eight-byte descriptors | 24 | 48 |
| **Total** | **24,094** | **48,188** |

The estimate leaves **452 bytes** under the 48,640-byte contiguous ceiling. Six records are an accounting assumption. The model allows neighboring initialized ranges to share a record. No known loader has been shown to load these sections in that arrangement. The real device, loader reservations, accepted image format, startup binding, radio integration and alignment may consume more. This is the first smaller storage estimate in this series that leaves room under that ceiling.

**How the program is stored.** The encoder separates the two bytes of each XAP word. Previous opcodes predict seven opcode classes. Current opcodes predict four operand classes. Two shared final-bit tables keep the model at 1,664 counters. The encoder checks how far output can advance ahead of the input. The compiled range decoder independently refuses to overwrite an unread input word. It requires exact input consumption, zero padding and residual, and both 16-bit sums. These sums are checks for accidental damage. They provide no authenticity guarantee and do not validate other sections. The replay compares **every one of the 7,042 recovered words** against the temporary compiler output before accepting normal initialization.

**Memory use during the experiment.** The existing stock reset clear precedes the initial button sample. The replay checks that 1,664 words of the five slot bodies remain zero after the power callback. They start after the ten count and result words. The selector clears these counters before entering the native initializer. This leaves 86 slot words unused and avoids the update flag and timer storage. The controller's 390-word zero-initialized area holds 130 metadata words, 239 decoder words and 16 normal destinations with five words unused. The resident 86 words and live 16-word table use the high region beyond the existing end guard. Only **two unallocated high words** remain with the guard in place. This is a very tight reference layout. The experiment assumes the slot bodies can be reused before the native initializer runs. Any interrupt, timer or ROM use of the slot bodies during decoding could invalidate the design.

**Cost and controls.** One successful full decode took 8,693,311 interpreted instructions. These are neither cycles nor a measured delay. Watchdog behavior, stack capacity, execution from these locations and concurrent radio work remain unverified. Thirty-six compiled decoder cases used four synthetic inputs and checked valid output, zero and excessive lengths, short or extra input, changed first or last bits, a changed sum and an invalid class. The [held-start tests](../STARTUP.md#recovery-before-unpacking) skip the decoder completely.

### Optional test of former timer storage

The [alternative layout](../../tools/pr03_memory.py) places 18 antenna settings at `0x6598` and 18 scan-state words at `0x65AA`. This leaves 24 unused words before the reader context at `0x65D4`. The existing native startup clears this area. The separate uncompressed experiment reduces the reserved high area from 385 to 349 words. The resulting margin is **107 words**. The standard and packed links leave the old timer range unused.

The verified non-program sections have no direct word pointing into the old pool. Of two immediate matches in the program, `0x0583` supplies the original TimerInit address and `0x2774` is a relative call to the memory clear routine at `0x8D0D`. The simulation redirects the timer registration to the new pool in both layouts. The optional test observes direct and indexed accesses and block copies on executed instructions. It checks that synthetic indexed reads at both boundaries fail the audit. Both buffers were used by compiled Golden code. No observed native instruction accessed them during the shorter combined and restart tests. The test excludes ROM implementation, interrupt execution, unvisited branches and indirect activity by hardware. It cannot establish that reusing this range is safe on a board.

Run `python -B tools/pr03_memory.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <Golden.apk>` using the same local inputs as the normal reference link. The alternate layout is temporary.

**Relocation is a test assumption.** The [checker](check_pr03.py) verifies the complete Settings asset and scans its other non-program regions for direct references into the old allocation. The program test found a single immediate into this range, at the native table getter. It scans for adjacent instruction words and checks the original getter and its caller. These checks cannot exclude computed addresses or references from the ROM. This is insufficient evidence to relocate data on a physical board.

The [A05 registration contract](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/include/CSR101x_A05/gatt.h) requires dedicated memory throughout registration. The [application object](../pr03_start.c) has a 316-word allocation with the 35-word Golden suffix. Of the first 281 words only offsets 72 and 73 are initialized, marking the revision as `GD01`. Before reset the simulator supplies the other 279 words from the verified PR03 input. The [link test](../../tools/pr03_start.py) checks the original revision at byte 130 and the candidate's full 18-byte revision. It compares the remainder of the table byte for byte, then checks the complete table and catalog on startup, on a second lookup and after the update cases. Hardware loading, caching, independent recovery, storage and stack use remain unverified.

The combined link keeps the native game and direct Type 5 discovery. The alternative resolver for a preclassified field remains available in the controller object. The mapped build omits unused raw and message paths at compile time.


#### Reproduce the service records

The [SDK build rules](https://github.com/thristram/Seraph-BLE/blob/79ca76048b086a0c9e35228ddf426e663804cf1c/xIDE/tools/Makefile.common.rules) use GattDBGen. The reviewed generator had SHA-256 `f636940155782b7df2e08a6ca9b46247a3c0a82ac637e4203a64ab7d558aecd2`. It was run in a restricted emulator using only two artificial services followed by [Golden's own declarations](../golden_service.db). Two service declarations and 27 characteristic pairs use the first 56 handles. Splitting the pairs 13/14 or 10/17 gave identical final records. Removing the prefix changed only the value handle references. Removing FLAG_DYNLEN changed both value flags from `0xCC01` to `0xC401`. The [checked tail](../golden_service.inc) contains only Golden words.

Run `python -B tools/golden_service.py --launcher launcher` from the worktree to check all three UUIDs, the generated tail and Android declarations. For an optional independent comparison, run the following with the worktree path set appropriately from an empty scratch directory with a trusted A05 SDK. The generator creates a file called golden.c. Keep it outside the firmware source directory.

```text
python -B <worktree>/tools/golden_service.py --input golden.db
GattDBGen -u -3 golden.db
python -B <worktree>/tools/golden_service.py --compare golden.c golden.h
```

Use the [reference link command](#reference-link-test) with `--stock-apk` and `--mapped-only`. The optional `--controller-object main.o --startup-object startup.o` arguments retain two unbound objects for review at new paths. The startup object requires native callbacks and linker-defined data ranges. Neither object contains PR03 code or an installable update.
