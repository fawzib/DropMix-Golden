# How the offline build works

[Builder.java](../builder/Builder.java) is the build entry point. On both platforms the bundled Java runtime compiles it directly from source. The normal build has no Python dependencies or network steps.

1. Check the SHA-256 hashes of the original APK and compiler tools. Compile [Prepare.java](../launcher/Prepare.java) with Java 8 compatibility and convert it to `classes2.dex` with D8.
2. Read [layout.tsv](../builder/layout.tsv). Each row gives the source, ZIP compression method, expected SHA-256 and path of an APK entry. The builder copies 232 entries from the original APK, applies 146 entries from the compatibility patch, edits two ARM64 libraries and adds the newly compiled installer.
3. Join the three parts of the expansion in memory. Check its SHA-256 and stream it with the [ordered card list](../builder/cards.txt) into an uncompressed `assets/dropmix.pack` entry. The pack contains a big-endian file count followed by the name, byte length, CRC32 and bytes of each file. The completed pack must match the reference SHA-256.
4. Align stored entries to four bytes. Android extracts the compressed native libraries at install time. Sign locally and verify the signature and SHA-256 of all 382 payload entries. Only then replace `output/DropMix-Golden.apk`. The signing files stay under `keys/`.

## Compatibility patch

The original Unity project is unavailable. The repository includes the specific binary changes for the supplied APK. [patch.zip](../builder/patch.zip) holds the rebuilt manifest, primary DEX, Android resource table, 72 compiled Android resources and 71 changed Unity data segments. It contains no card library, OBB, signing material or finished APK. The builder checks every entry against the reference after reading it and again after signing.

[patches.py](patches.py) records the transformations used to create the reference. The Android service callback is adapted from [PlayLink Patch](https://github.com/SulidSanke/PlayLink_Patch/blob/ca9baa582f4c4c5b735dc7a5c30c0e5b66fd38f1/patch_android.py). The two ARM64 high-memory edits follow that project's Unity fix. The font conversion preserves each atlas’s alpha channel and checks the other Unity objects for changes. The build applies the native edits directly in Java using the original instruction bytes as guards.

### Maintaining the reference

The following steps are only for developers changing the compatibility patch. The end-user scripts already include the reviewed patch.

- The reference was decoded and rebuilt with [Apktool 3.0.3](https://apktool.org/). The functions in [patches.py](patches.py) update the decoded manifest, smali, ARM64 libraries and font textures. [UnityPy](https://github.com/K0lb3/UnityPy) was used to read and rewrite the Unity textures.
- To export a reviewed reference APK’s changes, run `python tools/make_patch.py path/to/reviewed.apk` with Python 3.11+ from the repository root. This regenerates the patch, layout and card list locally. Review the diff before committing. Never commit the reference APK or private keys.
- When editing the installer, review the compiled `classes2.dex` and update its reference hash in the layout. The builder intentionally rejects unreviewed changes to the shipped payload.
- [GitHub Actions](../.github/workflows/check.yml) runs the same full build and signature checks on Windows and Linux. Each runner generates a disposable key. No APK or signing key is published by the workflow.
