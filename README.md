# DropMix Golden

[![Windows and Linux builds](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml/badge.svg)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)

**[Download DropMix Golden for Android (APK, about 752 MB)](https://github.com/fawzib/DropMix-Golden/releases/latest/download/DropMix-Golden.apk)** · [Release notes and SHA-256](https://github.com/fawzib/DropMix-Golden/releases/latest)

On your Android phone, open **[tinyurl.com/dropmix-golden](https://tinyurl.com/dropmix-golden)** to download the latest APK directly.

**DropMix Golden patches DropMix 1.9.0 for modern Android.** Each APK includes the expansion and card library, so the game can set up offline.

**[New in Golden 1.1](https://github.com/fawzib/DropMix-Golden/releases/tag/1.1)** — Cards and Collection open without repeated Google Play Games prompts. This release also fixes a startup crash on some 64-bit Android devices that reported a “16GB of memory” error.

**Already using the GitHub release of 1.0?** Open the new `DropMix-Golden.apk` and choose **Update**. Leave the existing app installed to keep your local progress. Android may still show **1.9.0**, the original game's version.

[Verify the APK](#verify-the-apk) · [Install and play](#install-and-play) · [Build offline on Windows or Linux](#build-the-apk)

[What it fixes](#what-it-fixes) · [Android 16 and 17 tests](#android-16-and-17) · [Board pairing](#board-pairing) · [Troubleshooting](#troubleshooting) · [Credits](#original-files-and-credits)

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)

## What it fixes

| Problem | What Golden changes |
| --- | --- |
| Google Play Games keeps asking you to sign in when you open Collection or Cards | Golden 1.1 keeps DropMix signed out, so you can browse locally without choosing a Google profile. Other games are unaffected. |
| Menu icons appear but labels and other text are blank | Converts all nine TextMesh Pro font textures from Alpha8 to RGBA32 so affected devices can display the text. The conversion preserves the shape and opacity of every glyph. |
| Startup stalls at the splash screen with FMOD error 41 | Corrects how the ARM64 audio engine checks for CPU support so FMOD can initialize. The original mixer and card audio stay intact. |
| Unity crashes when Android connects to a service | Uses [SamuelZoladz’s callback fix](https://github.com/SulidSanke/PlayLink_Patch/pull/1) to pass the two arguments that older Unity expects when Android supplies three. |
| Unity stops with a “16GB of memory” error | Golden 1.1 expands Unity’s ARM64 address table from 5 to 16 entries. The error can occur even on phones with less than 16 GB of RAM because it depends on where Android places allocations. |
| The game requests unnecessary permissions | Removes requests for account, phone-state and broad storage access. Skips Unity’s automatic background-location request while keeping foreground location for board discovery. |
| Two ARM64 libraries use 4 KB alignment | Asks Android to extract the libraries at install time and enables page-size compatibility mode. Devices with 16 KB memory pages still need testing. |

The [technical notes](tools/README.md#compatibility-patch) explain how each fix works and where it came from.

## Verify the APK

You can check a download, a copy shared by a friend or an APK you built yourself. Run these commands in the folder containing `DropMix-Golden.apk`.

### Check the file

Compare the result with the **APK SHA-256** in the [release notes for your version](https://github.com/fawzib/DropMix-Golden/releases). Uppercase and lowercase hex digits are equivalent.

| Computer | Command |
| --- | --- |
| Windows PowerShell | `(Get-FileHash .\DropMix-Golden.apk -Algorithm SHA256).Hash` |
| Linux | `sha256sum DropMix-Golden.apk` |
| macOS | `shasum -a 256 DropMix-Golden.apk` |

**Golden 1.1 APK SHA-256**

```text
033bf4abeaa323820fda33cc0161a5c3e0d39dee73b5784b3339f2771cfc99ca
```

### Check the signer

The offline builder prints the signer details automatically. To check a downloaded APK independently, use [`apksigner` from Android SDK Build Tools](https://developer.android.com/tools/apksigner).

```sh
apksigner verify --verbose --print-certs DropMix-Golden.apk
```

Look for `Verifies` and `Number of signers: 1`. Compare the full `Signer #1 certificate SHA-256 digest` with the fingerprint below. The [public signing certificate](docs/DropMix-Golden.pem) identifies the signer across releases. The file checksum above changes with each new APK.

**Golden 1.0 and 1.1 signing certificate SHA-256**

```text
351533df78c5c88abe4ee5d0ceba0eeb6d67ed827d9e6b82d40fbb5fc9645ef7
```

If verification fails or a claimed official release has a different checksum or signer, **do not install it**. Get a fresh copy from [GitHub Releases](https://github.com/fawzib/DropMix-Golden/releases).

## Build the APK

**The default build reproduces the GitHub release byte for byte.** Anyone using the current repository ZIP can build offline and share `DropMix-Golden.apk` with other players. Their phones can install it over a compatible GitHub release or another matching rebuild. The builder uses the release's public signature data and checks the entire file against the published checksum. No private signing key is needed.

1. **[Download the repository ZIP](https://github.com/fawzib/DropMix-Golden/archive/refs/heads/main.zip)** and extract the entire folder. Choose a short path such as `C:\DropMix` on Windows. The archive contains nearly 10,000 game files, so extraction can take a few minutes.
2. **Run the script** for your computer. Leave the window open while it compiles, packs and verifies the APK.
3. When you see **Ready**, copy **`output/DropMix-Golden.apk`** to your phone. This is the only file your phone needs.

| Computer | How to start |
| --- | --- |
| Windows 10 or 11, x64 | Double-click **[build.bat](build.bat)** in the extracted folder. |
| Linux, x86-64 with glibc | Open a terminal in the extracted folder and run **`bash build.sh`**. |

Allow about **5 GB free on the computer** for the ZIP, extracted folder, build and result. Windows uses its built-in PowerShell and tar. Linux uses Bash, tar, gzip and standard core utilities. No separate Java, Python, Android SDK, Git, Git LFS, patcher, or game downloads are needed.

### Personal builds and forks

If you installed an older **self-signed** build, keep both files from your original `keys/` folder. Copy them to `keys/` in the new checkout before building. Use `.\build.bat --local` in Windows PowerShell or `bash build.sh --local` on Linux. This mode reuses your key or creates a new one if both files are missing. Back up the folder privately.

Use `--local` for a modified build with its own reviewed [patch and file hashes](tools/README.md#maintaining-the-reference). People who install your APK can update it with later versions you sign with the same key. Share only the APK. [Android checks signing certificates during updates](https://developer.android.com/studio/publish/app-signing#considerations), so a separately signed fork cannot replace a GitHub release in place.

## Install and play

1. Leave about **3 GB free** on the Android device for the APK, installation and extracted content. Open the APK from your file manager and follow Android’s install prompts.
2. Launch **DropMix**. Keep it open while **Preparing DropMix** installs the expansion and card files into the app’s own folders. There’s no manual copying into `Android/obb` or `Android/data`.
3. For board play, switch on Bluetooth and location services. Allow location **while using the app** when prompted. The original board discovery code uses this permission.

**Updating from GitHub or a matching rebuild?** Install 1.1 over 1.0. If Android reports a package conflict, stop before uninstalling. Removing the app can erase your local saves.

**Updating a self-signed build?** Follow the [personal build instructions](#personal-builds-and-forks) to keep your previous signing identity.

### Offline setup and verification

The [offline builder](builder/Builder.java) checks the base APK, compiles the installer and applies the fixes. Both build modes verify the APK signature and the SHA-256 hashes of all 382 payload entries, including the card library and expansion packed together. The default build stops if the result differs from the signed release.

The [first-launch installer](launcher/Prepare.java) checks the length and CRC of the version 21 expansion, 440 card art files and 9,497 audio and supporting files as it unpacks them. It marks setup complete only after all 9,938 files pass. If setup stops early, reopen the app to retry. Later launches reuse the installed files.

### Android 16 and 17

The reference package reached readable menus on **Android 16 and 17 emulators** with ARM64 translation and 4 KB memory pages. Android 17 testing included offline startup and the collection screens. On Android 16 the app reused installed content after relaunch. These tests do not establish support for every GPU, native 16 KB device or physical board.

Before the address table change, startup failed twice on Android 17 with Unity’s “16GB of memory” error. The [ARM64 regression test](tools/test_unity.py) reproduces the failure in Golden 1.0 and verifies that the expanded table handles the same allocation. With both fixes installed and Google Play services enabled, Collection opened three times on the Android 17 emulator, including once after resuming the game. No profile picker appeared.

The library is available offline. A collection can still show **0/420** until you add cards. Board play requires a compatible DropMix board and physical cards. Golden 1.1 disables Google Play Games sign-in. Discontinued online services may remain unavailable.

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
| Android reports a conflicting package | Use the default build for GitHub installations. For a self-signed copy, use `--local` with the original `keys/` folder. Uninstalling can erase local saves. |
| First launch was interrupted | Free space, reopen the app and choose **Try again** if prompted. |
| Google Play Games repeatedly asks you to choose a profile | Update to [Golden 1.1](https://github.com/fawzib/DropMix-Golden/releases/tag/1.1) or rebuild with your original signing files. You can leave your Google Play Games settings unchanged. |
| Blank text or a crash remains | [Report your device model, Android version and affected screen](https://github.com/fawzib/DropMix-Golden/issues/new). Remove personal paths and identifiers. Never attach your signing files. |

## Original files and credits

**DropMix Golden is developed and maintained by [Fawzi](https://github.com/fawzib).** Work on Golden includes the DropMix font conversion, ARM64 FMOD correction, Android permission changes, integration of the Unity fixes, offline builder and first-launch installer.

- **Unity fixes.** [SamuelZoladz](https://github.com/SamuelZoladz) contributed the service callback fix to [SulidSanke’s PlayLink Patch](https://github.com/SulidSanke/PlayLink_Patch/tree/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1). Golden uses that callback code. [SulidSanke](https://github.com/SulidSanke) developed the high-memory workaround used in Golden 1.0. The [current implementation](tools/README.md#arm64-address-table) expands DropMix’s address table.
- **Preserved game files.** DarleneX uploaded [DropMix Debug](https://archive.org/details/dropmix-debug) to the Internet Archive and credits Jerrith and Narrik Synthfox for help with the Android package. Thanks to the DropMix preservation community for keeping the game and card library available. The [input inventory](input/README.md) lists the included files and checksums.
- **Tools.** [Apktool](https://apktool.org/) and [UnityPy](https://github.com/K0lb3/UnityPy) helped prepare the compatibility patch. See the [bundled tool credits](vendor/README.md) for Eclipse Temurin and the Android build tools.

This is an unofficial community preservation project, independent of Hasbro and Harmonix. DropMix, its game assets and its music belong to their respective rights holders.
