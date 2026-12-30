# DG01 · C3410 firmware revision experiment

DG01 is a local build of PR03 that reports `C3410_CSR_GTR_DG01` over Bluetooth. Both suffixes occupy four bytes. The original service data in the image still contains `PR03`. During startup, [get_database](stock_c/link.c) changes the last two packed words of the Firmware Revision String (0x2A26) in RAM before registering the 281-word GATT table. The operation is idempotent.

[clear_counts](stock_c/reader.c) clears the last three contiguous 350-word card stacks with one 1,050-word call. This makes room for the larger getter. The reader status words, five counts and card ranges retain their PR03 behavior in the offline replay. No writer, new card support or GD01 code is included.

Keep just the latest verified image and its source here. Update this folder in place for each revision.

## Rebuild offline

From the NFC checkout, use the [locked layout workflow](../baselines/PR03/README.md#new-or-larger-xap-functions). Keep the stock sources and lock intact. The compiler accepts only source and review files. Stage those files in a temporary folder so the current image stays in place during checks.

```powershell
.\tools\build_firmware.ps1 -Mode Stock -CheckOnly
$v = New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
Copy-Item -Path .\firmware\custom\stock_c, .\firmware\custom\changes.json, .\firmware\custom\README.md -Destination $v.FullName -Recurse
.\tools\build_layout.ps1 -Mode Compare -Variant $v.FullName
```

Check the diff, layout, transfer ranges and both names in [changes.json](changes.json). The reviewed ID below applies only to this exact source and tool set. Stop and review any drift before packaging.

```powershell
$id = '613607a1af4914b6943761349df7a6b2eaaa001121a84ef5499dcea4c24d88dd'
.\tools\build_layout.ps1 -Mode Custom -Variant $v.FullName -Review $id -CheckOnly
.\tools\build_layout.ps1 -Mode Custom -Variant $v.FullName -Review $id
```

The last command saves a local `C3410_CUSTOM_experimental.img` under the printed run directory. Pass that file to `python -B tools/test_dg01.py` to replay both changed routines. The test checks the complete image digest, both registrations, all 281 table words, the stack, five card buffers and adjacent guards. Keep generated files outside Git.

| Verified property | DG01 |
| --- | --- |
| File | 305,427 bytes |
| File SHA-256 | `419b387083ad15617368c2b9b1f3c8408b3fd9416af73d8cbb78b7567f897c06` |
| Binary transfer | 38,176 bytes |
| Transfer SHA-256 | `bb1fda8bc71bca2fb546c99759f17595f9c8b8dfe1bb1a201423b163bfd74e4e` |

## Version handling

The app decides whether an update is newer. [Golden's Android comparison](../../tools/firmware_versions.c) accepts the C3410 prefix with a decimal PR revision or a two-digit DG revision. The DG family ranks above PR. Within a family the greater number wins. The manual stock selection remains separate. The stock app still uses its original PR-only rule.

## Development APK input

After verifying the saved file, copy it to `firmware/custom/C3410_CSR_DG01_update.img` in the NFC checkout. This local input is ignored by Git. The [Android builder](../../builder/Builder.java) requires the reviewed digest above and packages only its bytes as `assets/firmware/custom.img`. Stock remains the PR03 TextAsset in Unity. The [Firmware screen](../../launcher/Firmware.java) checks the Custom asset again before offering installation.

No phone or physical board was updated. Hardware boot, timing, loader acceptance and independent recovery remain unverified. Keep the working board on PR03.
