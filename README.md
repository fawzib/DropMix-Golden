# DropMix Golden

[![Windows and Linux builds](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml/badge.svg)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)

**[Download DropMix Golden 1.0 for Android (APK, 752 MB)](https://github.com/fawzib/DropMix-Golden/releases/download/1.0/DropMix-Golden.apk)** · [Release notes and checksum](https://github.com/fawzib/DropMix-Golden/releases/tag/1.0)

DropMix Golden packages **DropMix 1.9.0**, the expansion, the card library and Android compatibility fixes in one APK. Download it on your phone and [follow the installation steps](#install-and-play). The first launch sets up the game offline.

[Build from source](#build-the-apk) · [What it fixes](#what-it-fixes) · [Board pairing](#board-pairing) · [Troubleshooting](#troubleshooting) · [Credits](#original-files-and-credits)

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)

## Build the APK

If you downloaded the release APK, skip to [Install and play](#install-and-play). To build your own copy offline, the repository ZIP includes the original APK, expansion, card library, patches and build tools.

1. **[Download the repository ZIP](https://github.com/fawzib/DropMix-Golden/archive/refs/heads/main.zip)** and extract the entire folder. Choose a short path such as `C:\DropMix` on Windows. The archive contains nearly 10,000 game files, so extraction can take a few minutes.
2. **Run the script** for your computer. Leave the window open while it compiles, packs, signs and verifies the APK.
3. When you see **Ready**, copy **`output/DropMix-Golden.apk`** to your phone. This is the only file your phone needs.

| Computer | How to start |
| --- | --- |
| Windows 10 or 11, x64 | Double-click **[build.bat](build.bat)** in the extracted folder. |
| Linux, x86-64 with glibc | Open a terminal in the extracted folder and run **`bash build.sh`**. |

Allow about **5 GB free on the computer** for the ZIP, extracted folder, build and result. Windows uses its built-in PowerShell and tar. Linux uses Bash, tar, gzip and standard core utilities. No separate Java, Python, Android SDK, Git, Git LFS, patcher, or game downloads are needed.

## Install and play

1. Leave about **3 GB free** on the Android device for the APK, installation and extracted content. Open the APK from your file manager and follow Android’s install prompts.
2. Launch **DropMix**. Keep it open while **Preparing DropMix** installs the expansion and card files into the app’s own folders. Later launches reuse those files. There’s no manual copying into `Android/obb` or `Android/data`.
3. For board play, switch on Bluetooth and location services. Allow location **while using the app** when prompted. The original board discovery code uses this permission.

**Updating an existing installation?** Android requires the same signing key for updates. If you built your own APK, keep your `keys/` folder private and back it up. Reuse both files when rebuilding from a newer ZIP. The published APK and local builds use different keys. Back up any saves you need before uninstalling an older copy.

## What it fixes

| Problem | What Golden changes |
| --- | --- |
| Setup depends on separate APK, OBB, data and patching steps | The [installer](launcher/Prepare.java) copies the version 21 expansion, 440 card art files and 9,497 audio and supporting files from inside the APK. It checks each file’s length and CRC before marking setup complete. |
| Menu icons appear but button labels and other text are blank | Converts nine embedded TextMesh Pro font atlases from Alpha8 to RGBA32 while preserving the glyphs’ original alpha values. |
| Older Unity code can fail on recent Android devices | Adapts Android’s three-argument service callback to Unity’s two-argument callback and applies two high-memory fixes to the ARM64 Unity library. |
| Startup can stall at the splash screen with FMOD error 41 | Corrects an ARM64 CPU feature check in FMOD so the audio engine can initialize. |
| Legacy permission requests and native libraries | Removes account, phone-state and broad storage requests, skips the automatic background-location request and enables Android’s page-size compatibility mode for the old native libraries. |

The APK retains package ID `com.hasbro.dropmix`, version code 21 and target SDK 28. The [offline builder](builder/Builder.java) compiles the installer from Java source, applies the bundled [compatibility changes](tools/README.md), checks the game content, and signs the result locally. Different signing keys produce different final APK hashes.

### Android 16 and 17

The reference package reached readable menus on **Android 16 and 17 emulators** with ARM64 translation and 4 KB memory pages. Android 17 testing included offline startup and the collection screens. On Android 16 the app reused installed content after relaunch. These tests do not establish support for every GPU, native 16 KB device or physical board.

The library is available offline. A collection can still show **0/420** until you add cards. Board play requires a compatible DropMix board and physical cards. Discontinued online services and Google Play Games sign-in may remain unavailable.

## Troubleshooting

### Board pairing

If the board won’t connect, check the batteries, turn on Bluetooth and location services, and allow DropMix to use location while the app is open. If it still won’t pair, try this sequence on the board.

1. Press the **DropMix** button once.
2. Press and hold it for **five seconds**, until a slot turns **blue**.
3. Release the button, then quickly press it **four times**. Look for **flashing green lights**.
4. Open your phone’s **Bluetooth settings**. If DropMix appears in the paired devices list, select it and tap **Forget** or **Unpair**. Return to **DropMix** and reconnect through the game.

### Installation and startup

| Symptom | What to try |
| --- | --- |
| Script stops with a missing file or checksum mismatch | Extract the entire repository to a new, short local path. Check that your archive program reported no errors. Keep all three OBB parts in place. |
| The Windows window closes or extraction fails | Open Command Prompt in the extracted folder and run `build.bat` to see the full message. Check free space and the folder path. |
| Linux reports “Permission denied” | Extract onto a local filesystem that allows executables and run `bash build.sh`. |
| Android reports a conflicting package | Rebuild with the original `keys/` folder if you have it. Removing a differently signed installation can erase its local saves. |
| First launch was interrupted | Free space, reopen the app and choose **Try again** if prompted. |
| Blank text or a crash remains | [Report your device model, Android version and affected screen](https://github.com/fawzib/DropMix-Golden/issues/new). Remove personal paths and identifiers. Never attach your signing files. |

## Original files and credits

The original DropMix 1.9.0 debug APK, expansion and card files came from **[DropMix Debug on the Internet Archive](https://archive.org/details/dropmix-debug)**. That archive is the base of this project. The [input inventory](input/README.md) lists the files and checksums. You already have the required content in this repository.

Packaged by [Fawzi](https://github.com/fawzib). Thanks to Jerrith, Narrik Synthfox and the DropMix preservation community for the debug build and preservation work, and to [SulidSanke’s PlayLink Patch](https://github.com/SulidSanke/PlayLink_Patch/tree/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1) for the service callback and Unity high-memory fixes. See [how the patch was made](tools/README.md) and [bundled tool credits](vendor/README.md).

This is an unofficial community preservation project, independent of Hasbro and Harmonix. DropMix, its game assets and its music belong to their respective rights holders.
