# DropMix Golden

[![Windows and Linux builds on main](https://img.shields.io/github/actions/workflow/status/fawzib/DropMix-Golden/check.yml?branch=main&logo=github&label=main%20CI)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml?query=branch%3Amain)
[![Latest release](https://img.shields.io/github/v/release/fawzib/DropMix-Golden?color=d18b22)](https://github.com/fawzib/DropMix-Golden/releases/latest)
[![Android offline APK](https://img.shields.io/badge/Android-offline_APK-669c32?logo=android&logoColor=white)](#install-and-play)
[![Library of 440 cards](https://img.shields.io/badge/library-440_cards-318dcc)](https://github.com/fawzib/DropMix-Golden/wiki/Card-index)

Play **DropMix on modern Android** with the expansion, artwork and audio for all **440 cards** in one APK. Swap songs between cards, collect cards offline and take your mixes to a new phone.

**[Download the public APK](https://github.com/fawzib/DropMix-Golden/releases/latest/download/DropMix-Golden.apk)** · [Phone shortcut](https://tinyurl.com/dropmix-golden) · [Verify APK](https://github.com/fawzib/DropMix-Golden/wiki/Verify-the-APK) · [Install and play](#install-and-play) · [Wiki](https://github.com/fawzib/DropMix-Golden/wiki)

> **Experimental preview** · This branch adds [board firmware controls](#board-firmware), [two gameplay modes](#switch-gameplay-mode) and [Clone Card](#clone-card). The public APK doesn’t include these features. The preview screenshots show the Android app with simulated board responses.

## Board firmware

Open **Swaps → Firmware** to check your board’s version. Tap **Compare Stock & Custom** to see what changes. Installing the APK alone leaves the board unchanged.

| [Compare Stock and Custom](https://github.com/fawzib/DropMix-Golden/wiki/Board-firmware) | [Check which mode is active](https://github.com/fawzib/DropMix-Golden/wiki/Board-firmware#switch-gameplay-mode) |
| :---: | :---: |
| [![Firmware screen with Stock highlighted and Install Custom available](docs/screenshots/firmware-install.png)](docs/screenshots/firmware-install.png) | [![Connected board running Custom with Extended Compatibility marked Active](docs/screenshots/firmware-extended.png)](docs/screenshots/firmware-extended.png) |

**Before you [install, update or reflash firmware](https://github.com/fawzib/DropMix-Golden/wiki/Board-firmware#install-custom-firmware)**, use fresh batteries. Keep the app open until the board reconnects, even after 100%. An interruption can leave the board unusable. [Recovery and restoration to Stock](https://github.com/fawzib/DropMix-Golden/wiki/Board-firmware#check-the-result) remain unverified on hardware.

### Switch gameplay mode

Original cards and [in-game swaps](#in-game-card-swaps) work on Stock. Custom adds **Clone Card** and reader fixes for late card responses and repeated stack reads. You can switch between two modes without reinstalling firmware.

- **Maximum Performance** (default) scans original cards and other Mode 3 tags, such as ICODE ILT and ILT-M.
- **Extended Compatibility** scans Mode 3 first, then NFC-V tags such as SLIX and SLIX2. It checks for mixed stacks in all five slots. Scans can take longer.

Under **Swaps → Firmware → Switch gameplay mode**, tap a mode once and wait for **Active**. **Saved** means Golden remembers your choice. **Active** means the connected board confirmed it.

## Clone Card

Choose any of the 440 cards in the preview app. The board uses Custom firmware to write the selected ID to a compatible tag. Your phone controls the board over Bluetooth, so you don’t need NFC on your phone or a physical source card.

| [Choose a source card](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card#choose-the-card) | [Review the target in slot 3](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card#review-and-write) |
| :---: | :---: |
| [![24K Magic card details with the purple Clone Card button](docs/screenshots/clone-card.png)](docs/screenshots/clone-card.png) | [![Clone Card showing one NFC-V tag in the center slot and a warning that writing replaces block 1](docs/screenshots/clone-review.png)](docs/screenshots/clone-review.png) |

1. In **Swaps → Cards**, press and hold a card, then tap **Clone Card**. Saved swaps don’t change the selected ID.
2. Remove all cards. While **Swaps** is open, cards won’t start music. In **Clone Card**, look for the blue pulse on the empty center slot. Place one [blank, writable tag](https://github.com/fawzib/DropMix-Golden/wiki/NFC-and-RFID-compatibility#which-tags-work) in **slot 3** (the middle). Check **Target** and tap **Review write**. This step leaves the tag unchanged.
3. **Confirm overwrite** starts writing immediately and can erase data. Keep the tag still until **Data verified** appears. For NFC-V, tap **Enable Extended Compatibility** when prompted.

**Data verified** means the board read back the expected ID. Successful writing, playback and stacking with replacement tags [have only been demonstrated in simulation](https://github.com/fawzib/DropMix-Golden/wiki/NFC-chip-reference#what-we-tested). See the [illustrated Clone Card guide](https://github.com/fawzib/DropMix-Golden/wiki/Clone-Card) for tag requirements and troubleshooting.

## Install and play

**Keep DropMix installed when updating** to preserve your mixes, collection and swaps. Leave the [SD card](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#sd-card-storage) inserted if you use one. For a test or personal copy, [check the signer first](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#choose-the-right-update).

1. Leave **3 GB free**, open `DropMix-Golden.apk` and follow Android’s prompts. Launch **DropMix** and let [setup](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch) finish.
2. Tap the [two arrows beside Help](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#find-swaps) to open **Swaps**. You can browse the library without a board.
3. For physical cards, enable Bluetooth and location, allow location **while using the app** and [connect your board](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing). Press the **DropMix** button when prompted.

Golden checks for updates at launch. Tap the [download arrow](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#update-from-the-game) beside **Swaps**, choose **Update** and confirm in Android.

Before testing, turn on **About → Logging**. Golden records the sequence of app actions and board replies locally, up to 10 MB. Save the logs before turning logging off, which deletes them immediately.

## In-game card swaps

| [Browse the library](https://github.com/fawzib/DropMix-Golden/wiki/Card-library) | [Compare songs and powers](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps#read-the-comparison) |
| :---: | :---: |
| [![Card browser with Chandelier selected from the Sweets set](docs/screenshots/first-pick.png)](docs/screenshots/first-pick.png) | [![Chandelier and La Mordidita exchanging colors and scoring powers](docs/screenshots/before-after.png)](docs/screenshots/before-after.png) |

In **Swaps → Cards**, choose two cards, review the arrows and tap **Swap cards**. Lift and replace the cards to hear the change. **Compatible only** matches color and power, with any two FX cards eligible.

To [swap whole sets](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps), pick two symbols in **Swap sets** and review the pairs. **Save as off** keeps an alternative when a card is already in use. Manage [conflicts in Saved](https://github.com/fawzib/DropMix-Golden/wiki/Saved-swaps#free-a-card-for-a-new-swap).

## Offline collection and backups

Scan cards during play or in **Cards → Add to Collection**. Each printed card counts once, even with swaps enabled. No login is required.

Tap **ⓘ → Backup & restore → Back up** to save mixes, collected cards and swaps in one `.dmgb` file. Keep a copy outside the app. [Restoring replaces all three categories](https://github.com/fawzib/DropMix-Golden/wiki/Collection-and-backups#restore-or-move-to-another-phone).

[Card index](https://github.com/fawzib/DropMix-Golden/wiki/Card-index) · [Troubleshooting](https://github.com/fawzib/DropMix-Golden/wiki/Troubleshooting) · [Android compatibility](https://github.com/fawzib/DropMix-Golden/wiki/Android-compatibility) · [Build the public APK](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline) · [Custom firmware](firmware/custom/README.md) · [Technical notes](tools/README.md)

## Original files and credits

Developed by [Fawzi](https://github.com/fawzib). [Contributors, original files and tools](https://github.com/fawzib/DropMix-Golden/wiki/Credits-and-sources).

DropMix Golden’s original code and documentation are licensed under the [Apache License 2.0](LICENSE). The [DropMix game files](input/README.md), [bundled tools](vendor/README.md) and other third-party materials retain their own terms.

This unofficial community project is independent of Hasbro and Harmonix. DropMix, its game assets and music belong to their respective rights holders.

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)
