# DropMix Golden

[![Windows and Linux build status](https://img.shields.io/github/actions/workflow/status/fawzib/DropMix-Golden/check.yml?branch=main&logo=github&label=CI)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)
[![Latest release](https://img.shields.io/github/v/release/fawzib/DropMix-Golden?color=d18b22)](https://github.com/fawzib/DropMix-Golden/releases/latest)
[![Android offline APK](https://img.shields.io/badge/Android-offline_APK-669c32?logo=android&logoColor=white)](#install-and-play)
[![Library of 440 cards](https://img.shields.io/badge/library-440_cards-318dcc)](https://github.com/fawzib/DropMix-Golden/wiki/Card-index)

**DropMix Golden brings DropMix 1.9.0 to modern Android.** One APK includes the expansion, artwork and audio. Browse 440 cards offline, swap two cards or exchange two complete sets from inside the game.

**[Download DropMix Golden 1.2.2](https://github.com/fawzib/DropMix-Golden/releases/download/1.2.2/DropMix-Golden.apk)** (APK, about 752 MB) · [Phone shortcut](https://tinyurl.com/dropmix-golden) · [Release notes and SHA-256](https://github.com/fawzib/DropMix-Golden/releases/tag/1.2.2)

**[Open the wiki](https://github.com/fawzib/DropMix-Golden/wiki)** · [Verify the APK](https://github.com/fawzib/DropMix-Golden/wiki/Verify-the-APK) · [Troubleshooting](https://github.com/fawzib/DropMix-Golden/wiki/Troubleshooting) · [Android compatibility](https://github.com/fawzib/DropMix-Golden/wiki/Android-compatibility)

## Install and play

**Already have DropMix?** Keep it installed to preserve your progress and saved swaps. For a previous GitHub release, open the new APK and choose **Update**. For a personal or legacy test copy, [identify your build and signer first](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#choose-the-right-update).

1. Leave about **3 GB** free on your Android device. Open **`DropMix-Golden.apk`** in your file manager and follow the installation prompts.
2. Launch **DropMix** and let [Preparing DropMix](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch) finish. The game opens automatically. Starting with **1.2.2**, the lower-right corner shows the Golden version even when Android lists **1.9.0**.
3. Look for **Swaps** on the right edge. You can browse cards and save swaps without a board. Playing requires a compatible DropMix board and physical cards.

### Board pairing

Turn on Bluetooth and location services. Allow location **while using the app**, then connect through the game. If the board won’t connect, follow the [pairing and reconnection guide](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing).

## In-game card swaps

Open **Swaps → Cards**, choose two cards and compare **Printed** with **Plays as**. Tap **Swap cards** to exchange their artwork, song, part and scoring power in both directions. **Lift and replace affected cards** after each change so the board scans them again.

| [Find the Swaps button](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#find-swaps) | [Compare two cards](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#read-the-comparison) |
| --- | --- |
| [![DropMix home screen with Swaps on the right](docs/screenshots/swaps-button.png)](docs/screenshots/swaps-button.png) | [![Chandelier and La Mordidita with color and power changes highlighted](docs/screenshots/before-after.png)](docs/screenshots/before-after.png) |

| In the [player guides](https://github.com/fawzib/DropMix-Golden/wiki) | What you can do |
| --- | --- |
| [Card library](https://github.com/fawzib/DropMix-Golden/wiki/Card-library) · [440-card index](https://github.com/fawzib/DropMix-Golden/wiki/Card-index) | Match a printed card to its set, preview artwork or look up a song and power. |
| [Card swaps](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps) · [Set swaps](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps) | Try a single pair or exchange all 15 pairs between two complete sets. |
| [Saved swaps](https://github.com/fawzib/DropMix-Golden/wiki/Saved-swaps) | Play as printed, switch a swap back on or free a card for another pair. |
| [Freestyle board test](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing#test-a-swap-in-freestyle) | Compare artwork and sound using one card. Physical board audio still needs confirmation. |

## Build the APK

The default offline build reproduces the signed release byte for byte. From the matching release source, run `build.bat` on Windows x64 or `bash build.sh` on Linux x86-64. The verified APK is written to `output/DropMix-Golden.apk`.

[Build instructions and troubleshooting](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline) · [Technical notes and tests](tools/README.md) · [Report a problem](https://github.com/fawzib/DropMix-Golden/wiki/Troubleshooting#report-a-problem)

## Original files and credits

**DropMix Golden is developed and maintained by [Fawzi](https://github.com/fawzib).** Work on Golden includes the DropMix font conversion, ARM64 FMOD correction, Android permission changes, integration of the Unity fixes, offline builder, first-launch installer and in-game swaps.

- **Unity fixes.** [SamuelZoladz](https://github.com/SamuelZoladz) contributed the service callback fix to [SulidSanke’s PlayLink Patch](https://github.com/SulidSanke/PlayLink_Patch/tree/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1). Golden uses that callback code. [SulidSanke](https://github.com/SulidSanke) developed the high-memory workaround used in Golden 1.0. The [current implementation](tools/README.md#arm64-address-table) expands DropMix’s address table.
- **Preserved game files.** DarleneX uploaded [DropMix Debug](https://archive.org/details/dropmix-debug) to the Internet Archive and credits Jerrith and Narrik Synthfox for help with the Android package. Thanks to the DropMix preservation community for keeping the game and card library available. The [input inventory](input/README.md) lists the included files and checksums.
- **Tools.** [Apktool](https://apktool.org/) and [UnityPy](https://github.com/K0lb3/UnityPy) helped prepare the compatibility patch. See the [bundled tool credits](vendor/README.md) for Eclipse Temurin and the Android build tools.

This is an unofficial community preservation project, independent of Hasbro and Harmonix. DropMix, its game assets and its music belong to their respective rights holders.

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)
