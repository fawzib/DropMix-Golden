# Bundled build tools

Everything used by [the offline build](https://github.com/fawzib/DropMix-Golden/wiki/Build-offline) is stored locally. The launchers check the runtime archive’s SHA-256 before unpacking it. The Java builder checks the three JARs before using them.

The default build produces `DropMix-Golden.apk` and the personal build produces `DropMix-Golden-local.apk`. Both include the same [first-launch installer](https://github.com/fawzib/DropMix-Golden/wiki/Install-and-update#first-launch) and [swap menu](https://github.com/fawzib/DropMix-Golden/wiki/Card-swaps). During **Preparing DropMix**, the phone unpacks the game files that the computer has already bundled. Players can change swaps without running these tools.

## Java

The two x86-64 runtime images are built with `jlink` from [Eclipse Temurin OpenJDK 17.0.21.1+2](https://github.com/adoptium/temurin17-binaries/releases/tag/jdk-17.0.21.1%2B2) for Windows and Linux. The upstream [source archive](https://github.com/adoptium/temurin17-binaries/releases/download/jdk-17.0.21.1%2B2/OpenJDK17U-jdk-sources_17.0.21.1_2.tar.gz) corresponds to this release. The unmodified modules retain the OpenJDK license, Classpath Exception and third-party notices under `legal/` inside each archive.

The images include the Java compiler, JAR utility, keytool and the runtime modules needed for D8 and APK signing. The options for each platform were as follows.

```sh
jlink --module-path "$JDK/jmods" \
  --add-modules java.base,java.logging,java.xml,java.desktop,java.management,jdk.compiler,jdk.zipfs,jdk.crypto.ec,jdk.unsupported,java.naming,jdk.charsets,jdk.jartool \
  --strip-debug --no-man-pages --no-header-files --compress=2 --output runtime
```

## Android tools

| File | Purpose and origin |
| --- | --- |
| `android-stubs.jar` | Compile-time public API class stubs from Android API 36 revision 2. Only the class entries from `android.jar` are included. No platform resources or OS images are used. |
| `d8.jar` | [D8](https://r8.googlesource.com/r8/) from Build Tools 36.0.0 converts the compiled installer, swap menu, matching logic and art reader into Android bytecode. Its license and dependency notices are in the JAR’s `LICENSE` entry. |
| `apksigner.jar` | [Android Open Source Project APK signer](https://android.googlesource.com/platform/tools/apksig/) from Build Tools 36.0.0 signs and verifies the APK. |

Copyright © The Android Open Source Project and respective contributors. See [Android notices](Android-NOTICE.txt), including the Apache License 2.0. The bundled Java and Android utilities run on the build computer only. They are never copied into the finished APK.
