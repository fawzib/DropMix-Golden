# DropMix Golden

Keep every change tiny and focused. Reuse existing code, touch only what the request requires and skip unrelated cleanup, new abstractions and speculative features.

Keep the relevant wiki guide current when behavior changes. Explain non-obvious decisions and constraints in comments beside the code they govern. Use Git history to trace changes and the engineering log for firmware test evidence.

## Custom firmware

Use `git worktree list` to find `DropMix-Golden-NFC` on `feature/nfc-stage2`. **Edit firmware only in `firmware/custom/` in that checkout.** Use this one folder for every DG revision. Read its `README.md` and `changes.json` first. Check for local changes. The GD01 writer experiment is separate.

- Before editing a DG routine, compare it and its callers with the original PR03 code in `firmware/stock_c/` and the last working DG build. Reuse the stock flow where possible. Check that new work stays out of normal gameplay and explain any added calls or memory use.
- Make the smallest necessary change. Edit the existing custom file in place. If it is missing, copy just that file from `firmware/stock_c/` directly into `firmware/custom/` under the same name. Keep both folders flat. Unchanged files come from stock. Keep stock, tools and Android code read-only for firmware work.
- Change the custom revision **only** in `firmware/custom/VERSION`. Use `DG` followed by two digits. The root `VERSION` is the app release tag. Keep PR03 fixed.
- Follow `firmware/custom/README.md`. Keep `changes.json` accurate. Compare, review the diff and layout, then run Custom with the reviewed ID and `-CheckOnly` before saving. Never skip the stock checks.
- The verified layout build updates the Bluetooth revision, `C3410_CSR_DGxx_update.img` and `firmware.sha256`. Keep only the latest image here, outside Git. Track the checksum. Never edit it by hand or create version folders. Keep run history in `%LOCALAPPDATA%/DropMix-Golden/firmware-builds/`.
- The APK builder uses the same firmware version and checksum. Keep `assets/firmware/custom.img` fixed. A version bump needs no path, Java, layout or test edits. Rebuild the firmware if the APK check reports a mismatch.

## Board firmware and NFC work

For separate NFC writer work, read `NFC-ENGINEERING.local.md` when present. Locate `feature/nfc-stage2` with `git worktree list`. Check for uncommitted and untracked work. In that checkout read `firmware/README.md` and the newest `firmware/ENGINEERING.md` entries before editing. Keep gameplay and release behavior intact. Update the relevant build or test guide when commands change. Record changes, tests and remaining unknowns in the log, distinguishing hardware observations from simulations.

Keep the verified C3410 PR03 build fixed. In the NFC checkout, read `firmware/baselines/PR03/README.md` and run `uv run --offline firmware/build.py Stock -CheckOnly` before firmware changes. The original C, compiler settings, SDK files, assembly generation, image packager, function digests and factory image are pinned. Never regenerate the lock or relax a stock check to accept custom code. Keep the private Windows profile, device data, proprietary toolchain and candidate images out of Git.

For fixed-size changes that retain the original PR03 layout, run the same script with `Compare -Fixed -Variant <folder>`, inspect the source diff, functions and transfer bytes, and record the intended function names and purpose in `changes.json`. Use `Custom -Fixed -Variant <folder>` to package only those changes. Require the full PR03 comparison, the unchanged data regions and a fresh SDK conversion. Keep the GD01 patch work separate. Record drift, the report location, simulation evidence and outstanding hardware tests in the variant README. Building an image does not authorize a board transfer.

For new or larger XAP functions, use `uv run --offline firmware/build.py Compare` in the NFC checkout. Follow [the layout guide](firmware/baselines/PR03/README.md#new-or-larger-xap-functions). Keep additions small and reuse space freed by shorter C routines. Never assume spare EEPROM or RAM. Inspect the Compare report, including branch destinations, helper bodies, stack frames and padding. List all changed stock ranges in `changes.json` and pass the reviewed ID with `uv run --offline firmware/build.py Custom -Review <id> -CheckOnly`. Keep the board on PR03.

## Release rules

- For installs, previews and updates, supply the release-signed `DropMix-Golden.apk`. Never hand out a personal APK as an update to a GitHub installation. Identify the installed build before providing an update for a legacy test copy.
- Keep package `com.hasbro.dropmix` and the original release certificate. Its SHA-256 is `351533df78c5c88abe4ee5d0ceba0eeb6d67ed827d9e6b82d40fbb5fc9645ef7`. Never change the expected fingerprint to make a build pass. Never generate a replacement release key.
- When the owner requests a release, verify the intended commit on `main`, dispatch [Sign release APK](.github/workflows/sign.yml) as the owner and follow [release signing](tools/README.md#release-signing). Signing proceeds automatically without a separate approval. Never trigger signing on pushes or pull requests. Keep `release-signing` secrets scoped to the signing step. Never put a keystore, password, backup or unsigned file in Git, logs, GitHub assets or CI artifacts.
- Import only the verified APK and its two public reference files from the signing run. For offline recovery, follow the private `RELEASE.local.md` if available. Stop if the original signer is unavailable.
- Before uploading, run the default build and `python tools/export_release.py --verify output/<version>/DropMix-Golden.apk`. Test an in-place update over the previous GitHub APK on a disposable Android emulator without uninstalling or clearing data.
- Upload only the verified versioned APK to a draft. Use the [verified publishing workflow](.github/workflows/check.yml) on the tagged main commit. It checks GitHub's uploaded digest against the rebuilt APK before publishing. Never bypass a failed check by publishing manually.

## README and wiki

- Before finishing a change, check the [live wiki](https://github.com/fawzib/DropMix-Golden/wiki) and README for affected instructions, examples, screenshots and links. Update the pages that need it, including Home and the sidebar when navigation changes.
- Keep the README short and visual. Show the download, real in-game screenshots, setup steps and update warning. Put detailed guides and reference material in the wiki.
- Leave version numbers and release history out of README text. Put announcements, bug fixes and performance notes in GitHub Releases. For new features such as backups or automatic update checks, briefly explain how to use them in the relevant README section.
- Reuse [existing screenshots](docs/screenshots/) in both places. Use relative image paths in the README and raw GitHub URLs pinned to a matching release tag in the wiki. Add descriptive alt text and avoid duplicate image files.
- The wiki has its own Git repository at `https://github.com/fawzib/DropMix-Golden.wiki.git`. Fetch the latest pages before editing, preserve other contributors’ changes and verify published links and images. A push to `main` does not update the wiki.
- Keep public instructions aligned with the released APK. After a release, check the version, download links, screenshots and [verification table](https://github.com/fawzib/DropMix-Golden/wiki/Verify-the-APK#check-the-file) against the published GitHub asset.
