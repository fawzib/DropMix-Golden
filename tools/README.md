# How the offline build works

[Builder.java](../builder/Builder.java) is the build entry point. On both platforms the bundled Java runtime compiles it directly from source. The normal build has no Python dependencies or network steps. See the [Golden screenshot guide](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update) for the player experience.

1. Check the SHA-256 hashes of the original APK and compiler tools. Generate `BuildConfig` with the release tag from [VERSION](../VERSION) and the pinned public certificate fingerprint from the builder. Compile it with the [launcher sources](../launcher/) using Java 8 compatibility and convert the result to `classes2.dex` with D8.
2. Read [layout.tsv](../builder/layout.tsv). Each row gives the source, ZIP compression method, expected SHA-256 or firmware checksum source and path of an APK entry. The builder copies 230 entries from the original APK, applies 146 entries from the compatibility patch, edits four native libraries and adds the compiled launcher. After verifying these inputs, it applies [board.tsv](../builder/board.tsv) to the manifest and both `libil2cpp.so` files and checks their final hashes.
3. Join the three parts of the expansion in memory. Check its SHA-256 and stream it with the [ordered card list](../builder/cards.txt) into an uncompressed `assets/dropmix.pack` entry. The pack contains a big-endian file count followed by the name, byte length, CRC32 and bytes of each file. The completed pack must match the reference SHA-256.
4. Include the [reviewed firmware input](../firmware/custom/README.md#development-apk-input) on the NFC branch and verify all 384 payload entries. A clean checkout needs this local file. The default build also checks the complete APK hash and requires one verified signer matching the original Golden certificate before replacing `output/DropMix-Golden.apk`.

## Reproducing a signed release

Use the source from the [matching release tag](https://github.com/fawzib/DropMix-Golden/releases) to reproduce a signed APK. The default build works offline without a keystore. It writes the same ZIP entries in the same order with fixed timestamps and Android's four-byte alignment field. After the final content file, it replaces the generated ZIP directory with [the end of the signed reference APK](../builder/release-tail.bin). This contains padding, the three v1 signature files, the APK signing block and the original ZIP directory. The [F-Droid reproducible build documentation](https://f-droid.org/docs/Reproducible_Builds/) describes the same principle of verifying an independent rebuild with upstream signatures.

The builder requires the complete file to match [the release SHA-256](../builder/release.sha256) and runs `apksigner verify --verbose --print-certs`. If any bytes change, the release build stops. There is no fallback to a new signing key. The [public certificate](../docs/DropMix-Golden.pem) can identify the signer, but it cannot sign changes.

For modified packages and older self-signed installations, `build.bat --local` or `bash build.sh --local` requires the existing private files in `keys/` and writes `output/DropMix-Golden-local.apk`. Only [new personal forks](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline#personal-builds-and-forks) should use `--init-key`.

## First-launch installer

On the phone, [Prepare.java](../launcher/Prepare.java) reads the bundled pack before starting Unity. The lower-right corner shows the Golden release tag even when offline. Android settings still show the original game's version. [Library.java](../launcher/Library.java) checks the installed library and reuses intact files across compatible updates.

The [first-launch screenshots](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch) show the progress bar and the home screen that opens when setup finishes.

| On screen | What the installer does |
| --- | --- |
| **Checking game files…** | On a verified installation, checks the expansion and compares two directory listings with the expected artwork, audio indexes and song folders. A missing name triggers a file-by-file check before play. |
| **Unpacking game data** | Writes the version 21 expansion to the app’s OBB directory. The progress bar counts bytes read from the entire pack. |
| **Unpacking card art and audio** | Installs 440 art files and 9,497 audio and supporting files in the app’s `CardAssets` directory. Each file, including the expansion, is written to a temporary path and checked for length and CRC32 before being renamed. |
| **DropMix is ready** | Records completion after all 9,938 files and the pack length pass verification. Starts the game automatically. The ready screen can be brief. |
| **Checking duplicate card files** | Compares old copies with the verified library. Only identical files at bundled card paths can be removed. |
| **Setup paused** | Reports the error and offers **Try again**. If another location is available, **Change storage** lets the player explicitly select it. |

Golden 1.2.8 reuses verification from 1.2.7 when the pack hash, card directory and expansion directory match. An app version change alone no longer triggers a full read. A device-only upgrade from 1.2 through 1.2.6 checks each file against the old verification time for that pack. Moving storage, resuming duplicate cleanup or changing the pack still requires full verification.

After a quick launch reaches the home screen, a low-priority worker checks individual files and reads changed contents for CRC32. If it finds a damaged or missing file inside a song folder, it schedules repair for the next launch. Game files stay untouched while Unity is running. Unity also scans the library independently.

To time setup in the preview, enable **About → Logging** and relaunch the app. Run `adb pull /sdcard/Android/data/com.hasbro.dropmix/files/clone.log` and look for `Setup`. A repeat launch can report `Reused verified library` and elapsed milliseconds. The log covers setup, Swaps, board and firmware operations, backups, updates and Java errors. It keeps the existing filename across upgrades. Collect the older `clone.previous.log` if present before switching off. Switching off deletes both files.

Read the older file first. The two files hold at most 10 MB combined. Each line starts with Unix milliseconds. Within each `run`, follow `#` in order and use `+…ms` for elapsed time. Restarting the app or re-enabling logging starts a new run. A `board` number groups a single Bluetooth client, including late callbacks, and `probe` counts center scans within that client. These numbers are local to the app.

For a mode change, match `TX D8` to `RX playback` and the final playback result. A successful Bluetooth write alone does not confirm the setting. For Clone Card, follow the scan, light requests, review, approval, commit request and final result. Only a verified result confirms the data. Unity owns normal gameplay traffic, so the log cannot reconstruct every movement of a physical card.

### Card storage in Golden 1.2.7

[CardStorage.java](../launcher/CardStorage.java) imports Unity’s existing `use_external_storage_for_card_cache` setting. Older versions only recorded on or off. The first migration uses the same first mounted removable volume as the game, then remembers its Android app directory. Keep the intended card inserted for that first launch. A missing, read-only or different card pauses setup until the player retries or chooses another location. If Android reports the same path for two cards, the launcher cannot distinguish them by path alone.

**Settings → Card Content → Use SD Card** sends a request through byte `0x40007` in the scan map on both ARM architectures. **Move & close** records the request. The next launch verifies the destination and recovers missing content from the offline pack before committing the choice to Unity. Allow about 600 MB for a new library, plus any space needed to retain local changes. Setup, gameplay and Swaps previews use that same library. The expansion, mixes, swaps, collection and backup state stay in their original locations.

Cleanup compares each old file against the active copy byte for byte and checks its bundled CRC32. It skips unknown paths and differing copies. Setup preserves a conflicting file at an active card path under `CardAssets.recovered` beside the library before repairing it. Interrupted moves and unfinished cleanup can resume on the next launch. With two complete copies, the first check may take several minutes on a slow card.

[TestStorage.java](TestStorage.java) runs with the installer tests. It uses two temporary directories and the actual APK pack to exercise legacy settings, missing or changed media, interrupted setup and cleanup, preference write failures, upgrades, a return to device storage and preservation of unrelated files. For release testing, also update the previous signed APK in place on a disposable emulator with a portable card. Check the selected path, 440 cached cards, Swaps art and player saves before and after a reboot.

## Header and update checks

Golden 1.2.3 introduced [Swaps and Update in the header](../docs/screenshots/swaps-button.png). Starting with 1.2.4, [Golden.java](../launcher/Golden.java) shows both controls only on the home screen. Swaps keeps its enabled count and Update appears to its left when available. Both positions scale with the centered game area and leave room for the board battery indicator beside Help.

Golden 1.2.5 adds [**About**](../docs/screenshots/about.png) at the far left of the same home bar. [About.java](../launcher/About.java) draws the page offline and opens links through Android only when tapped. Its version label and release notes URL use the same `BuildConfig.RELEASE_TAG` as setup and the updater. Set [VERSION](../VERSION) once per release. Android’s package version still identifies the original game.

[The ARM patches](board.py) publish a visibility flag at offset `0x40004` in the private scan map, immediately after the two card tables. At the end of each `MenuController.Update`, Unity checks that the splash has finished, the main menu is current and its top bar is active. A popup, board search or board firmware prompt hides the controls. Android reads the flag while the game is in the foreground and hides the entire row, including its touch targets, when the flag clears.

[Updater.java](../launcher/Updater.java) waits for Unity to hide its splash screen. Five seconds later it makes one background check per game launch. Resuming the game and returning from Android settings reuse the same check. An offline launch, a timeout, an incomplete release, a different signing certificate or a version that is already current produces no update UI. Setup, the card library and gameplay still work offline.

[Release.java](../launcher/Release.java) compares the numeric Golden tag with [GitHub's latest stable release](https://api.github.com/repos/fawzib/DropMix-Golden/releases/latest). It requires an uploaded `DropMix-Golden.apk` with a matching versioned URL, size and SHA-256 digest. Tapping the icon shows the version and download size. **Later** leaves the icon available and reuses those details.

Only **Update** in the dialog starts a download. The app checks the file size, digest, package ID and single original signer in private storage. On Android 8 and later the player may need to allow installs from DropMix. The app stages the verified file in an Android install session and asks for confirmation. It discards incomplete files and never uninstalls the existing app. Allow room for both the download and the staged copy.

## Offline collection and player backups

Golden 1.2.6 adds local card collection and portable backups. Both features work offline.

Connect the board and scan physical cards during play or in **Cards → Add to Collection**. Open **Cards → Collection** to check the original playlist counters. Each printed card counts once. Scanning with a swap enabled adds the printed card. Browsing, previewing and loading a mix do not register cards. The original **420** counter covers the standard sets. The backup includes collected special cards as well.

On the home screen, tap **ⓘ → Backup & restore → Back up**. Choose a location outside the app in Android’s file picker. Keep the resulting `.dmgb` file before clearing storage, uninstalling or moving to another phone. It contains the saved mix library, local collection and saved swaps, including disabled pairs and set swaps. It excludes card assets, exported videos, badges, account details and device settings.

To restore, choose **Restore**, pick a trusted backup, review its contents and tap **Restore & close**. Reopen DropMix. This replaces all three categories, including any that were empty in the backup. **Undo last restore** recovers the previous local data using the same confirmation and restart. That recovery copy stays in app storage and is lost on uninstall. Neither operation contacts Google Play or retrieves an old online collection.

### Implementation and checks

- [collection.py](collection.py) reads the Bluetooth reader’s final tag list before swap translation on ARM64 and ARMv7. Only catalog CTIs can move from available to owned. In the private `scan.map`, ownership starts at `0x40008`. The two preceding flags at `0x40005` and `0x40006` request a collection reload and a view refresh. Unity rebuilds its collection from those entries without storing tag serial numbers. The launcher resets transient state on startup and keeps the ownership bytes.
- [Backups.java](../launcher/Backups.java) uses Android’s document picker. [SaveBackup.java](../launcher/SaveBackup.java) checks the format, version, lengths, catalog, swap rules and SHA-256 checksum before confirmation. It preserves Unity’s `snapshots.dat` byte for byte, up to 16 MiB. A checksum detects corruption but cannot establish who created a file. The app stages the restore privately and applies it during setup before Unity reads any saves.
- Run the [hardware-free tests](#hardware-free-tests) against the APK you built. For a board check, enable a swap, scan its first card twice and confirm that only the printed card appears. Scan a stack and reopen the game. Back up the result with a named mix and disabled swap, make changes, restore and check all three after reopening. Repeat with **Undo last restore**.

## Live card swaps

Golden 1.2 uses [Golden.java](../launcher/Golden.java) to add the [Swaps menu](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps) to the game window. [Swaps.java](../launcher/Swaps.java) reads all 440 original catalog entries. Pairs and on/off settings live in app preferences. The APK contains no preset pairs.

The Swaps dialog writes 1 at `0x50088` in `scan.map`. Clone Card writes 2. Closing the last dialog restores 0. On both ARM builds the game sees an empty A3 summary while Swaps is open. The collection hook drops a delayed placement and passes removals. Only Clone Card takes over normal slot lighting. Its writer alternates blue levels with empty probes using the existing GATT queue. The board connection, firmware transfer and gameplay mode stay live.

For a hardware check, move one original between slots in Swaps, open Clone Card on an empty board and check both lights on slot 3. Leave without approving a write. Close Swaps and confirm normal playback and removal on every slot. Repeat in both modes.

### Card art and set matching

The card preview joins each printed card to its source by Source CID. The printed card supplies the set, number, part and scoring power. The source supplies the artwork, artist, illustrator, instruments, tempo, bars, key, mode, genre and year. Wild cards list distinct instruments. Missing values stay hidden. Baffler omits the set total because its 16 cards have nonconsecutive printed numbers through #20.

The browser groups cards by Series Icon and sorts each set by Series Index. The source table in `level0.split4` maps Source CID to the matching Image field, including FX cards and alternate names. [CardArt.java](../launcher/CardArt.java) reads the first and last LZ4 blocks of the installed UnityFS texture to locate its 256×256 ETC1 mip. The 30 original set symbols come from the corresponding `i_<series>` textures in Golden's shared assets. Android decodes thumbnails on a background thread and caches up to 48 of them. The tests compare every mip with UnityPy and check the ID, set number and power search filters against each catalog entry. No extra image pack or network connection is required.

Set swaps use the first *N* cards in printed order from each set, where *N* is the smaller set’s size. The comparison lists each remaining card as **Unpaired** in its own set’s column, even with **Show differences** checked. These cards can have separate swaps. An active swap using any paired card blocks the entire set. **Save as off** stores the group until the player turns off all conflicting swaps and enables it.

Each entry has a stable ID built from the two card IDs in ascending order and a flag for set swaps. Sets use their first printed cards before matching. Preferences and backups still store the first **matched** pair, in the original direction. Restore checks each enabled entry against the active cards and rejects duplicates in either direction. Older builds reject backups containing overlapping entries.

**Compatible only** limits the second pick to cards that would show no color or power warning. It excludes the first card, keeps search and set filters, and allows FX cards of different powers. Active cards remain selectable.

Golden matches exact parts and powers first, keeps FX together where possible, then matches by power, by part and finally by printed order. A surplus FX card can pair with a regular card. The preview flags those changes. Tests check all 870 directions across 30 sets, including the maximum possible number of equal powers for each combination, skipped cards, conflicts and persistence. The `@` prefix identifies a set in the existing preferences format and `!` marks a disabled swap.

In the [Highness and Dapper example](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps), **Show differences** shows the two color changes. FX pairs stay together and use the replacement power without a warning. Of the 378 combinations of two standard 15-card sets, 133 match all 15 powers, 219 have one unavoidable FX power difference and 26 have two. All non-FX powers match in those combinations.

### Card Information artwork

The board and the **Card Information** panel load pictures separately. A card can pass the cache check and still return an empty texture. Both views now use the same built-in picture when that happens.

The ARM64 and ARMv7 edits in [board.py](board.py) keep the full image whenever it loads. On failure, the panel asks `CardThumbnails.GetThumbnail` for the card ID already selected by the game. Applying the swap a second time would show the printed card. The panel uses the plain UI material for the preview and marks the shared texture so closing the popup won't release it. The generic placeholder appears only if both images are unavailable.

[test_cards.py](test_cards.py) exercises the full image, a missing image, both images missing and a successful reload on each architecture. We tested the [*Scream & Shout* swap](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#card-information) in an Android emulator. When a temporary test harness simulated a scan of `S01 C004` and a failed image request, the panel displayed `mvp7_lead_thumb` for the replacement card `S02 C018`. The test harness stays out of the APK.

For a separate check, we temporarily moved the full image for *Call Me Maybe* out of the card folder on the emulator after startup. The game logged a failed bundle load for both the board and the popup. The popup displayed `callmemaybe_bass_thumb` for the unswapped card. After we restored the file and reopened the popup, the full picture returned.

### How a scan gets its power

The game scores the resolved card’s **Power**. Changing only the source or its **Test Power** can change the song and leave the original score. A separate issue affected an early development build. Its GUID lookup returned the new song, but the Bluetooth reader also supplies a card type identifier (CTI) directly. Those scans bypassed the swap and played the original song.

Golden 1.2 keeps the raw CTI and GUID in the Bluetooth stack so adding and removing physical cards still works. On ARM64 and ARMv7, `CardDatabase.CTIToCardId` translates the CTI once, at the lookup shared by board and GUID scans. The game then resolves the replacement’s original artwork, audio and scoring record. Both reverse lookups use the same two-way table so a card ID converted to a CTI and back keeps its identity. Values outside the 16-bit map pass through unchanged.

During startup the app creates a private shared file. The game maps it when loading the catalog and writes `G` at byte 0 to enable Swaps. [The ARM patches](board.py) set byte 1 after `SplashScreenComplete` calls `SetActive(false)`. Only this second signal starts the update timer. Saving a change fills an inactive table of 65,536 unsigned 16-bit entries and switches the selector at offset 2. Each lookup reads one table. Zero entries and missing mappings pass through unchanged. Lifting and replacing a card triggers a new scan.

### Offline card audio

The swap changes the card ID. The game looks up that card’s cache entry separately, so the right art can appear while the audio is waiting for a download. One missing `.arktoc` file was enough to reproduce this in the previous installer. That installer checked just one audio index on subsequent launches.

Golden now uses the game's offline behavior for the automatic card metadata check and for entries marked as locally available with an update pending. The two changes in [board.py](board.py) apply to ARM64 and ARMv7. The normal cache scan still runs. `GameAudio.GetMusicPath` still resolves songs in `CardAssets/card_audio`. An absent entry still fails the playback check.

An Android 17 emulator test used a temporary input harness to pass simulated board tags through `CardSlots.SetSlotStack`. With one saved swap, removing `ScreamAndShout_LEAD.arktoc` on that emulator made the previous build report 439 of 440 cards. Scanning `S01 C004` selected `S02 C018` and tried to cache it without starting audio. The updated installer restored one file offline and the game found all 440 cards. The audio engine reported successful start callbacks and active playback for both directions of the swap. This checks the engine’s state, without testing speakers or a physical board. The input harness is excluded from the APK.

### Firmware in Swaps

On the NFC branch, open **Swaps → Firmware** with the board nearby. Teal and a check mark identify the bundled version matching the board's Bluetooth report. Amber indicates a newer version in the same series. **Reflash custom** and **Reflash stock** let you select either bundled image. A newer revision shows **Update**. Reinstalling or returning to an older version requires **Continue** and then **Confirm**. Keep the board powered and the app open. Press the DropMix button once if the screen prompts you.

Keep **Firmware** open while it searches or retries a connection. If it detects the board but keeps searching, move your device closer. The game waits for a strong enough signal. During the switch to the loader and the return to the game, the app resumes an idle scan after cooldown and waits for the same board.

If the connection fails before the first firmware packet, the app reconnects and reads the board's version. If the transfer starts and then stops, the app retries the same image once from the beginning on the same board. A second interruption stops the retry. Keep the Firmware screen open for the result. Restarting the app clears the selection. Stock always requires an explicit choice and confirmation. Recovery from a damaged installation remains unverified on hardware.

[Golden](../launcher/Golden.java) shares status and requests with [the Unity bridge](firmware_menu.c) through the private scan map. The game retains its connection, image parser, settings merge, transfer callbacks and reconnect behavior. After the same board reconnects, Golden highlights the freshly read version if it matches the selection. **Transfer complete** also requires the final control reply. Without that reply, **Version confirmed** explains whether the version changed. When both builds report DG01, the version alone can’t establish which build is running.

To update Custom, change [firmware/custom/VERSION](../firmware/custom/VERSION) and follow the [offline rebuild](../firmware/custom/README.md#rebuild-offline). The builder verifies the versioned filename and image bytes against the generated `firmware.sha256`. It packages both as `assets/firmware/custom.img` and `assets/firmware/custom.sha256`. The app checks the image against that file before displaying its revision. The bridge currently expects 305,427 bytes, 1,909 blocks and a four-character DG label. Review any size or format change before packaging. Keep generated firmware outside Git.

Run `python -B tools/test_updates.py -v` and `uv run --with unicorn==2.1.4 python -B tools/test_firmware_menu.py -v` from the repository root. The latter runs both ARM builds and the ARM64 custom transfer with simulated responses. To regenerate [board.tsv](../builder/board.tsv) after changing the bridge, run `uv run --with ziglang==0.13.0 --with keystone-engine==0.9.2 --with pyelftools python -B tools/board.py`. Review the native and DEX hashes before updating their checks. Release signatures and public references stay separate.

### Stock PR03 board firmware

In the NFC worktree, [build the factory application from C](../firmware/stock_c/README.md) with `uv run --offline firmware/build.py Standalone`. Add `-CheckOnly` for verification without writing an image. The [full comparison](../firmware/probe/XAP.md#rebuilding-the-stock-application) uses a reference image only when requested. This workflow leaves the APK, the board and the GD01 experiment unchanged.

### Experimental sticker writer

On the NFC development branch, **Swaps → long-press a card → Clone Card** controls the [experimental board writer](../firmware/WRITER.md) over Bluetooth. Only the [board controller](../firmware/README.md) accesses tags. The [tag guide](../firmware/TAGS.md) distinguishes mapped NFC-V, compact stickers and the board-only ILT-M User bank. Only the simulation exercises the board controller. The released APK has no sticker writer. Keep the board on stock firmware until the target hardware, a supported update process and recovery are verified.

The mapped XAP reference link reports the [permanent storage budget](../firmware/probe/XAP.md#permanent-storage-budget) separately from RAM. Add `--optimize-storage` to the `tools/xap_objects.py` command with `--mapped-only`, `--reference` and `--stock-apk` to compare the smaller compiler configuration. Neither configuration fits the contiguous EEPROM model.

Use the [Android preflight test](../firmware/probe/PR03.md#android-checks-after-confirmation) to check both stock updater fields with and without Golden. Run the [former timer storage test](../firmware/probe/XAP.md#optional-test-of-former-timer-storage) separately to inspect the experimental 60-word layout. Both tests operate offline.

To compare slot colors with both Android implementations, run `uv run --with unicorn==2.1.4 python -B tools/test_board_lights.py <original.apk> <Golden.apk>` with local files. This checks the ARM64 setter and generated bytes without using Bluetooth. The XAP test separately checks the [compiled light output and recovery guard](../firmware/STARTUP.md#direct-game-lights-and-writer-isolation). Physical illumination remains unverified.

To exercise the [active five-antenna survey](../firmware/probe/XAP.md#active-survey-link), use `--check-survey` together with `--mapped-only --optimize-storage --check-packing` on the local XAP reference build with the Settings APK. This replaces the supplied sticker inventory with simulated radio signals for the [register tests](pr03_survey.py). The board permission decision and RF calibration are still test inputs. The command creates no firmware update.

The [XAP build](../firmware/probe/XAP.md#service-and-timer-placement) can also replay the [compiled recovery callbacks](../firmware/STARTUP.md#compiled-pr03-startup-and-recovery) in the PR03 memory layout. Use the mapped Type 5 profile with a verified local Settings APK. Run `python -B tools/golden_service.py --launcher launcher` to compare the SDK-generated Golden service records with the Android UUIDs. The replay checks the 56 stock handles in both startup modes, [native connection and switch routing](../firmware/STARTUP.md#game-connection-and-idle-timer), all 440 card selections across five slots, [recovery timers and reconnection](../firmware/STARTUP.md#timeout-and-reconnection-during-recovery) and the update handoff up to the reset request. With the synthetic replay inputs it also checks [writing and rediscovery](../firmware/STARTUP.md#compiled-writer-and-fresh-game) using [the compiled timer replay](pr03_writer.py). The [native slot check](../firmware/STARTUP.md#native-slot-and-reader-fault) also tests all five fault exits. The [register replay](pr03_radio.py) runs in the combined check. It compares 11,559 register operations against the C trace after adjusting 32 expected drive reads for the idle writer field, checks 1,224 antenna transfers and 3,335 protocol reads, then tests a replacement, six tuning faults and eight partial protocol changes. Regenerate the synthetic reader trace with the current C model before using `--replay-inputs`. Run `python -B tools/pr03_lights.py <local-Golden.apk>` separately for the [stock output mapping](../firmware/probe/PR03.md#shared-status-transfers) and stall tests. The full catalog check runs 2,200 five-slot scans and compares the A3, A4 and A5 results to the fixtures. The two optional object outputs are for offline development only. Run `python -B tools/pr03_timing.py <compiler> --binutils <binutils> --reference <SDK-tools> --stock-apk <local-Golden.apk>` for [deadline and disconnect handling](../firmware/STARTUP.md#deadlines-during-modem-readback). For the [Android writer to XAP test](../firmware/WRITER.md#android-client-to-compiled-controller), run `tools/pr03_android.py` with the same compiler arguments and add `--jdk-bin <JDK-bin>`. Add `--also-packed` to repeat the Java sessions through the [resident callbacks](../firmware/STARTUP.md#registered-recovery-and-bluetooth-callbacks). For the [packed controller test](../firmware/probe/XAP.md#resident-callback-link), pass `--mapped-only --optimize-storage --check-packing` to `tools/xap_objects.py` with the reference tree and local APK. Use `tools/pr03_routes.py` with the same compiler arguments to check [all five writer antennas](../firmware/STARTUP.md#writer-antenna-selection). Run `tools/pr03_irq.py` with those arguments for [event registration and late replies](../firmware/probe/PR03.md#reference-interrupt-and-callback) against the local A05 reference ROM. Use `tools/pr03_hold.py` with those arguments to check the [button level during a reconnect](../firmware/STARTUP.md#button-level-during-a-reconnect). Run [the restart check](../firmware/STARTUP.md#re-entry-after-an-interrupted-request) with `pr03_reboot.py` to replay button and diagnostic startup after stalled transfers. Use `tools/pr03_interrupt.py` with the same compiler arguments for [re-entry during a sticker write](../firmware/STARTUP.md#interrupted-sticker-writes). Run `python -B tools/pr03_selection.py <local-Golden.apk>` for the [stock selection decisions](../firmware/probe/PR03.md#stock-selection-and-storage) with simulated storage. The [stack check](../firmware/STARTUP.md#observed-xap-stack-use) measures the deepest modeled calls separately with `pr03_stack.py`.

The [engineering log](../firmware/ENGINEERING.md) tracks hardware trials and [PR03 recovery](../firmware/probe/PR03.md). Run `python -B tools/check_firmware.py --host` with uv for the [startup and stack checks](../firmware/STARTUP.md). The [read-only board check](../firmware/probe/README.md#five-slot-board-report) and [board writer](../firmware/WRITER.md) use a service absent on PR03. The sticker tests cover 440 printed IDs over a simulated CSR connection.

The [game report tests](../firmware/GAME.md#offline-reproduction) generate native slot summaries and ordered lists from the simulated reader. Set `GOLDEN_GAME_APK` to the local Golden 1.3.1 APK to include the ARM64 checks against original 1.9.0 and Golden with UnityPy and Unicorn installed. This also checks [loader discovery from idle](../firmware/probe/PR03.md#discovery-from-idle) and the [reconnect after Settings](../firmware/probe/PR03.md#loader-reconnect-after-settings). The tests use temporary data and never start Bluetooth or play sound.

### Hardware-free tests

After [building the APK](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline), run the card and Unity tests from the repository root with [uv](https://docs.astral.sh/uv/).

```sh
uv run --with UnityPy --with unicorn python -m unittest discover -s tools -p "test_*.py" -v
```

The card tests read `output/DropMix-Golden.apk` by default. Set `GOLDEN_APK` to test another copy. [TestSwaps.java](TestSwaps.java) generates the same live tables used by the menu. It exercises filtering, overlapping alternatives, toggling, reloading, removal, reset and 220 simultaneous pairs.

Run `python tools/test_updates.py` to check the launcher layout without an emulator. [TestLayout.java](TestLayout.java) checks the card grid, scrollbar threshold, title space and control sizing at phone and tablet densities.

For a visual check, open **Swaps → Cards** in landscape with all 440 cards showing. Scroll several screens and pause while the artwork loads. The same row should stay in place. Drag the scrollbar to the bottom and select **Promo #4**. Search for `S01C003` and check that the scrollbar disappears. Clear the search and check that the scrollbar returns. Resize the window and check that the selection stays visible. Try a long title, compare two cards, then check the set picker, differences and Saved controls.

To check conflicts, select Sweets #4 and limit the grid to Sweets. **Compatible only** should leave just #5. Turn the filter off and swap #4 with #3. Choose Sweets and Baffler in **Swap sets** and tap **Save as off**. The set should show **1 conflict** even though the pair uses two cards. Check that the details list both printed IDs and the set comparison blocks activation. Turn off the pair and enable the set. Repeat after restarting and after restoring a backup.

In **Cards → All sets** and **Swap sets**, check that each tile shows only its set symbol, such as the Highness crown or The Blade axe. In **Swap sets**, test the following with Android’s Back button and edge gesture.

1. Scroll down, tap a set and tap it again. The check mark should disappear and **Choose the first set** should return. Repeat with the on-screen **Back** button. The grid should keep its position.
2. Choose **Special → Baffler → Promo**. After the four pairs, check for 12 **Unpaired** cards on the left, each with no arrow and an empty right column. Use Android Back to return to **Special** with Baffler checked. Pick Promo again and confirm **Change sets** gives the same result.
3. Use Back once to clear Baffler and again to return to the screen that opened the picker. Repeat from **Cards**, **Saved** and an open comparison. Check that no swaps changed.
4. Choose Promo first, then Baffler. The same 12 cards should appear on the right. Check **Show differences**, tap an unpaired card to preview it and confirm the button still says **Swap all 4 pairs**.
5. Pair Baffler with a standard set and check that only Baffler #20 is **Unpaired**. Save the swap and check that **Saved** and the removal prompt show 15 pairs. Reopen the comparison, check the last row and confirm Back returns directly to **Saved**.

To exercise [TestUpdates.java](TestUpdates.java), put `adb` on the path and set `GOLDEN_TEST_SERIAL` to a running disposable Android emulator such as `emulator-5592`. Run `python tools/test_updates.py` from the repository root. The test loads a temporary DEX file without installing an APK. It checks the five-second delay, one check per launch, release parsing, download verification, cancellation and reopening after **Later**. It uses local fixtures and leaves the installed game alone.

[test_cards.py](test_cards.py) exercises forward and reverse lookups on both ARM architectures. On ARM64, it runs both Bluetooth tag constructors with simulated input. It checks live card selection in `CardSlots.SetSlotStack`, the audio key read by `GameAudio.AddToMix` and the power used for scoring. All 440 cards run with swaps disabled and again with every card paired. The suite also checks Sweets in individual and set swaps. Separate tests exercise the cache decision and `GameAudio.GetMusicPath`, validate all 440 audio indexes and the file references in song and instrument definitions, and check that missing entries remain unavailable. [TestLibrary.java](TestLibrary.java) unpacks the APK into a temporary folder and tests upgrades, repairs and repeat launches. The automated suite uses no physical board and does not listen to audio.

### Physical board check

Follow the [board test](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing#test-a-swap-in-freestyle) to repeat the `bass` case from [TestSwaps.java](TestSwaps.java) in the game. Both cards share one switch in [Saved](https://github.com/fawzib/DropMix-Golden/wiki/Saved-swaps). They have the same color and different powers, so the same slot can exercise both directions of the swap.

| Physical card | Raw CTI | Expected audio key and power with swap Off | Expected audio key and power with swap On |
| --- | ---: | --- | --- |
| Sweets #13 · `S01 C013` | 64664 | `CallMeMaybe_BASS` · 3 | `Scenario_BASS` · 2 |
| Highness #12 · `S01 C027` | 21376 | `Scenario_BASS` · 2 | `CallMeMaybe_BASS` · 3 |

The raw CTI stays the same for each physical card. Check the artwork in the game and listen to the bass track after each fresh scan. The preview in **Saved** describes the mapping even when it is switched off. A correct preview alone cannot confirm that a Bluetooth scan reached the mixer.

## Compatibility patch

Golden patches the [preserved DropMix 1.9.0 debug APK](../input/README.md) directly. The original Unity project is unavailable. The app keeps its package ID `com.hasbro.dropmix`, version code 21, minimum SDK 21 and target SDK 28.

[patches.py](patches.py) records how the reference APK was prepared. The offline builder reads the rebuilt manifest, primary DEX, Android resource table, 72 compiled Android resources and 71 Unity data segments from [patch.zip](../builder/patch.zip). It edits the original native libraries in [`Builder.patchNative`](../builder/Builder.java). Each edit requires the expected instruction bytes at the specified offset. The builder checks the compatibility patch against [layout.tsv](../builder/layout.tsv) before applying the board edits. It verifies all final payload hashes again after signing.

### DropMix-specific changes

- **Google Play Games prompts.** Startup, Cards and Collection can all call `NetRequestManager.Authenticate`. The [sign-in fix](patches.py#L174-L183) replaces one branch in `PlayGamesClientFactory.GetPlatformPlayGamesClient` with a NOP in each `libil2cpp.so` (ARM64 at `0x151C8E4`, ARMv7 at `0x12AC208`). The plugin then uses its built-in `DummyClient`. It calls back with `false`, so the game can finish each attempt signed out without opening the profile picker. This disables Play Games sign-in throughout Golden.
- **Missing menu text.** The [font conversion](patches.py#L186-L229) rewrites nine TextMesh Pro atlases in `sharedassets0.assets`. Each Alpha8 pixel becomes a white RGBA32 pixel with the original alpha value. The conversion reloads the result, checks every alpha value and verifies that all other Unity objects in the file are byte-for-byte unchanged.
- **FMOD error 41.** At startup, the ARM64 build of `libfmod.so` tests bit 4 for SIMD support, as on ARMv7. Its ARM64 feature detector reports Advanced SIMD (ASIMD) in bit 1. [Golden changes the bit tested](patches.py#L167-L172) and keeps the conditional branch. The audio engine still checks CPU support before starting.
- **Permission prompts.** The [manifest changes](patches.py#L16-L50) remove `GET_ACCOUNTS`, `READ_PHONE_STATE`, `READ_EXTERNAL_STORAGE` and `WRITE_EXTERNAL_STORAGE`. Unity asks for dangerous permissions automatically, including ones Android adds implicitly. [Golden skips background location](patches.py#L128-L143) in that loop and retains foreground location for Bluetooth board discovery.
- **Native libraries.** The manifest sets `extractNativeLibs="true"` and `pageSizeCompat="enabled"`. The ARM64 versions of `libmain.so` and `libunity.so` still have 4 KB ELF load alignment. [Android’s compatibility mode](https://developer.android.com/guide/practices/page-sizes#16kb-backcompat) is a fallback. The [Android 16 and 17 emulator tests](https://github.com/fawzib/DropMix-Golden/wiki/Android-compatibility#android-16-and-17) used 4 KB pages.

### Unity service callbacks

[SamuelZoladz contributed the fix in PlayLink Patch PR #1](https://github.com/SulidSanke/PlayLink_Patch/pull/1). Golden uses the [upstream callback code](https://github.com/SulidSanke/PlayLink_Patch/blob/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1/patch_android.py#L58-L114) unchanged in [`JNIBridge$a.invoke`](patches.py#L53-L127). When Android delivers a three-argument `ServiceConnection.onServiceConnected`, the code calls the two-argument overload that Unity recognizes. Other callbacks follow the existing path.

### ARM64 address table

The Android 17 startup trace showed Unity logging “16GB of memory” while loading the card information panel. The failure depends on the distribution of virtual addresses. Each of four allocators tracks live pointers in a table keyed by their upper 32 bits. Five different keys can fill the original table even if the game has allocated very little RAM.

Golden 1.0 adapted [SulidSanke’s branch workaround](https://github.com/SulidSanke/PlayLink_Patch/blob/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1/patch_unity_highmem.py#L60-L87). In DropMix the branches at `0x16DAE8` and `0x16DD8C` run only **after** finding a free entry. A full table takes a separate branch at `0x16DAD4` or `0x16DD78`. After logging the error, the original code uses index −1. In the recorded insertion failure it read a byte count as a pointer and crashed at `0x16DB70`.

The [ARM64 patch](../builder/unity-arm64.tsv) replaces that workaround. It appends a 256-byte table to each allocator, leaves the lock at offset `0x88` and updates initialization, lookup, insertion and removal together. Normal startup uses `0x34E0` of the original `0x3AF8` bytes in Unity’s fixed pool. The original bounds checks remain in place.

Unity sends addresses below 4 GiB directly to slot zero. Reserving that slot prevents an allocation with the same low bits at a higher address from matching it. The other 15 entries can be reused as regions empty. **The limit is still finite.** If all 15 high entries are live and another is needed, the game logs the fatal error and stops before accessing memory outside the table.

Run `python tools/test_unity.py -v` from the repository root with Python 3.11+ and Unicorn 2 installed. The optional tests execute the ARM64 instructions with simulated system calls. They reproduce the original crash, check the startup pool, exercise overlapping low address bits and slot reuse, and check the exhaustion guard. The normal offline build requires neither Python nor Unicorn.

## Maintaining the reference

The following steps are only for developers changing the compatibility patch. The end-user scripts already include the reviewed patch.

- The reference was decoded and rebuilt with [Apktool 3.0.3](https://apktool.org/). The functions in [patches.py](patches.py) update the decoded manifest, smali, native libraries and font textures. Pass the decoded APK’s `lib/` directory to `patch_native` so it can update both ARM architectures. [UnityPy](https://github.com/K0lb3/UnityPy) was used to read and rewrite the Unity textures.
- To export the base compatibility patch from a reviewed reference APK **before applying the board edits**, run `python tools/make_patch.py path/to/reviewed.apk` with Python 3.11+ from the repository root. This regenerates the patch, layout and card list locally. Review the diff before committing. Never commit the reference APK or private keys.
- To regenerate the manifest and native edits after reviewing [board.py](board.py), use the [Firmware in Swaps build command](#firmware-in-swaps). Review the changed offsets and hashes in [board.tsv](../builder/board.tsv). The end-user builder reads this file directly.
- Before building a new release, set [VERSION](../VERSION) to the planned GitHub tag (`X.Y` or `X.Y.Z`). Changes to this file or any launcher source require reviewing the compiled `classes2.dex` and updating its reference hash in [layout.tsv](../builder/layout.tsv).
- To check sign-in behavior, launch with Google Play services enabled, open Collection, return to the main menu and repeat. Confirm that the collection loads each time, with no profile picker or stuck sign-in screen. Repeat after reopening the app.

### Release signing

The default offline build reproduces the existing release. To sign a **new** APK, the repository owner runs [Sign release APK](../.github/workflows/sign.yml). Only the signing step receives the protected environment secrets. Ordinary pushes, pull requests and the publishing job have no access to them.

[Offline builds](../.github/workflows/check.yml) runs on Windows and Linux. Development pushes and pull requests use `--release-input` to verify every packaged file, then discard the temporary output. This lets you check the app before the new signature exists. A branch push that changes either `builder/release-tail.bin` or `builder/release.sha256`, a tag push or a manual run must reproduce the exact signed APK and verify its certificate. Run the workflow manually with the draft ID blank to check a signed build without publishing.

1. Review the app changes, the expected payload hashes and the signing workflow on `main`. Open [Actions → Sign release APK](https://github.com/fawzib/DropMix-Golden/actions/workflows/sign.yml) and choose **Run workflow** on `main`. For a test without any downloadable files, select **Test signing and the offline rebuild without uploading any files**.
2. Signing starts automatically when the owner dispatches the workflow on `main`. Only the owner can rerun it. The job builds offline in a container, checks the keystore against the original certificate, signs the APK, verifies its signer and compares it byte for byte with an independent rebuild. It cannot publish a release.
3. Download the signed artifact within seven days. Extract it outside the checkout. Copy its `output/DropMix-Golden.apk` to a new `output/<version>/` folder. Copy `builder/release-tail.bin` and `builder/release.sha256` to the same paths in the reviewed checkout. Run the default build and `python tools/export_release.py --verify output/<version>/DropMix-Golden.apk` with Python 3.11+. Compare the APK checksum with the workflow summary and update the README.
4. Install the previous GitHub APK on an emulator, create test data, then run `adb install -r output/<version>/DropMix-Golden.apk`. Verify that the original installation time and data survive the update.
5. Commit the public release metadata and documentation. Push the lightweight tag from [VERSION](../VERSION) on the release commit at the tip of `main`. Upload only the verified versioned APK to a stable GitHub draft for this tag. Publishing rejects a draft whose tag differs from the version shown during setup.
6. Run **Actions → Offline builds → Run workflow** on `main` with the numeric draft ID from the GitHub API. Both systems must reproduce the signed APK. The publishing job checks the tag, asset name and GitHub SHA-256 before publishing the draft. Leave the ID blank to run checks only. Pushes and pull requests never publish a release.
7. Once the release is public, update the [wiki verification table](https://github.com/fawzib/DropMix-Golden/wiki/Verify-the-APK#check-the-file) with the published APK digest and review the version-specific guides.

#### Recovery and offline signing

Keep an independently recoverable encrypted backup of the original private key with its password stored separately. The `release-signing` environment holds a PKCS#12 copy under `GOLDEN_KEYSTORE_B64` and its own password under `GOLDEN_KEYSTORE_PASSWORD`. Restrict it to the `main` branch and keep administrator bypass disabled. With no separate environment review, anyone who can change workflows on `main` could add a job that uses those secrets. Limit write access accordingly. Keep backups and secret values out of the checkout.

If Actions is unavailable, run `build.bat --release-input` or `bash build.sh --release-input`, then privately sign `output/DropMix-Golden.unsigned` with the original release key. Run `python tools/export_release.py output/<version>/DropMix-Golden.apk` to generate the public reference files. Continue with the default build and verification in step 3. Stop if the original key is unavailable.
