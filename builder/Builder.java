import java.io.*;
import java.nio.file.*;
import java.security.*;
import java.time.LocalDateTime;
import java.util.*;
import java.util.zip.*;
import static java.nio.charset.StandardCharsets.*;
import static java.nio.file.StandardCopyOption.*;
import static java.nio.file.StandardOpenOption.CREATE_NEW;

/** Offline builder for the version 21 debug APK. Run from the repository root. */
public class Builder {
    static final Path INPUT = Path.of("input");
    static final Path APK = INPUT.resolve("DropMix_1.9.0_dbg-sig.apk");
    static final Path CARDS = INPUT.resolve("android/data/com.hasbro.dropmix/files/CardAssets");
    static final String MAIN = "main.21.com.hasbro.dropmix.obb";
    static final String PACK = "assets/dropmix.pack";
    static final String PACK_HASH = "c285d280456f9f45835bf2cdeee09916f4b7c60940eb7b1713720ee12d0568ac";
    static final String RELEASE_CERT = "351533df78c5c88abe4ee5d0ceba0eeb6d67ed827d9e6b82d40fbb5fc9645ef7";
    enum Mode {
        RELEASE("DropMix-Golden.apk"),
        LOCAL("DropMix-Golden-local.apk"),
        SIGNING_INPUT("DropMix-Golden.unsigned");

        final Path output;
        Mode(String name) { output = Path.of("output", name); }
    }
    static final Path KEYS = Path.of("keys");
    static final boolean WINDOWS = File.separatorChar == '\\';
    static final HexFormat HEX = HexFormat.of();
    final Path work;
    final Map<String, String> expected = new LinkedHashMap<>();

    Builder(Path work) { this.work = work; }

    static MessageDigest digest() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException e) { throw new AssertionError(e); }
    }

    static String hash(InputStream in) throws IOException {
        var d = digest();
        try (var stream = new DigestInputStream(in, d)) {
            stream.transferTo(OutputStream.nullOutputStream());
        }
        return HEX.formatHex(d.digest());
    }

    static void check(String name, String actual, String wanted) throws IOException {
        if (!wanted.equals(actual)) throw new IOException("SHA-256 mismatch for " + name
                + ". Expected " + wanted + ", found " + actual + ". Check your extracted copy.");
    }

    static void checkFile(Path file, String wanted) throws IOException {
        check(file.toString(), hash(Files.newInputStream(file)), wanted);
    }

    static String run(String password, String program, String... args) throws Exception {
        var command = new ArrayList<String>();
        command.add(Path.of(System.getProperty("java.home"), "bin",
                program + (WINDOWS ? ".exe" : "")).toString());
        Collections.addAll(command, args);
        var process = new ProcessBuilder(command).inheritIO().redirectOutput(ProcessBuilder.Redirect.PIPE);
        if (password != null) process.environment().put("DROP_KEY_PASS", password);
        var child = process.start();
        String output = new String(child.getInputStream().readAllBytes(), UTF_8);
        System.out.print(output);
        int status = child.waitFor();
        if (status != 0) throw new IOException(program + " exited with code " + status);
        return output;
    }

    Path compileLauncher() throws Exception {
        System.out.println("[1/5] Checking the base APK and compiling the installer and swap menu...");
        checkFile(APK, "28581557a6840c7f09770bab5d13b7c88326be7b0c7b7f22b4568e87e037eb5c");
        checkFile(Path.of("vendor/d8.jar"), "4097ff9c46c185c6e7214da7fe9b1befb5adeea5cc9ca349270e0249904f9240");
        checkFile(Path.of("vendor/android-stubs.jar"), "6640ad706fcad2a8374c704255e1828773ef874ed13193c1f4dd59d1498fdc3e");
        checkFile(Path.of("vendor/apksigner.jar"), "3716d9311e55d2b0918a2fd9d54ba9e406c5f6abeea700b287f11259bc163dec");
        String classes = Files.createDirectory(work.resolve("classes")).toString();
        String jar = work.resolve("installer.jar").toString();
        String stubs = "vendor/android-stubs.jar";
        // Signing happens before tagging, and offline builds have no Git history.
        String tag = Files.readString(Path.of("VERSION"), US_ASCII).strip();
        if (!tag.matches("[0-9]+[.][0-9]+([.][0-9]+)?"))
            throw new IOException("VERSION must contain a numeric X.Y or X.Y.Z release tag.");
        // Two directory listings cover every card image, audio index and
        // song folder without opening thousands of individual files on SD.
        var names = new LinkedHashSet<String>();
        for (String path : Files.readAllLines(Path.of("builder/cards.txt"), US_ASCII)) {
            int slash = path.indexOf('/', path.indexOf('/') + 1);
            names.add(slash < 0 ? path : path.substring(0, slash));
        }
        String inventory = String.join("\n", names).replace("\\", "\\\\").replace("\"", "\\\"").replace("\n", "\\n");
        Path config = Files.writeString(work.resolve("BuildConfig.java"),
                "package com.hasbro.dropmix.preservation;\n" +
                "final class BuildConfig { static final String RELEASE_TAG = \"" + tag + "\"; " +
                "static final String RELEASE_CERT = \"" + RELEASE_CERT + "\"; " +
                "static final String CARD_ENTRIES = \"" + inventory + "\"; " +
                "static final String PACK_HASH = \"" + PACK_HASH + "\"; }\n", US_ASCII);
        run(null, "javac", "-encoding", "UTF-8", "--release", "8", "-classpath", stubs,
                "-d", classes, config.toString(), "launcher/Prepare.java", "launcher/Library.java", "launcher/Swaps.java",
                "launcher/CardArt.java", "launcher/CardStorage.java", "launcher/Golden.java", "launcher/About.java",
                "launcher/SaveBackup.java", "launcher/Backups.java",
                "launcher/BoardCheck.java", "launcher/BoardReport.java", "launcher/BoardWriter.java", "launcher/AppLog.java",
                "launcher/Firmware.java",
                "launcher/Release.java", "launcher/Updater.java");
        run(null, "jar", "cf", jar, "-C", classes, ".");
        run(null, "java", "-Xmx512m", "-cp", "vendor/d8.jar", "com.android.tools.r8.D8",
                "--min-api", "21", "--lib", stubs, "--output", work.toString(), jar);
        return work.resolve("classes.dex");
    }

    static byte[] read(ZipFile z, String name) throws IOException {
        ZipEntry e = z.getEntry(name);
        if (e == null) throw new IOException("Missing " + name + " in " + z.getName());
        try (var in = z.getInputStream(e)) { return in.readAllBytes(); }
    }

    static void edit(byte[] data, int at, String before, String after) throws IOException {
        byte[] replacement = HEX.parseHex(after);
        if (before.length() != after.length() || !before.equals(HEX.formatHex(data, at, at + replacement.length)))
            throw new IOException("Unexpected native instruction at " + Integer.toHexString(at));
        System.arraycopy(replacement, 0, data, at, replacement.length);
    }

    static byte[] patchNative(byte[] data, String name) throws IOException {
        switch (name) {
            case "lib/arm64-v8a/libunity.so" -> {
                // Share the allocator layout changes with the reference exporter.
                for (String row : Files.readAllLines(Path.of("builder/unity-arm64.tsv"))) {
                    if (row.startsWith("#")) continue;
                    String[] parts = row.split("\t");
                    edit(data, Integer.parseInt(parts[0], 16), parts[1], parts[2]);
                }
            }
            case "lib/arm64-v8a/libfmod.so" ->
                // Check the ARM64 ASIMD feature bit instead of the ARMv7 NEON bit.
                edit(data, 0xdbe98, "d57b0094a0002037e003132a", "d57b0094a0000837e003132a");
            // In PlayGamesClientFactory, fall through to DummyClient on both ABIs.
            // It completes the sign-in callback with false without opening Google UI.
            case "lib/arm64-v8a/libil2cpp.so" -> edit(data, 0x151c8e4, "40020036", "1f2003d5");
            case "lib/armeabi-v7a/libil2cpp.so" -> edit(data, 0x12ac208, "1200001a", "00f020e3");
            default -> throw new IOException("Unrecognized library " + name);
        }
        return data;
    }

    static long crc(byte[] bytes) {
        CRC32 crc = new CRC32();
        crc.update(bytes);
        return crc.getValue();
    }

    static final class Position extends FilterOutputStream {
        long n;
        Position(OutputStream target) { super(target); }
        public void write(int b) throws IOException { out.write(b); n++; }
        public void write(byte[] b, int start, int len) throws IOException {
            out.write(b, start, len);
            n += len;
        }
    }

    // Reproduce apksigner's 0xd935 alignment field in every stored local header.
    // The field contains a 2-byte alignment value followed by up to 3 pad bytes.
    static ZipEntry entry(String name, int method, long pos, long size, long crc) {
        ZipEntry e = new ZipEntry(name);
        e.setTimeLocal(LocalDateTime.of(2020, 1, 1, 0, 0));
        e.setMethod(method);
        if (method == ZipEntry.STORED) {
            e.setSize(size);
            e.setCompressedSize(size);
            e.setCrc(crc);
            int pad = (int) (-(pos + 30 + name.getBytes(UTF_8).length + 6) & 3);
            byte[] extra = new byte[6 + pad];
            extra[0] = 0x35;
            extra[1] = (byte) 0xd9;
            extra[2] = (byte) (2 + pad);
            extra[4] = 4;
            e.setExtra(extra);
        }
        return e;
    }

    static void record(DataOutputStream out, String name, byte[] data) throws IOException {
        out.writeUTF(name);
        out.writeInt(data.length);
        out.writeInt((int) crc(data));
        out.write(data);
    }

    static byte[] expansion() throws IOException {
        byte[] data = new byte[132034776];
        int offset = 0;
        for (int i = 1; i <= 3; i++) {
            Path part = INPUT.resolve("android/obb/com.hasbro.dropmix/" + MAIN + ".00" + i);
            int count = Math.min(48 * 1024 * 1024, data.length - offset);
            try (var in = Files.newInputStream(part)) {
                if (in.readNBytes(data, offset, count) != count || in.read() != -1)
                    throw new IOException("Wrong part size: " + part);
            }
            offset += count;
        }
        check(MAIN, HEX.formatHex(digest().digest(data)),
                "84a6d7b79ff0ee3d815b01b4088f75cc02369f06ac3b15fe664e2773bf388f25");
        return data;
    }

    void addContent(ZipOutputStream zip, long pos) throws IOException {
        System.out.println("[3/5] Joining the expansion and packing the card library...");
        var cards = Files.readAllLines(Path.of("builder/cards.txt"), US_ASCII);
        if (cards.size() != 9937 || new HashSet<>(cards).size() != cards.size())
            throw new IOException("Incomplete or duplicate card file list.");
        zip.putNextEntry(entry(PACK, ZipEntry.STORED, pos, 683099705L, 0xb92f98f1L));
        MessageDigest d = digest();
        var out = new DataOutputStream(new BufferedOutputStream(new DigestOutputStream(zip, d), 262144));
        out.writeInt(1 + cards.size());
        record(out, MAIN, expansion());
        int n = 0;
        for (String name : cards) {
            if (!(name.startsWith("card_art/") || name.startsWith("card_audio/"))
                    || name.contains("..") || name.contains("\\") || name.contains(":"))
                throw new IOException("Invalid card path: " + name);
            Path file = CARDS.resolve(name);
            if (!Files.isRegularFile(file, LinkOption.NOFOLLOW_LINKS))
                throw new IOException("Missing card file: " + name);
            record(out, name, Files.readAllBytes(file));
            if (++n % 1000 == 0 || n == cards.size())
                System.out.println("      " + n + " / " + cards.size());
        }
        out.flush();
        check(PACK, HEX.formatHex(d.digest()), PACK_HASH);
        zip.closeEntry();
        expected.put(PACK, PACK_HASH);
    }

    // Apply board support to the verified compatibility patch in both signing modes.
    byte[] patchBoard(String name, byte[] data) throws IOException {
        String result = null;
        boolean selected = false;
        for (String line : Files.readAllLines(Path.of("builder/board.tsv"))) {
            if (line.startsWith("#")) continue;
            String[] fields = line.split("\t");
            if (fields.length == 2) {
                selected = fields[0].equals(name);
                if (selected) result = fields[1];
            } else if (selected) {
                int at = Integer.parseInt(fields[0], 16);
                if (fields[1].equals("-")) {
                    byte[] insert = fields[2].startsWith("+") ? new byte[Integer.parseInt(fields[2].substring(1))]
                            : HEX.parseHex(fields[2]);
                    byte[] larger = new byte[data.length + insert.length];
                    System.arraycopy(data, 0, larger, 0, at);
                    System.arraycopy(insert, 0, larger, at, insert.length);
                    System.arraycopy(data, at, larger, at + insert.length, data.length - at);
                    data = larger;
                } else edit(data, at, fields[1], fields[2]);
            }
        }
        if (result == null) throw new IOException("Missing board patch for " + name);
        check(name, HEX.formatHex(digest().digest(data)), result);
        expected.put(name, result);
        return data;
    }

    Path assemble(Path launcher, Mode mode) throws Exception {
        System.out.println("[2/5] Applying compatibility changes and aligning Android resources...");
        Path folder = Path.of("firmware/custom");
        String version = Files.readString(folder.resolve("VERSION"), US_ASCII).strip();
        if (!version.matches("DG[0-9]{2}")) throw new IOException("Invalid firmware/custom/VERSION");
        String file = "C3410_CSR_" + version + "_update.img";
        String sum = Files.readString(folder.resolve("firmware.sha256"), US_ASCII).strip();
        if (!sum.matches("[0-9a-f]{64}  " + java.util.regex.Pattern.quote(file)))
            throw new IOException("Rebuild and verify custom firmware for " + version);
        Path unsigned = work.resolve("unsigned.apk");
        long payloadEnd;
        try (ZipFile base = new ZipFile(APK.toFile());
             ZipFile patch = new ZipFile("builder/patch.zip");
             var position = new Position(new BufferedOutputStream(Files.newOutputStream(unsigned)));
             var zip = new ZipOutputStream(position)) {
            for (String line : Files.readAllLines(Path.of("builder/layout.tsv"))) {
                String[] fields = line.split("\t", 4);
                String name = fields[3];
                int method = Integer.parseInt(fields[1]);
                byte[] data = switch (fields[0]) {
                    case "base" -> read(base, name);
                    case "patch" -> read(patch, name);
                    case "native" -> patchNative(read(base, name), name);
                    case "launcher" -> Files.readAllBytes(launcher);
                    // The factory TextAsset remains in Unity. Source the independent
                    // Custom entry from a reviewed C build, preserving its CRLF bytes.
                    case "firmware" -> {
                        if (name.equals("assets/firmware/custom.img")) {
                            fields[2] = sum.substring(0, 64);
                            yield Files.readAllBytes(folder.resolve(file));
                        }
                        if (!name.equals("assets/firmware/custom.sha256"))
                            throw new IOException("Unexpected firmware entry " + name);
                        byte[] manifest = (sum + "\n").getBytes(US_ASCII);
                        fields[2] = HEX.formatHex(digest().digest(manifest));
                        yield manifest;
                    }
                    default -> throw new IOException("Unexpected source for " + name);
                };
                check(name, HEX.formatHex(digest().digest(data)), fields[2]);
                if (name.equals("AndroidManifest.xml") || name.endsWith("/libil2cpp.so")
                        || name.endsWith("/global-metadata.dat"))
                    data = patchBoard(name, data);
                else expected.put(name, fields[2]);
                zip.putNextEntry(entry(name, method, position.n, data.length, crc(data)));
                zip.write(data);
                zip.closeEntry();
            }
            if (expected.size() != 383 || !expected.containsKey("assets/firmware/custom.img")
                    || !expected.containsKey("assets/firmware/custom.sha256"))
                throw new IOException("Incomplete APK layout.");
            addContent(zip, position.n);
            payloadEnd = position.n;
        }
        if (mode == Mode.LOCAL) return sign(unsigned);
        if (mode == Mode.SIGNING_INPUT) {
            System.out.println("[4/5] Preparing input for the private release signer...");
            return unsigned;
        }

        System.out.println("[4/5] Reproducing the signed GitHub release...");
        // Replace only the generated ZIP directory. The release tail contains
        // public signatures, padding and the release's original directory.
        try (var out = new RandomAccessFile(unsigned.toFile(), "rw")) {
            out.setLength(payloadEnd);
            out.seek(payloadEnd);
            out.write(Files.readAllBytes(Path.of("builder/release-tail.bin")));
        }
        String release = Files.readString(Path.of("builder/release.sha256"), US_ASCII).strip();
        if (!release.matches("[0-9a-f]{64}  DropMix-Golden[.]apk"))
            throw new IOException("Invalid release checksum file.");
        checkFile(unsigned, release.substring(0, 64));
        return unsigned;
    }

    void initKey() throws Exception {
        Files.createDirectories(KEYS);
        Path store = KEYS.resolve("preservation.p12");
        Path secret = KEYS.resolve("signing.password");
        if (Files.exists(store) || Files.exists(secret))
            throw new IOException("Refusing to replace existing signing files.");
        byte[] random = new byte[32];
        new SecureRandom().nextBytes(random);
        String pass = HEX.formatHex(random);
        Path fresh = work.resolve("preservation.p12");
        run(pass, "keytool", "-genkeypair", "-storetype", "PKCS12", "-keystore", fresh.toString(),
                "-storepass:env", "DROP_KEY_PASS", "-alias", "preservation", "-keyalg", "RSA",
                "-keysize", "3072", "-validity", "10000", "-dname", "CN=Local DropMix Preservation");
        Files.writeString(secret, pass, US_ASCII, CREATE_NEW);
        Files.move(fresh, store);
        System.out.println("Personal key created. Back up keys/ privately before using --local.");
    }

    Path sign(Path unsigned) throws Exception {
        System.out.println("[4/5] Signing a personal build with the existing local key...");
        Path store = KEYS.resolve("preservation.p12");
        Path secret = KEYS.resolve("signing.password");
        Path signed = work.resolve("signed.apk");
        run(Files.readString(secret, US_ASCII).strip(), "java", "-Xmx640m", "-jar", "vendor/apksigner.jar",
                "sign", "--ks", store.toString(), "--ks-pass", "env:DROP_KEY_PASS",
                "--v4-signing-enabled", "false", "--out", signed.toString(), unsigned.toString());
        return signed;
    }

    static void verifySignature(Path file, boolean release) throws Exception {
        String report = run(null, "java", "-Xmx640m", "-jar", "vendor/apksigner.jar", "verify",
                "--verbose", "--print-certs", file.toString());
        if (release) {
            var lines = report.lines().toList();
            if (!lines.contains("Number of signers: 1") ||
                    !lines.contains("Signer #1 certificate SHA-256 digest: " + RELEASE_CERT))
                throw new IOException("Wrong release signer. Keep the original DropMix Golden signing key.");
        }
    }

    void verify(Path file, Mode mode) throws Exception {
        System.out.println("[5/5] Verifying the build and every packaged file...");
        if (mode != Mode.SIGNING_INPUT) verifySignature(file, mode == Mode.RELEASE);
        try (var apk = new ZipFile(file.toFile())) {
            if (apk.getEntry(PACK).getMethod() != ZipEntry.STORED)
                throw new IOException("Unexpected compression for " + PACK);
            for (var e : Collections.list(apk.entries())) {
                if (e.getName().startsWith("META-INF/")) continue;
                String wanted = expected.remove(e.getName());
                if (wanted == null) throw new IOException("Unexpected APK entry: " + e.getName());
                check(e.getName(), hash(apk.getInputStream(e)), wanted);
            }
            if (!expected.isEmpty()) throw new IOException("Missing APK entries: " + expected.keySet());
        }
        Files.createDirectories(mode.output.getParent());
        Files.move(file, mode.output, REPLACE_EXISTING);
        String message = switch (mode) {
            case RELEASE -> "Ready";
            case LOCAL -> "Personal build only. Do not distribute as a release";
            case SIGNING_INPUT -> "Unsigned input for private signing only. Do not install or upload";
        };
        System.out.println("\n" + message + ": " + mode.output.toAbsolutePath());
        System.out.println("SHA-256: " + hash(Files.newInputStream(mode.output)));
    }

    static void build(String option) throws Exception {
        Path work = Files.createTempDirectory(Path.of(".cache"), "build-");
        try {
            Builder b = new Builder(work);
            if (option.equals("--init-key")) {
                b.initKey();
                return;
            }
            Mode mode = switch (option) {
                case "" -> Mode.RELEASE;
                case "--local" -> Mode.LOCAL;
                case "--release-input" -> Mode.SIGNING_INPUT;
                default -> throw new IOException("Unknown build option: " + option);
            };
            if (mode == Mode.LOCAL && (!Files.isRegularFile(KEYS.resolve("preservation.p12")) ||
                    !Files.isRegularFile(KEYS.resolve("signing.password"))))
                throw new IOException("Restore both original signing files in keys/. " +
                        "Use --init-key only for a new personal fork.");
            b.verify(b.assemble(b.compileLauncher(), mode), mode);
        } finally {
            try (var tree = Files.walk(work)) {
                for (Path p : tree.sorted(Comparator.reverseOrder()).toList()) Files.deleteIfExists(p);
            }
        }
    }

    public static void main(String[] args) {
        try {
            if (args.length > 1) throw new IOException("Use only one build option at a time.");
            build(args.length == 1 ? args[0] : "");
        }
        catch (Exception ex) {
            System.err.println("\nBuild stopped: " + ex);
            for (var cause : ex.getSuppressed()) System.err.println("  " + cause);
            System.exit(1);
        }
    }
}
