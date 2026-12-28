# DropMix Golden release rules

- For installs, previews and updates, supply the release-signed `DropMix-Golden.apk`. Never hand out a personal APK as an update to a GitHub installation. Identify the installed build before providing an update for a legacy test copy.
- Keep package `com.hasbro.dropmix` and the original release certificate. Its SHA-256 is `351533df78c5c88abe4ee5d0ceba0eeb6d67ed827d9e6b82d40fbb5fc9645ef7`. Never change the expected fingerprint to make a build pass. Never generate a replacement release key.
- For a new binary, follow [release signing](tools/README.md#release-signing) and the private `RELEASE.local.md` if present. Stop if the original signer is unavailable. Never put a keystore, password, backup or unsigned file in Git, logs, GitHub assets or CI artifacts.
- Before uploading, run the default build and `python tools/export_release.py --verify output/<version>/DropMix-Golden.apk`. Test an in-place update over the previous GitHub APK on a disposable Android emulator without uninstalling or clearing data.
- Upload only the verified versioned APK to a draft. Use the [verified publishing workflow](.github/workflows/check.yml) on the tagged main commit. It checks GitHub's uploaded digest against the rebuilt APK before publishing. Never bypass a failed check by publishing manually.
