# Original DropMix files

The [DropMix Debug collection on the Internet Archive](https://archive.org/details/dropmix-debug) supplied the original DropMix 1.9.0 debug APK and the card files used as the base for this project. The expansion and card library came from that collection’s `android.7z`. **These inputs are already included.** The link documents their origin.

| Input | Where to find it |
| --- | --- |
| Unmodified 1.9.0 debug APK (version code 21) | [DropMix_1.9.0_dbg-sig.apk](DropMix_1.9.0_dbg-sig.apk) |
| Expansion | [Three consecutive parts](android/obb/com.hasbro.dropmix/) of `main.21.com.hasbro.dropmix.obb` |
| 440 card art files | [card_art](android/data/com.hasbro.dropmix/files/CardAssets/card_art/) |
| 9,497 audio and supporting files | [card_audio](android/data/com.hasbro.dropmix/files/CardAssets/card_audio/) |

The builder joins parts `.001`, `.002` and `.003` in memory. The first two parts each contain 48 MiB. Splitting the 132,034,776-byte OBB keeps it within GitHub’s individual file limit. Do not rename or unzip the parts. The extracted library retains the original folder structure and filenames.

The original archive included device caches and player-specific files. Only the expansion and CardAssets tree are used. The local install creates its own application data.

## What you see in DropMix Golden

On [first launch](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch), **Preparing DropMix** unpacks the expansion and 9,937 card files from the APK. The phone needs only `DropMix-Golden.apk`. Leave the files in this folder on the build computer.

The [in-game browser](https://github.com/fawzib/DropMix-Golden/wiki/Card-library#find-a-card) shows 440 cards across 30 sets. Hold a card to [preview its artwork and song details](https://github.com/fawzib/DropMix-Golden/wiki/Card-library#preview-a-card). You can [swap a complete set](https://github.com/fawzib/DropMix-Golden/wiki/Set-swaps) using any two of the 28 sets with 15 cards each. The 16 Baffler cards and 4 Promo cards are available individually.

Swaps leave the original files intact. For example, the [Sweets and Highness walkthrough](https://github.com/fawzib/DropMix-Golden/wiki/Board-pairing#test-a-swap-in-freestyle) uses two bass cards from this library. The game changes which card it looks up when the board reads a card. Switching the swap off restores the original selection on the next scan.

## SHA-256 values

| File | SHA-256 |
| --- | --- |
| Original APK | `28581557a6840c7f09770bab5d13b7c88326be7b0c7b7f22b4568e87e037eb5c` |
| Original android.7z (provenance only) | `2ad3394a37a3a381d3b8a4f1133d0a31cfbe4be3cfe7b4fd528d879658b5092f` |
| Joined OBB | `84a6d7b79ff0ee3d815b01b4088f75cc02369f06ac3b15fe664e2773bf388f25` |
| Packed expansion and card library | `c285d280456f9f45835bf2cdeee09916f4b7c60940eb7b1713720ee12d0568ac` |

Return to [the build instructions](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline).
