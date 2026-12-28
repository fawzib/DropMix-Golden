# DropMix Golden

[![Windows and Linux builder checks](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml/badge.svg)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)

Build a single **DropMix 1.9.0 APK** on Windows or Linux. On first launch, the app installs the expansion and card library from inside the APK. You can leave the phone offline. There’s no need to copy files into `Android/obb` or `Android/data`, run a separate patcher, or download the card library in the game.

**[Download the builder ZIP](https://github.com/fawzib/DropMix-Golden/archive/refs/heads/main.zip)** · [What it fixes](#what-it-fixes) · [Troubleshooting](#troubleshooting)

## Build the APK

Use a 64-bit Windows 10/11 PC or an x86-64 Linux PC with glibc. Allow about 8 GB of free disk space and an internet connection for the first build. You don’t need Android Studio, a system JDK or a system Python installation.

1. Download and **extract** the builder ZIP, or clone this repository. On Windows, use a short path such as `C:\DropMix`.
2. Copy your own two files into [input/](input/). Keep the exact filenames and leave the 7z archive intact.
3. Run the script for your computer. It checks both files, downloads the build tools, compiles the launcher, patches the game, and signs and verifies the result.

```text
DropMix-Golden/
├── build.bat
├── build.sh
└── input/
    ├── DropMix_1.9.0_dbg-sig.apk
    └── android.7z
```

| Computer | How to start |
| --- | --- |
| **Windows** | Double-click **build.bat**. It uses Windows PowerShell, curl.exe and tar.exe. |
| **Linux** | Open a terminal in the extracted folder and run **`bash build.sh`**. You’ll need Bash, curl, tar, gzip and sha256sum. |

When the script prints **Ready**, the file you want is **`output/DropMix-Golden.apk`** (about 752 MB). The scripts also accept `--input "path to folder"` if you already keep the two files together elsewhere.

The repository contains the builder and first-launch installer. Bring a copy of the game and data you have permission to use. The scripts never download or upload game content. The PlayLink ZIP is unnecessary.

## Install on Android

1. **Back up anything you want to keep.** Android requires matching signatures for updates. If an existing copy was signed with a different key, uninstall it before installing your build. Uninstalling can erase local saves, collections and mixes.
2. Transfer just the generated APK to your phone. Open it to install and allow installation from that source if Android asks. Leave about 2 GB free in addition to the downloaded APK.
3. Open DropMix. Keep it in the foreground while **Preparing DropMix** unpacks the files. Enable Bluetooth and allow location **while using the app** for the original board discovery code. Background location is unnecessary.

Later launches reuse the installed content. Keep the **`keys/`** folder private and back it up securely. Each checkout creates its own signing key and password on its first successful signing attempt. To build an update from a fresh checkout, restore both files in `keys/` first. Different builds can have different APK hashes even when the game files match.

## What it fixes

| Problem | Change |
| --- | --- |
| Android makes manual OBB and data placement difficult | The [launcher](launcher/Prepare.java) writes the version 21 expansion and 9,937 card art and audio files to the app’s own directories. It checks each file’s size and CRC before renaming it into place, and records completion only after the whole pack passes. |
| Buttons and icons appear with blank text | The [font conversion](tools/patches.py) changes nine embedded TextMesh Pro atlases from Alpha8 to RGBA32. It checks every glyph’s original alpha values and verifies the other Unity objects stayed unchanged. |
| Legacy Unity can fail on newer Android versions | Adapts the three-argument Android service callback to the two-argument callback expected by Unity. Applies the two Unity high-memory branch changes specific to this ARM64 build. |
| Audio initialization can stop at the splash screen with FMOD error 41 | Corrects the ARM64 CPU feature check for SIMD support. The original audio engine, card files and mixer remain in use. |
| Old permission prompts and native libraries | Removes account, phone-state and broad storage requests, skips Unity’s automatic background-location request and enables Android’s page-size compatibility mode for legacy libraries. |

The builder keeps the original package ID `com.hasbro.dropmix`, version code 21 and target SDK 28. It recomposes the supplied Android build. It does not rebuild the original Unity project, replace the board firmware or disable system-wide security features.

### What has been tested

The reference APK reached readable main menus on Android 16 and 17 emulators using ARM64 translation and 4 KB pages. The Android 17 test also covered offline startup and the collection screens. The Android 16 relaunch reused the installed data. A physical board, every device-specific GPU driver, every card and native 16 KB devices have not been independently verified. Page-size compatibility mode is a fallback for the old libraries.

The card files provide local content. Your collection can still show **0/420** until you add cards. Board play still needs a compatible DropMix board and physical cards. This project doesn’t restore discontinued online services or guarantee Google Play Games sign-in.

## Supported files

Only this exact pair is supported. The builder checks SHA-256 before extracting or modifying anything because the native patch locations are specific to this release.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `DropMix_1.9.0_dbg-sig.apk` | 66,073,235 | `28581557a6840c7f09770bab5d13b7c88326be7b0c7b7f22b4568e87e037eb5c` |
| `android.7z` | 621,089,216 | `2ad3394a37a3a381d3b8a4f1133d0a31cfbe4be3cfe7b4fd528d879658b5092f` |

The pack uses only `main.21.com.hasbro.dropmix.obb` and `CardAssets/`. The archived player’s badges, Unity caches and runtime files stay out of the APK.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Missing or unsupported file | Check the names, sizes and hashes above. Renaming another release won’t work. Run the script with `--check-inputs` to check the pair without building. |
| Download or checksum error | Check your network and available disk space. Retry the build. If a tool cache is damaged, close the builder and remove only `.cache/` and `.venv/`. Keep `keys/`. |
| Windows path or extraction error | Extract the repository to a short local path. Run `build.bat` from Command Prompt to see the full message. |
| Android reports a conflicting package | Use the same signing key as the installed APK, or back up saves before removing the old installation. |
| Setup was interrupted | Free space and reopen the app. If setup shows **Try again**, tap it. An incomplete first install is retried. |
| Board won’t connect | Check Bluetooth, location services and app permissions. Turn on the board and check its batteries. The emulator cannot verify physical pairing. |
| Text is still blank or the app closes | [Open an issue](https://github.com/fawzib/DropMix-Golden/issues/new) with your model, Android version, the screen that failed, and any relevant error text. Remove personal paths and identifiers. Never attach game files or signing keys. |

## For contributors

Run `python -m unittest discover -s tests -v` with Python 3.12, then `build.bat --check-tools` or `bash build.sh --check-tools`. The second command compiles the real installer, rebuilds a disposable Android package and verifies its signature and alignment. GitHub Actions runs those checks on both platforms without the game or a persistent key. A full game build requires the two local inputs.

- [Build orchestration](tools/build.py) and [tool downloads](tools/toolchain.py) use a project-local environment with pinned uv, Python, Temurin JDK 17, Android platform and build tools 36, Apktool 3.0.3 and Linux 7-Zip. The scripts verify the downloaded tool archives. Python dependencies are recorded in [uv.lock](uv.lock).
- [Content packing](tools/content.py) checks the assembled pack against the reference SHA-256 before and after signing. [Compatibility changes](tools/patches.py) check offsets, original instructions and smali locations before editing.
- The [Android SDK terms](https://developer.android.com/studio/terms) and each tool’s own license apply to those downloads.

## Credits

Packaged by [Fawzi](https://github.com/fawzib). Thanks to the DropMix preservation community, Jerrith and Narrik Synthfox for the original debug build work, and [SulidSanke’s PlayLink Patch](https://github.com/SulidSanke/PlayLink_Patch/tree/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1) for the service callback and Unity memory fixes. The builder reads the callback text from a pinned upstream revision without executing its Python code. Thanks also to [Apktool](https://apktool.org/), [UnityPy](https://github.com/K0lb3/UnityPy), [Eclipse Temurin](https://adoptium.net/), [uv](https://github.com/astral-sh/uv) and [7-Zip](https://www.7-zip.org/).

Unofficial community preservation project. DropMix, its game assets and its music belong to their respective rights holders. This project is independent of Hasbro and Harmonix.
