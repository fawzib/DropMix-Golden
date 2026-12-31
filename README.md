# DropMix Golden

[![Windows and Linux build status](https://img.shields.io/github/actions/workflow/status/fawzib/DropMix-Golden/check.yml?branch=main&logo=github&label=CI)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)
[![Latest release](https://img.shields.io/github/v/release/fawzib/DropMix-Golden?color=d18b22)](https://github.com/fawzib/DropMix-Golden/releases/latest)
[![Android offline APK](https://img.shields.io/badge/Android-offline_APK-669c32?logo=android&logoColor=white)](#install-and-play)
[![Library of 440 cards](https://img.shields.io/badge/library-440_cards-318dcc)](https://github.com/fawzib/DropMix-Golden/wiki/Card-index)

Play **DropMix on modern Android**. One APK includes the expansion, artwork and audio for all **440 cards**. Collect cards offline, swap individual cards or entire sets, and take your saved mixes to a new phone.

**[Download the latest DropMix Golden APK](https://github.com/fawzib/DropMix-Golden/releases/latest/download/DropMix-Golden.apk)** · [Phone shortcut](https://tinyurl.com/dropmix-golden) · [Verify APK](https://github.com/fawzib/DropMix-Golden/wiki/Verify-the-APK) · [Wiki](https://github.com/fawzib/DropMix-Golden/wiki)

[![DropMix Golden card browser with Chandelier selected from the Sweets set](docs/screenshots/first-pick.png)](https://github.com/fawzib/DropMix-Golden/wiki/Card-library)

## Install and play

**Keep DropMix installed when updating** to preserve your mixes, collection and swaps. If you [store artwork and audio on an SD card](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#sd-card-storage), keep it inserted. For a personal or test copy, [check the original signer first](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#choose-the-right-update).

1. Leave **3 GB free**, open `DropMix-Golden.apk` and follow Android’s prompts.
2. Launch **DropMix** and let [setup](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch) finish. On the home screen, tap the two arrows beside **Help** to open **Swaps** and browse cards without a board.

### Automatic update checks

Golden checks for updates when you open the game. If the [download arrow](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#update-from-the-game) appears beside **Swaps**, tap it, choose **Update** and confirm in Android.

To update manually, open the [latest APK](https://github.com/fawzib/DropMix-Golden/releases/latest/download/DropMix-Golden.apk) and tap **Update**.

### Offline collection and backups

Scan cards on your board during play or in **Cards → Add to Collection**. Each printed card counts once, even with swaps enabled. Check **Cards → Collection** for progress. No login is required.

Tap **ⓘ → Backup & restore → Back up** to save mixes, collected cards and swaps in one `.dmgb` file. Keep a copy outside the app. [Restoring replaces all three categories](https://github.com/fawzib/DropMix-Golden/wiki/Collection-and-backups#restore-or-move-to-another-phone).

| [Find Backup & restore in About](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#check-your-golden-version) | [Move your saves to another device](https://github.com/fawzib/DropMix-Golden/wiki/Collection-and-backups) |
| :---: | :---: |
| [![DropMix Golden About screen with Backup & restore in the top right](docs/screenshots/about.png)](docs/screenshots/about.png) | [![Backup and restore screen with collected cards, saved swaps and file actions](docs/screenshots/backup-restore.png)](docs/screenshots/backup-restore.png) |

### Board pairing

To play with physical cards, enable Bluetooth and location. Allow location **while using the app**, then [connect your board](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing). Press the board’s **DropMix** button when the [search screen](docs/screenshots/board-search.png) appears.

## In-game card swaps

Choose a card in **Swaps → Cards**. Check [**Compatible only**](https://github.com/fawzib/DropMix-Golden/wiki/Card-library#find-a-compatible-partner) to match color and power. Any two FX cards match. Pick a second card, review the arrows and tap **Swap cards**. Lift and replace the cards, then open [Card Information](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#card-information) to see what plays.

If a card is in use, **Save as off** keeps the alternative. In [**Saved**](docs/screenshots/saved-swaps.png), tap the [gold conflict count](https://github.com/fawzib/DropMix-Golden/wiki/Saved-swaps#free-a-card-for-a-new-swap), switch off the listed swaps, then turn on the one you want. A set stays off until all its paired cards are free.

| [Preview a card](https://github.com/fawzib/DropMix-Golden/wiki/Card-library#preview-a-card) | [Compare songs and powers](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#read-the-comparison) |
| :---: | :---: |
| [![24K Magic Wild card with instruments, key and tempo](docs/screenshots/card-preview-wild.png)](docs/screenshots/card-preview-wild.png) | [![Chandelier and La Mordidita trading colors and scoring powers](docs/screenshots/before-after.png)](docs/screenshots/before-after.png) |

### Swap sets

In **Swaps → Swap sets**, pick two symbols and review the pairs. Scroll past the last pair to see each **Unpaired** card in its set’s column. Tap a card to preview it. **Highness** and **Baffler** make 15 pairs and leave Baffler #20 free. One switch in [Saved](https://github.com/fawzib/DropMix-Golden/wiki/Saved-swaps) controls the group.

| [Choose sets by symbol](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps) | [Check which cards stay unpaired](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps#when-the-sets-have-different-sizes) |
| :---: | :---: |
| [![Highness selected by its crown beside The Blade’s axe in the set picker](docs/screenshots/set-symbols.png)](docs/screenshots/set-symbols.png) | [![Baffler #20 Loss Leader marked Unpaired on the right after 15 pairs with Highness](docs/screenshots/set-baffler.png)](docs/screenshots/set-baffler.png) |

Screenshots are from an Android emulator. [Card scanning and audio on a physical board](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing#test-a-swap-in-freestyle) still need confirmation.

## Clone Card preview

**Clone Card is unavailable in the public APK.** It requires the experimental app and [matching custom board firmware](https://github.com/fawzib/DropMix-Golden/wiki/Board-firmware). These screenshots use a simulated board. Successful writing and playback still need confirmation on hardware.

1. In **Swaps → Cards**, press and hold a card, then tap **Clone Card**. The library supplies the card ID. Keep original cards off the board.
2. Clear the board and place one [blank, writable tag](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card#before-you-start) in **slot 3** (the middle). Check **Target** and tap **Review write**.
3. Tap **Confirm overwrite** only if you can lose the tag’s contents. Writing starts immediately. Keep the tag still until **Data verified** appears. For NFC-V playback, tap **Enable Extended Compatibility** if prompted.

| [Open Clone Card](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card#choose-the-card) | [Check the tag before writing](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card#review-and-write) |
| :---: | :---: |
| [![24K Magic card details with the purple Clone Card button beside Choose card](docs/screenshots/clone-card.png)](docs/screenshots/clone-card.png) | [![Clone Card showing 24K Magic as the source, one NFC-V tag in slot 3 and the Review write button](docs/screenshots/clone-review.png)](docs/screenshots/clone-review.png) |

[Follow the illustrated Clone Card guide](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card) for tag requirements, verification and playback.

[Card index](https://github.com/fawzib/DropMix-Golden/wiki/Card-index) · [Troubleshooting](https://github.com/fawzib/DropMix-Golden/wiki/Troubleshooting) · [Android compatibility](https://github.com/fawzib/DropMix-Golden/wiki/Android-compatibility) · [Build offline](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline) · [Technical notes](tools/README.md)

## Original files and credits

Developed by [Fawzi](https://github.com/fawzib). [Contributors, original files and tools](https://github.com/fawzib/DropMix-Golden/wiki/Credits-and-sources).

DropMix Golden’s original code and documentation are licensed under the [Apache License 2.0](LICENSE). The [DropMix game files](input/README.md), [bundled tools](vendor/README.md) and other third-party materials retain their own terms.

This unofficial community project is independent of Hasbro and Harmonix. DropMix, its game assets and music belong to their respective rights holders.

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)
