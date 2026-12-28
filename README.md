# DropMix Golden

[![Windows and Linux build status](https://img.shields.io/github/actions/workflow/status/fawzib/DropMix-Golden/check.yml?branch=main&logo=github&label=CI)](https://github.com/fawzib/DropMix-Golden/actions/workflows/check.yml)
[![Latest release](https://img.shields.io/github/v/release/fawzib/DropMix-Golden?color=d18b22)](https://github.com/fawzib/DropMix-Golden/releases/latest)
[![Android offline APK](https://img.shields.io/badge/Android-offline_APK-669c32?logo=android&logoColor=white)](#install-and-play)
[![Library of 440 cards](https://img.shields.io/badge/library-440_cards-318dcc)](#in-game-card-swaps)

**DropMix Golden brings DropMix 1.9.0 to modern Android.** One APK includes the game expansion, card art and audio. The first time you open it, Golden sets up the library offline and starts the game automatically.

**[Download DropMix Golden 1.2.2](https://github.com/fawzib/DropMix-Golden/releases/download/1.2.2/DropMix-Golden.apk)** (APK, about 752 MB) · [Phone shortcut](https://tinyurl.com/dropmix-golden) · [Release notes and SHA-256](https://github.com/fawzib/DropMix-Golden/releases/tag/1.2.2)

**New in 1.2.2** — Look in the bottom-right corner of [Preparing DropMix](#first-launch) to see the Golden release version. It works offline, even when Android shows the original game's version, **1.9.0**.

[Install and play](#install-and-play) · [First launch](#first-launch) · [Card swaps](#in-game-card-swaps) · [Card previews](#preview-a-card) · [Whole sets](#swap-a-whole-set) · [Saved swaps](#toggle-or-undo-swaps)

[Verify the APK](#verify-the-apk) · [Build offline](#build-the-apk) · [Compatibility fixes](#what-it-fixes) · [Board pairing](#board-pairing) · [Troubleshooting](#troubleshooting) · [Credits](#original-files-and-credits)

[![Buy me a coffee](docs/buy-me-a-coffee.svg)](https://buymeacoffee.com/fawzib)

## Install and play

1. Leave about **3 GB free** on the Android device. Open **DropMix-Golden.apk** in your file manager and follow Android’s prompts.
2. Launch **DropMix**. Keep the app open through [first launch](#first-launch). Once the game opens, you can browse the library and set up swaps offline.
3. To play with a board, turn on Bluetooth and location services. Allow location **while using the app** so DropMix can find the board. You’ll need a compatible DropMix board and physical cards.

**Updating an existing installation?** Keep DropMix installed to preserve your progress and saved swaps. Open the APK signed with the same key and choose **Update**. Android may still show **1.9.0**, the original game’s version.

| Your existing installation | Which APK to use |
| --- | --- |
| GitHub 1.0 through 1.2.1, or a matching rebuild | [Download the 1.2.2 APK](https://github.com/fawzib/DropMix-Golden/releases/download/1.2.2/DropMix-Golden.apk) or use the [default build](#build-the-apk). |
| Earlier `DropMix-Golden-InGame.apk` or a personal test copy | Ask whoever supplied the APK for an update signed with its original key. Keep the installed app and its saves while you check. |
| Your own signed build | [Rebuild with your original key](#personal-builds-and-forks). |

### First launch

**Preparing DropMix** builds the game’s local library from the files inside the APK. It unpacks the game expansion first, then the card art and audio. The percentage tracks how much data has been unpacked. You can do this offline, without copying anything into Android folders.

| Golden unpacks the library | The game opens automatically. Look for **Swaps** on the right. |
| --- | --- |
| [![Preparing DropMix with Golden 1.2.2 in the bottom-right corner](docs/screenshots/first-launch.png)](docs/screenshots/first-launch.png) | [![DropMix home screen with the translucent Swaps button on the right edge in Golden 1.2](docs/screenshots/swaps-button.png)](docs/screenshots/swaps-button.png) |

Golden checks all **9,938 files** before opening the game. When you update from 1.0 or 1.1, allow extra time for a one-time check. Later launches check file sizes and recheck changed files. Golden restores missing or damaged files directly from the APK. If you see **Setup paused**, check that at least **800 MB** is still free and tap **Try again**.

**Collection says 0/420?** That counter tracks the cards you’ve added to your collection. The **Swaps** browser can already show all **440 cards**, including Baffler and Promo.

## In-game card swaps

Choose two cards to exchange their artwork, song, part and **scoring power** in play. The swap works both ways and stays on this device. You can change it inside the game without editing files, rebuilding the APK or restarting.

The game looks up the replacement when you place the card on the board. Golden uses [local audio](tools/README.md#offline-card-audio) for both starter and expansion cards. The updated audio behavior still needs confirmation on a physical board.

### Find two cards

Lift the two cards off the board. Once the library loads, tap **Swaps** on the right edge of the screen, then **Cards**. The floating button is 50% opaque. Drag it up or down if it covers a control. Tap any screenshot in this guide to enlarge it.

- **Search** by song, artist, part, set or printed ID. Try `S01 C004` or `S01C004` for the same card, `Sweets #4` for a card within a set, or `Power 3` for an exact power.
- **All sets** lets you browse 30 sets by symbol and cover. Filter by season or pack type. Your first pick stays selected when you change sets.
- **Tap** a card to choose it. **Hold** a card in the grid or tap a selected card to [preview it](#preview-a-card).

### Preview a card

Match the **set logo and number** on the preview to the card in your hand. For *Chandelier*, look for the Sweets popsicle and **#3 of 15**. The yellow strip shows **Lead** and **Power 3**.

[![Chandelier by Sia, Sweets #3, with its yellow Lead strip, power, song details and illustration credit](docs/screenshots/card-preview.png)](docs/screenshots/card-preview.png)

Tap the card face to [enlarge the artwork](docs/screenshots/card-preview-artwork.png). Tap **Back** to return to the details, then **Choose card** to add it to your pair.

Wild cards list each instrument once. The preview skips any details missing from the catalog. For example, *Hard Light* has no listed key, and *The Thaumaturge* has no listed instrument or year.

| Wild · 24K Magic | FX · The Thaumaturge |
| --- | --- |
| [![24K Magic with a rainbow Wild strip and synth, drums and vocals](docs/screenshots/card-preview-wild.png)](docs/screenshots/card-preview-wild.png) | [![The Thaumaturge with the Rhymer logo, FX power 2 and illustration credit for Shawn Witt](docs/screenshots/card-preview-fx.png)](docs/screenshots/card-preview-fx.png) |

<details>
<summary>See Loop and Beat cards and the enlarged artwork</summary>

| Loop · La Mordidita | Beat · Hard Light |
| --- | --- |
| [![La Mordidita by Ricky Martin with a red Loop strip, horns and E minor key](docs/screenshots/card-preview-loop.png)](docs/screenshots/card-preview-loop.png) | [![Hard Light with a blue Beat strip, drums, 128 BPM and a length of 16 bars](docs/screenshots/card-preview-beat.png)](docs/screenshots/card-preview-beat.png) |

[![Enlarged Chandelier artwork by Lisk Feng with the Back button in the upper right](docs/screenshots/card-preview-artwork.png)](docs/screenshots/card-preview-artwork.png)

</details>

### Compare before and after

Each physical card appears once. **Printed** shows its original song and power. **Plays as** shows what you’ll hear and how it will score with the swap on. Tap either description for a closer look.

An **amber note on each card** shows any change in color or power. Here, **S01 C003** goes from yellow *Chandelier* at power **3** to red *La Mordidita* at power **1**. **S01 C004** gets *Chandelier* and power **3**. You can still swap the cards. Two FX cards can trade powers without a warning.

| 1. Pick Chandelier, then La Mordidita | 2. Check the color and power warnings |
| --- | --- |
| [![Chandelier is selected in the Sweets grid and the second slot is open](docs/screenshots/first-pick.png)](docs/screenshots/first-pick.png) | [![The printed and replacement songs appear beside each card with amber warnings for color and power](docs/screenshots/before-after.png)](docs/screenshots/before-after.png) |

Tap **Swap cards** to save. To replace a pick, tap **Change cards**, then **×** on the card you want to replace. Tap **Close**, then put the cards back on the board. **Lift and replace affected cards after every change** so the game reads them again.

### Swap a whole set

Open **Swaps → Swap sets**. Choose the symbol on your physical set, then the symbol of the set you want to play. Each tile shows the name, cover and card count. To try the example below, choose the **Highness** crown, filter by **Discovery**, then choose the **Dapper** bow tie.

[![Set picker showing the Highness crown alongside set names, covers and filters](docs/screenshots/set-symbols.png)](docs/screenshots/set-symbols.png)

Leave **Show differences** unchecked to scroll through all 15 pairs. The first screenshot shows the bottom of the list, including both FX pairs. Check the box to see only the two pairs that change color. The underlined parts show what changes.

| Show differences off · All 15 pairs | Show differences on · 2 color changes |
| --- | --- |
| [![Highness and Dapper with Show differences unchecked and pairs 13 to 15 visible in the full list](docs/screenshots/set-all-pairs.png)](docs/screenshots/set-all-pairs.png) | [![Highness and Dapper with Show differences checked, showing only the Loop to Lead and Beat to Bass changes](docs/screenshots/set-changes.png)](docs/screenshots/set-changes.png) |

**Swap all 15 pairs** exchanges both complete sets in either view. The checkbox only filters the preview.

All **28 complete sets** have 15 cards. Golden pairs cards of the same color and power first, then matches as many remaining powers as possible. Across all 378 set combinations, **every colored and Wild card keeps its power**.

**FX always pairs with FX** in a set swap. Golden matches equal powers first. For Highness and Dapper, *Flame Out* and *Heart Song* both have power **2**. The remaining pair uses the replacement’s power without a warning. *Roll Up* plays as *Head Rush* at power **2**, and *Head Rush* plays as *Roll Up* at power **3**.

| Set type | Yellow | Red | Blue | Green | Wild | FX |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 8 Discovery sets | 3 | 3 | 3 | 3 | 1 | 2 |
| 20 other complete sets | 2 | 4 | 4 | 2 | 1 | 2 |

**Baffler** (16 cards) and **Promo** (4 cards) are available under **Cards** for individual swaps.

### Toggle or undo swaps

Open **Swaps → Saved**. A whole set gets one switch for all 15 pairs. Tap a card or set symbol to review the match again.

[![Saved swaps with separate switches and Remove buttons for an individual pair and a whole set](docs/screenshots/saved-swaps.png)](docs/screenshots/saved-swaps.png)

| Control | What happens |
| --- | --- |
| **Off** | Play the cards as printed. The pairing stays saved for later. |
| **On** | Use the saved swap again on the next scan. |
| **Remove** | Undo one swap and free its cards. Removing a whole set asks for confirmation. |
| **Restore all** | After confirmation, delete every swap, including disabled ones. Your collection stays intact. |

A card can belong to only one saved swap at a time. If a set is unavailable, **Remove** any saved swap using one of its cards, even if the switch is off.

### Test a swap on your board

Try these two green bass cards in **Freestyle**. You only need one physical card to check its side of the swap. You can choose the other card from the app’s library.

1. With the board clear, open **Swaps → Cards**. Search for `S01C013`, tap *Call Me Maybe*, then search for `S01C027` and tap *Scenario*. [Check the power changes](#compare-before-and-after) and tap **Swap cards**.
2. In [**Saved**](#toggle-or-undo-swaps), switch the pair **Off** and tap **Close**. Place one card in a green slot. Check the artwork in the game and listen to the bass part.
3. Lift the card completely, switch the pair **On**, close the menu and put the **same physical card** back in the same slot. Its artwork and bass part should change together. Tap the card in the game to check that the **Card Information** picture and song title match.
4. Repeat with the switch **Off**. The original artwork and bass part should return. If you have both cards, try the other one too.

| Physical card | Off · As printed | On · Plays as |
| --- | --- | --- |
| Sweets #13 · `S01 C013` | Call Me Maybe · Power 3 | Scenario · Power 2 |
| Highness #12 · `S01 C027` | Scenario · Power 2 | Call Me Maybe · Power 3 |

The screenshots show the **menu on an Android emulator**. The menu keeps the printed artwork visible so you can identify the card in your hand. Check the result in the **live game** after each scan. If the picture or music stays the same, [report what you saw and heard](https://github.com/fawzib/DropMix-Golden/issues/new) with the card IDs, game mode, phone model, Android version and which APK you installed.

### Card information

Tap a card in play to see its artwork, artist, title, key, tempo and instrument. The popup follows the song you hear. In this separate emulator example, *La Mordidita* (`S01 C004`) plays as *Scream & Shout* (`S02 C018`).

[![Card Information showing the artwork and song details for Scream & Shout after the swap](docs/screenshots/card-information.png)](docs/screenshots/card-information.png)

If the full artwork fails to load, the popup uses the card’s [built-in preview](tools/README.md#card-information-artwork). This smaller image works offline and can look a little softer.

## What it fixes

| Problem | What Golden changes |
| --- | --- |
| Google Play Games keeps asking you to sign in when you open Collection or Cards | Golden keeps DropMix signed out, so you can browse locally without choosing a Google profile. Other games are unaffected. |
| Menu icons appear but labels and other text are blank | Converts all nine TextMesh Pro font textures from Alpha8 to RGBA32 so affected devices can display the text. The conversion preserves the shape and opacity of every glyph. |
| Startup stalls at the splash screen with FMOD error 41 | Corrects how the ARM64 audio engine checks for CPU support so FMOD can initialize. The original mixer and card audio stay intact. |
| Unity crashes when Android connects to a service | Uses [SamuelZoladz’s callback fix](https://github.com/SulidSanke/PlayLink_Patch/pull/1) to pass the two arguments that older Unity expects when Android supplies three. |
| Unity stops with a “16GB of memory” error | Golden expands Unity’s ARM64 address table from 5 to 16 entries. The error can occur even on phones with less than 16 GB of RAM because it depends on where Android places allocations. |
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

| APK | SHA-256 |
| --- | --- |
| [Golden 1.2.2 download and default build](builder/release.sha256) | `7b77b00b47c0a3cf08c353e7f6ebc52f43512ebc911fa2ae085249202bd5fac7` |
| [Golden 1.2.1 on GitHub](https://github.com/fawzib/DropMix-Golden/releases/tag/1.2.1) | `462e63a6c877ce44b947e5dff11646f6e317c931cfaa953e3bd3f174ca152618` |
| [Golden 1.2 on GitHub](https://github.com/fawzib/DropMix-Golden/releases/tag/1.2) | `1237f896f1860add707bd5778d0104912c1387f546e35fb50068c2c4d7e81a12` |

Personal builds signed with `--local` have a different checksum.

### Check the signer

The offline builder prints the signer details automatically. To check a downloaded APK independently, use [`apksigner` from Android SDK Build Tools](https://developer.android.com/tools/apksigner).

```sh
apksigner verify --verbose --print-certs DropMix-Golden.apk
```

Look for `Verifies` and `Number of signers: 1`. Compare the full `Signer #1 certificate SHA-256 digest` with the fingerprint below. The [public signing certificate](docs/DropMix-Golden.pem) identifies the signer across releases. The file checksum above changes with each new APK.

**Signing certificate SHA-256 for Golden 1.0 through 1.2.2**

```text
351533df78c5c88abe4ee5d0ceba0eeb6d67ed827d9e6b82d40fbb5fc9645ef7
```

If verification fails or a claimed official release has a different checksum or signer, **do not install it**. Get a fresh copy from [GitHub Releases](https://github.com/fawzib/DropMix-Golden/releases).

## Build the APK

**The default build reproduces the signed Golden 1.2.2 APK byte for byte.** The builder uses public signature data and checks the entire APK against the [reference checksum](builder/release.sha256). No private signing key is needed.

1. **Use the complete project folder** for the version you want. For Golden 1.2.2, [download the source ZIP](https://github.com/fawzib/DropMix-Golden/archive/refs/tags/1.2.2.zip) and extract it. Choose a short path such as `C:\DropMix` on Windows. The archive contains nearly 10,000 game files, so extraction can take a few minutes.
2. **Run the script** for your computer. Leave the window open while it compiles, packs and verifies the APK.
3. When you see **Ready**, copy **`output/DropMix-Golden.apk`** to your phone. This is the only file your phone needs.

| Computer | How to start |
| --- | --- |
| Windows 10 or 11, x64 | Double-click **[build.bat](build.bat)** in the extracted folder. |
| Linux, x86-64 with glibc | Open a terminal in the extracted folder and run **`bash build.sh`**. |

Allow about **5 GB free on the computer** for the ZIP, extracted folder, build and result. Windows uses its built-in PowerShell and tar. Linux uses Bash, tar, gzip and standard core utilities. No separate Java, Python, Android SDK, Git, Git LFS, patcher, or game downloads are needed.

### Personal builds and forks

If you installed an older **self-signed** build, keep both files from your original `keys/` folder. Copy them to `keys/` in the new checkout before building. Use `.\build.bat --local` in Windows PowerShell or `bash build.sh --local` on Linux. This mode requires your existing key and writes **`output/DropMix-Golden-local.apk`**. It leaves the GitHub build untouched.

Only for a **new personal fork**, run `.\build.bat --init-key` or `bash build.sh --init-key` once. Back up both files in `keys/` privately, then use `--local`. A new key cannot update an existing installation signed with another key.

Use `--local` for a modified build with its own reviewed [patch and file hashes](tools/README.md#maintaining-the-reference). People who install your APK can update it with later versions you sign with the same key. Share only the APK. [Android checks signing certificates during updates](https://developer.android.com/studio/publish/app-signing#considerations), so a separately signed fork cannot replace a GitHub release in place.

### Offline setup and verification

The [offline builder](builder/Builder.java) checks the base APK, compiles the installer and swap menu, then applies the fixes. Both build modes verify the APK signature and the SHA-256 hashes of all 382 payload entries, including the card library and expansion packed together. The default build stops if the result differs from the signed reference APK.

The [first-launch installer](launcher/Prepare.java) checks the length and CRC of the version 21 expansion, 440 card art files and 9,497 audio and supporting files as it unpacks them. It marks setup complete only after all 9,938 files pass. If setup stops early, reopen the app to retry. Golden keeps verified files and repairs individual entries. You can check the repair count with [the setup log](tools/README.md#first-launch-installer).

### Android 16 and 17

On an Android 16 emulator, Golden 1.2.2 updated the GitHub 1.2.1 installation in place. The original installation time and a test file in the app’s data folder survived the update. The earlier update from 1.2 to 1.2.1 passed the same checks.

On Android 17 emulators, both the default and locally signed 1.2 APKs updated their matching 1.1 installations and reused the game files. The swap interface was checked at 1440 × 720 and 1480 × 924.

Golden 1.1 reached readable menus on **Android 16 and 17 emulators** with ARM64 translation and 4 KB memory pages. Android 17 testing included offline startup and the collection screens. On Android 16 the app reused installed content after relaunch. These tests do not establish support for every GPU, native 16 KB device or physical board.

Before the address table change, startup failed twice on Android 17 with Unity’s “16GB of memory” error. The [ARM64 regression test](tools/test_unity.py) reproduces the failure in Golden 1.0 and verifies that the expanded table handles the same allocation. With both fixes installed and Google Play services enabled, Collection opened three times on the Android 17 emulator, including once after resuming the game. No profile picker appeared.

Golden keeps Google Play Games signed out. Discontinued online services may remain unavailable.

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
| Android reports a conflicting package | Keep the app installed. Check [which APK to use](#install-and-play) and [verify the download](#verify-the-apk). GitHub installations use the release key. Personal and test builds need their original signer. Uninstalling can erase local saves. |
| First launch was interrupted | Free space, reopen the app and choose **Try again** if prompted. |
| Google Play Games repeatedly asks you to choose a profile | Update to [Golden 1.2.2](https://github.com/fawzib/DropMix-Golden/releases/tag/1.2.2) or rebuild with your original signing files. You can leave your Google Play Games settings unchanged. |
| No Swaps button | Check that you installed Golden 1.2 or later. The button appears when the game finishes loading the card catalog. |
| Saved shows On but the game still shows or plays the original card | Earlier test APKs could miss physical board scans. [Install the matching update](#install-and-play) and [compare Off and On using the same card](#test-a-swap-on-your-board). |
| The replacement appears but stays silent or asks to download | [Update DropMix Golden](#install-and-play), fully close the app and reopen it from the launcher. Let the file check finish, then lift and replace the card. You can keep your saved swaps. If it still happens, note the two card IDs and game mode. |
| Blank text or a crash remains | [Report your device model, Android version and affected screen](https://github.com/fawzib/DropMix-Golden/issues/new). Remove personal paths and identifiers. Never attach your signing files. |

## Original files and credits

**DropMix Golden is developed and maintained by [Fawzi](https://github.com/fawzib).** Work on Golden includes the DropMix font conversion, ARM64 FMOD correction, Android permission changes, integration of the Unity fixes, offline builder, first-launch installer and in-game swaps.

- **Unity fixes.** [SamuelZoladz](https://github.com/SamuelZoladz) contributed the service callback fix to [SulidSanke’s PlayLink Patch](https://github.com/SulidSanke/PlayLink_Patch/tree/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1). Golden uses that callback code. [SulidSanke](https://github.com/SulidSanke) developed the high-memory workaround used in Golden 1.0. The [current implementation](tools/README.md#arm64-address-table) expands DropMix’s address table.
- **Preserved game files.** DarleneX uploaded [DropMix Debug](https://archive.org/details/dropmix-debug) to the Internet Archive and credits Jerrith and Narrik Synthfox for help with the Android package. Thanks to the DropMix preservation community for keeping the game and card library available. The [input inventory](input/README.md) lists the included files and checksums.
- **Tools.** [Apktool](https://apktool.org/) and [UnityPy](https://github.com/K0lb3/UnityPy) helped prepare the compatibility patch. See the [bundled tool credits](vendor/README.md) for Eclipse Temurin and the Android build tools.

This is an unofficial community preservation project, independent of Hasbro and Harmonix. DropMix, its game assets and its music belong to their respective rights holders.
