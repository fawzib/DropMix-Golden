package com.hasbro.dropmix.preservation;

import android.os.Looper;
import java.io.*;
import java.net.URL;
import java.nio.ByteBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

/** Run on a disposable Android emulator with app_process. No APK installation or network needed. */
public final class TestUpdates {
    private static final String DIGEST = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
    private static final String DATA = "{\"tag_name\":\"1.10.0\",\"draft\":false,\"prerelease\":false,"
            + "\"assets\":[{\"name\":\"DropMix-Golden.apk\",\"state\":\"uploaded\",\"size\":3,"
            + "\"digest\":\"sha256:" + DIGEST + "\",\"browser_download_url\":"
            + "\"https://github.com/fawzib/DropMix-Golden/releases/download/1.10.0/DropMix-Golden.apk\"}]}";

    private static void check(boolean value, String description) {
        if (!value) throw new AssertionError(description);
    }

    private static void reject(String data) {
        try {
            check(Release.parse(new StringReader(data), "1.9") == null, "Accepted invalid metadata");
        } catch (IOException | IllegalStateException | NumberFormatException invalid) { /* rejected */ }
    }

    public static void main(String[] args) throws Exception {
        if (Looper.getMainLooper() == null) Looper.prepareMainLooper();
        ByteBuffer shared = ByteBuffer.allocate(4);
        Updater.Launch launch = new Updater.Launch();
        shared.put(0, (byte) 'G');
        check(launch.delay(shared, 1000) > 0 && launch.delay(shared, 50000) > 0, "Catalog fired early");
        shared.put(1, (byte) 1);
        check(launch.delay(shared, 51000) == 5000, "Start delay");
        check(launch.delay(shared, 55999) == 1, "Wait the entire five seconds");
        check(launch.delay(shared, 56000) == 0, "Run once");
        check(launch.delay(shared, 56001) < 0 && launch.delay(shared, 90000) < 0, "Duplicate check");
        check(new Updater.Launch().delay(shared, 90000) == 5000, "New launch");
        check(!Release.newer("1.2.0", "1.2") && !Release.newer("1.2", "1.2.1"), "Missing patch");
        check(Release.newer("1.10", "1.9.9") && Release.newer("2.0", "1.99.99"), "Numeric order");
        Release release = Release.parse(new StringReader(DATA), "1.9");
        check(release != null && release.tag.equals("1.10.0") && release.size == 3, "Valid release");
        check(Release.parse(new StringReader(DATA), "1.10") == null, "Same release");
        check(Release.parse(new StringReader(DATA), "2.0") == null, "Older release");
        for (String bad : new String[]{"", "{}", "[]", "null", "<html>offline", DATA + "{}", DATA.substring(0, 12),
                DATA.replace("1.10.0", "1.10-beta"), DATA.replace("false", "true"),
                DATA.replace("\"draft\":false,", ""), DATA.replace("\"prerelease\":false,", ""),
                DATA.replace("uploaded", "new"), DATA.replace(":3,", ":0,"), DATA.replace(DIGEST, "abcd"),
                DATA.replace("\"digest\"", "\"other\""), DATA.replace("Golden.apk", "Golden-local.apk"),
                DATA.replace("github.com", "example.org"), DATA.replace("/download/1.10", "/download/1.11"),
                DATA.replace("https:", "http:"), DATA.replace("browser_download_url", "url"),
                DATA.replace("]}", "," + DATA.substring(DATA.indexOf("[") + 1))}) {
            reject(bad);
        }
        check(Release.assetHost(new URL("https://release-assets.githubusercontent.com/file")), "CDN");
        check(!Release.assetHost(new URL("http://objects.githubusercontent.com/file")), "HTTP");
        check(!Release.assetHost(new URL("https://release-assets.githubusercontent.com.example.org/")), "Foreign host");
        check(!Release.assetHost(new URL("https://other@objects.githubusercontent.com/file")), "User info");
        for (String input : new String[]{"abc", "ab", "abd", "abcd"}) {
            byte[] bytes = input.getBytes(StandardCharsets.US_ASCII);
            ByteArrayOutputStream out = new ByteArrayOutputStream();
            try {
                release.copy(new ByteArrayInputStream(bytes), out, n -> {});
                check(input.equals("abc") && Arrays.equals(bytes, out.toByteArray()), "Invalid download accepted");
            } catch (IOException rejected) {
                check(!input.equals("abc"), "Good download rejected");
            }
        }
        try {
            release.copy(new ByteArrayInputStream(new byte[]{97,98,99}), new ByteArrayOutputStream(),
                    n -> { throw new InterruptedIOException(); });
            throw new AssertionError("Ignored cancellation");
        } catch (InterruptedIOException cancelled) { /* expected */ }
        Updater updater = new Updater(null);
        updater.open();
        check(updater.state == Updater.State.IDLE, "No release");
        updater.release = release;
        for (int i = 0; i < 3; i++) {
            updater.open();
            check(updater.state == Updater.State.DETAILS, "Open details");
            updater.cancel();
            check(updater.state == Updater.State.IDLE && updater.release == release, "Later");
        }
        if (args.length == 1) {
            try (Reader file = new InputStreamReader(new FileInputStream(args[0]), StandardCharsets.UTF_8)) {
                Release actual = Release.parse(file, "0.0");
                check(actual != null, "GitHub release");
                System.out.println("GitHub metadata OK " + actual.tag + " (" + actual.size + " bytes)");
            }
        }
        System.out.println("Update tests passed");
    }
}
