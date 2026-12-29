# DropMix Golden

[![Windows and Linux build status](https://img.shields.io/github/actions/workflow/status/fawzib/DropMix-Golden/check.yml?branch=main&logo=github&label=CI)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)
[![Latest release](https://img.shields.io/github/v/release/fawzib/DropMix-Golden?color=d18b22)](https://github.com/fawzib/DropMix-Golden/releases/latest)
[![Android offline APK](https://img.shields.io/badge/Android-offline_APK-669c32?logo=android&logoColor=white)](#install-and-play)
[![Library of 440 cards](https://img.shields.io/badge/library-440_cards-318dcc)](https://github.com/fawzib/DropMix-Golden/wiki/Card-index)

Play **DropMix on modern Android**. One APK includes the expansion, artwork and audio for all **440 cards**. Collect cards offline, swap individual cards or entire sets, and take your saved mixes to a new phone.

**[Download the latest DropMix Golden APK](https://github.com/fawzib/DropMix-Golden/releases/latest/download/DropMix-Golden.apk)** · [Phone shortcut](https://tinyurl.com/dropmix-golden) · [Verify APK](https://github.com/fawzib/DropMix-Golden/wiki/Verify-the-APK) · [Wiki](https://github.com/fawzib/DropMix-Golden/wiki)

[![DropMix Golden card browser with Chandelier selected from the Sweets set](docs/screenshots/first-pick.png)](https://github.com/fawzib/DropMix-Golden/wiki/Card-library)

**New in [1.2.8](https://github.com/fawzib/DropMix-Golden/releases/tag/1.2.8)** · DropMix opens faster by reusing your verified library on the device or [SD card](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#sd-card-storage). The Swaps grid keeps your place as artwork loads.

## Install and play

**Keep DropMix installed when updating** to preserve your mixes, collection and swaps. If you use an SD card, keep it inserted. For a personal or test copy, [check the original signer first](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#choose-the-right-update).

1. Leave **3 GB free**, open `DropMix-Golden.apk` and follow Android’s prompts.
2. Launch **DropMix** and let [setup](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch) finish. On the home screen, tap the two arrows beside **Help** to open **Swaps** and browse cards without a board.

### Automatic update checks

Starting with **1.2.3**, Golden checks GitHub once per launch. If a newer release is available, tap the **mint download arrow** to the left of **Swaps** to [review the version and size](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#update-from-the-game). Choose **Update** to download it, then confirm in Android. Choose **Later** to keep playing.

To update manually from any GitHub release, including **1.2.2 and earlier**, open the [latest APK](https://github.com/fawzib/DropMix-Golden/releases/latest/download/DropMix-Golden.apk) and choose **Update**.

### Offline collection and backups

Scan cards on your board during play or in **Cards → Add to Collection**. Each printed card counts once, even with swaps enabled. Check **Cards → Collection** for progress. No login is required.

Tap **ⓘ → Backup & restore → Back up** to save mixes, collected cards and swaps in one `.dmgb` file. Keep a copy outside the app. [Restoring replaces all three categories](https://github.com/fawzib/DropMix-Golden/wiki/Collection-and-backups#restore-or-move-to-another-phone).

| [Find Backup & restore in About](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#check-your-golden-version) | [Move your saves to another device](https://github.com/fawzib/DropMix-Golden/wiki/Collection-and-backups) |
| :---: | :---: |
| [![About DropMix Golden 1.2.8 with Backup & restore in the top right](docs/screenshots/about.png)](docs/screenshots/about.png) | [![Backup and restore screen with collected cards, saved swaps and file actions](docs/screenshots/backup-restore.png)](docs/screenshots/backup-restore.png) |

### Board pairing

To play with physical cards, enable Bluetooth and location. Allow location **while using the app**, then [connect your board](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing). Press the board’s **DropMix** button when the [search screen](docs/screenshots/board-search.png) appears.

## In-game card swaps

Choose two cards in **Swaps → Cards**, check **Plays as** and tap **Swap cards**. Lift and replace the cards to apply the swap. Switch it off in [Saved](https://github.com/fawzib/DropMix-Golden/wiki/Saved-swaps) to play as printed.

| [Preview a card](https://github.com/fawzib/DropMix-Golden/wiki/Card-library#preview-a-card) | [Compare songs and powers](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#read-the-comparison) |
| :---: | :---: |
| [![24K Magic Wild card with instruments, key and tempo](docs/screenshots/card-preview-wild.png)](docs/screenshots/card-preview-wild.png) | [![Chandelier and La Mordidita trading colors and scoring powers](docs/screenshots/before-after.png)](docs/screenshots/before-after.png) |
| **[Swap whole sets](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps)** | **[See what plays](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#card-information)** |
| [![Set picker with covers and symbols for Highness, The Blade and other sets](docs/screenshots/set-symbols.png)](docs/screenshots/set-symbols.png) | [![Card Information showing Scream and Shout after a simulated scan](docs/screenshots/card-information.png)](docs/screenshots/card-information.png) |

Screenshots are from an Android emulator. [Card scanning and audio on a physical board](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing#test-a-swap-in-freestyle) still need confirmation.

[Card index](https://github.com/fawzib/DropMix-Golden/wiki/Card-index) · [Troubleshooting](https://github.com/fawzib/DropMix-Golden/wiki/Troubleshooting) · [Android compatibility](https://github.com/fawzib/DropMix-Golden/wiki/Android-compatibility) · [Build offline](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline) · [Technical notes](tools/README.md)

## Original files and credits

Developed by [Fawzi](https://github.com/fawzib). [Contributors, original files and tools](https://github.com/fawzib/DropMix-Golden/wiki/Credits-and-sources).

DropMix Golden’s original code and documentation are licensed under the [Apache License 2.0](LICENSE). The [DropMix game files](input/README.md), [bundled tools](vendor/README.md) and other third-party materials retain their own terms.

This unofficial community project is independent of Hasbro and Harmonix. DropMix, its game assets and music belong to their respective rights holders.

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)
