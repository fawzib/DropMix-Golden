# How the offline build works

[Builder.java](../builder/Builder.java) is the build entry point. On both platforms the bundled Java runtime compiles it directly from source. The normal build has no Python dependencies or network steps.

1. Check the SHA-256 hashes of the original APK and compiler tools. Compile [Prepare.java](../launcher/Prepare.java) with Java 8 compatibility and convert it to `classes2.dex` with D8.
2. Read [layout.tsv](../builder/layout.tsv). Each row gives the source, ZIP compression method, expected SHA-256 and path of an APK entry. The builder copies 230 entries from the original APK, applies 146 entries from the compatibility patch, edits four native libraries and adds the newly compiled installer.
3. Join the three parts of the expansion in memory. Check its SHA-256 and stream it with the [ordered card list](../builder/cards.txt) into an uncompressed `assets/dropmix.pack` entry. The pack contains a big-endian file count followed by the name, byte length, CRC32 and bytes of each file. The completed pack must match the reference SHA-256.
4. Use the release's public signature metadata for the default build or sign a personal build with `--local`. Verify the Android signatures and SHA-256 of all 382 payload entries before replacing `output/DropMix-Golden.apk`.

## Reproducing a signed release

The default build works offline without a keystore. It writes the same ZIP entries in the same order with fixed timestamps and Android's four-byte alignment field. After the final content file, it replaces the generated ZIP directory with [the public end of the released APK](../builder/release-tail.bin). This contains padding, the three v1 signature files, the APK signing block and the original ZIP directory. The [F-Droid reproducible build documentation](https://f-droid.org/docs/Reproducible_Builds/) describes the same principle of verifying an independent rebuild with upstream signatures.

The builder requires the complete file to match [the release SHA-256](../builder/release.sha256) and runs `apksigner verify --verbose --print-certs`. If any bytes change, the release build stops. There is no fallback to a new signing key. The [public certificate](../docs/DropMix-Golden.pem) can identify the signer, but it cannot sign changes.

For modified packages and older self-signed installations, use `build.bat --local` or `bash build.sh --local`. This retains the original local signing workflow with private files in `keys/`. A new key is created only if both files are missing.

## Compatibility patch

Golden patches the [preserved DropMix 1.9.0 debug APK](../input/README.md) directly. The original Unity project is unavailable. The app keeps its package ID `com.hasbro.dropmix`, version code 21, minimum SDK 21 and target SDK 28.

[patches.py](patches.py) records how the reference APK was prepared. The offline builder reads the rebuilt manifest, primary DEX, Android resource table, 72 compiled Android resources and 71 Unity data segments from [patch.zip](../builder/patch.zip). It edits the original native libraries in [`Builder.patchNative`](../builder/Builder.java#L91-L111). Each edit requires the expected instruction bytes at the specified offset. The builder checks the resulting files against [layout.tsv](../builder/layout.tsv) before and after signing.

### DropMix-specific changes

- **Google Play Games prompts.** Startup, Cards and Collection can all call `NetRequestManager.Authenticate`. The [sign-in fix](patches.py#L174-L183) replaces one branch in `PlayGamesClientFactory.GetPlatformPlayGamesClient` with a NOP in each `libil2cpp.so` (ARM64 at `0x151C8E4`, ARMv7 at `0x12AC208`). The plugin then uses its built-in `DummyClient`. It calls back with `false`, so the game can finish each attempt signed out without opening the profile picker. This disables Play Games sign-in throughout Golden.
- **Missing menu text.** The [font conversion](patches.py#L186-L229) rewrites nine TextMesh Pro atlases in `sharedassets0.assets`. Each Alpha8 pixel becomes a white RGBA32 pixel with the original alpha value. The conversion reloads the result, checks every alpha value and verifies that all other Unity objects in the file are byte-for-byte unchanged.
- **FMOD error 41.** At startup, the ARM64 build of `libfmod.so` tests bit 4 for SIMD support, as on ARMv7. Its ARM64 feature detector reports Advanced SIMD (ASIMD) in bit 1. [Golden changes the bit tested](patches.py#L167-L172) and keeps the conditional branch. The audio engine still checks CPU support before starting.
- **Permission prompts.** The [manifest changes](patches.py#L16-L50) remove `GET_ACCOUNTS`, `READ_PHONE_STATE`, `READ_EXTERNAL_STORAGE` and `WRITE_EXTERNAL_STORAGE`. Unity asks for dangerous permissions automatically, including ones Android adds implicitly. [Golden skips background location](patches.py#L128-L143) in that loop and retains foreground location for Bluetooth board discovery.
- **Native libraries.** The manifest sets `extractNativeLibs="true"` and `pageSizeCompat="enabled"`. The ARM64 versions of `libmain.so` and `libunity.so` still have 4 KB ELF load alignment. [Android’s compatibility mode](https://developer.android.com/guide/practices/page-sizes#16kb-backcompat) is a fallback. The [Android 16 and 17 emulator tests](../README.md#android-16-and-17) used 4 KB pages.

### Unity service callbacks

[SamuelZoladz contributed the fix in PlayLink Patch PR #1](https://github.com/SulidSanke/PlayLink_Patch/pull/1). Golden uses the [upstream callback code](https://github.com/SulidSanke/PlayLink_Patch/blob/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1/patch_android.py#L58-L114) unchanged in [`JNIBridge$a.invoke`](patches.py#L53-L127). When Android delivers a three-argument `ServiceConnection.onServiceConnected`, the code calls the two-argument overload that Unity recognizes. Other callbacks follow the existing path.

### ARM64 address table

The Android 17 startup trace showed Unity logging “16GB of memory” while loading the card information panel. The failure depends on the distribution of virtual addresses. Each of four allocators tracks live pointers in a table keyed by their upper 32 bits. Five different keys can fill the original table even if the game has allocated very little RAM.

Golden 1.0 adapted [SulidSanke’s branch workaround](https://github.com/SulidSanke/PlayLink_Patch/blob/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1/patch_unity_highmem.py#L60-L87). In DropMix the branches at `0x16DAE8` and `0x16DD8C` run only **after** finding a free entry. A full table takes a separate branch at `0x16DAD4` or `0x16DD78`. After logging the error, the original code uses index −1. In the recorded insertion failure it read a byte count as a pointer and crashed at `0x16DB70`.

The [ARM64 patch](../builder/unity-arm64.tsv) replaces that workaround. It appends a 256-byte table to each allocator, leaves the lock at offset `0x88` and updates initialization, lookup, insertion and removal together. Normal startup uses `0x34E0` of the original `0x3AF8` bytes in Unity’s fixed pool. The original bounds checks remain in place.

Unity sends addresses below 4 GiB directly to slot zero. Reserving that slot prevents an allocation with the same low bits at a higher address from matching it. The other 15 entries can be reused as regions empty. **The limit is still finite.** If all 15 high entries are live and another is needed, the game logs the fatal error and stops before accessing memory outside the table.

Run `python tools/test_unity.py -v` from the repository root with Python 3.11+ and Unicorn 2 installed. The optional tests execute the ARM64 instructions with simulated system calls. They reproduce the original crash, check the startup pool, exercise overlapping low address bits and slot reuse, and check the exhaustion guard. The normal offline build requires neither Python nor Unicorn.

## First-launch installer

Golden’s [installer](../launcher/Prepare.java#L117-L167) writes the expansion to the app’s OBB directory and the 9,937 card files to its own `CardAssets` directory. It writes each file to a temporary path, checks its length and CRC32, then renames it into place. It records completion only after the entire pack passes. An interrupted first install restarts on the next launch.

On later launches the installer checks the completion marker and the sizes of the expansion, one art file and one audio index. If any check fails, it unpacks the full library again. This quick check can miss damage to other files.

## Maintaining the reference

The following steps are only for developers changing the compatibility patch. The end-user scripts already include the reviewed patch.

- The reference was decoded and rebuilt with [Apktool 3.0.3](https://apktool.org/). The functions in [patches.py](patches.py) update the decoded manifest, smali, native libraries and font textures. Pass the decoded APK’s `lib/` directory to `patch_native` so it can update both ARM architectures. [UnityPy](https://github.com/K0lb3/UnityPy) was used to read and rewrite the Unity textures.
- To export a reviewed reference APK’s changes, run `python tools/make_patch.py path/to/reviewed.apk` with Python 3.11+ from the repository root. This regenerates the patch, layout and card list locally. Review the diff before committing. Never commit the reference APK or private keys.
- When editing the installer, review the compiled `classes2.dex` and update its reference hash in the layout. The builder intentionally rejects unreviewed changes to the shipped payload.
- To check sign-in behavior, launch with Google Play services enabled, open Collection, return to the main menu and repeat. Confirm that the collection loads each time, with no profile picker or stuck sign-in screen. Repeat after reopening the app.
- For a new release, first build and test the reviewed changes with `--local`. Sign the resulting APK privately with the existing release key. From the same checkout, run `python tools/export_release.py path/to/signed/DropMix-Golden.apk` with Python 3.11+. The exporter checks the release certificate and writes only the public ZIP/signature data and file checksum. Update the README checksum, run the default build again, and confirm it exactly matches the signed APK before publishing. Keep all keystores and passwords out of Git.
- [GitHub Actions](../.github/workflows/check.yml) rebuilds on Windows and Linux, checks the file checksum and confirms that the build created no signing keys. The workflow publishes no APK.
