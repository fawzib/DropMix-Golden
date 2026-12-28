package com.hasbro.dropmix.preservation;

import android.util.JsonReader;
import android.util.JsonToken;

import java.io.*;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import javax.net.ssl.HttpsURLConnection;

/** A GitHub release and the one exact asset the player can approve. */
final class Release {
    static final String APK = "DropMix-Golden.apk";
    private static final String REPO = "fawzib/DropMix-Golden";
    static final String PROJECT = "https://github.com/" + REPO;
    private static final String LATEST = "https://api.github.com/repos/" + REPO + "/releases/latest";
    private static final String DOWNLOAD = PROJECT + "/releases/download/";
    private static final int MAX_METADATA = 512 * 1024;
    final String tag, url, digest;
    final long size;

    private Release(String tag, String url, String digest, long size) {
        this.tag = tag;
        this.url = url;
        this.digest = digest;
        this.size = size;
    }

    // Android's versionName and versionCode belong to the original game.
    static boolean newer(String tag, String installed) {
        if (tag == null || !tag.matches("[0-9]{1,9}[.][0-9]{1,9}([.][0-9]{1,9})?")) return false;
        String[] a = tag.split("[.]"), b = installed.split("[.]");
        for (int i = 0; i < 3; i++) {
            int remote = i < a.length ? Integer.parseInt(a[i]) : 0;
            int local = i < b.length ? Integer.parseInt(b[i]) : 0;
            if (remote != local) return remote > local;
        }
        return false;
    }

    private static String string(JsonReader json) throws IOException {
        if (json.peek() != JsonToken.STRING) throw new IOException("Missing release value");
        return json.nextString();
    }

    static Release parse(Reader source, String installed) throws IOException {
        try (JsonReader json = new JsonReader(source)) {
            String tag = null, url = null, digest = null;
            boolean published = false, stable = false, found = false;
            long size = 0;
            json.beginObject();
            while (json.hasNext()) {
                switch (json.nextName()) {
                    case "draft": published = !json.nextBoolean(); break;
                    case "prerelease": stable = !json.nextBoolean(); break;
                    case "tag_name": tag = string(json); break;
                    case "assets":
                        json.beginArray();
                        while (json.hasNext()) {
                            String name = null, state = null, link = null, hash = null;
                            long bytes = 0;
                            json.beginObject();
                            while (json.hasNext()) {
                                switch (json.nextName()) {
                                    case "name": name = string(json); break;
                                    case "state": state = string(json); break;
                                    case "browser_download_url": link = string(json); break;
                                    case "digest":
                                        if (json.peek() == JsonToken.STRING) hash = json.nextString();
                                        else json.skipValue();
                                        break;
                                    case "size":
                                        if (json.peek() != JsonToken.NUMBER) return null;
                                        bytes = json.nextLong();
                                        break;
                                    default: json.skipValue();
                                }
                            }
                            json.endObject();
                            if (!APK.equals(name)) continue;
                            if (found || !"uploaded".equals(state) || bytes <= 0 || bytes > Integer.MAX_VALUE
                                    || hash == null || !hash.matches("sha256:[0-9a-f]{64}")) return null;
                            found = true;
                            url = link;
                            size = bytes;
                            digest = hash.substring(7);
                        }
                        json.endArray();
                        break;
                    default: json.skipValue();
                }
            }
            json.endObject();
            if (json.peek() != JsonToken.END_DOCUMENT || !published || !stable || !found
                    || !newer(tag, installed) || !(DOWNLOAD + tag + "/" + APK).equals(url)) return null;
            return new Release(tag, url, digest, size);
        }
    }

    private static HttpsURLConnection open(URL url, boolean metadata) throws IOException {
        HttpsURLConnection c = (HttpsURLConnection) url.openConnection();
        c.setInstanceFollowRedirects(false);
        c.setUseCaches(false);
        c.setConnectTimeout(8000);
        c.setReadTimeout(metadata ? 8000 : 30000);
        c.setRequestProperty("User-Agent", "DropMix-Golden/" + BuildConfig.RELEASE_TAG);
        c.setRequestProperty("Accept-Encoding", "identity");
        if (metadata) c.setRequestProperty("Accept", "application/vnd.github+json");
        return c;
    }

    static Release latest() throws IOException {
        HttpsURLConnection c = open(new URL(LATEST), true);
        try {
            if (c.getResponseCode() != 200) return null;
            try (InputStream in = c.getInputStream()) {
                ByteArrayOutputStream data = new ByteArrayOutputStream();
                byte[] buffer = new byte[8192];
                for (int n; (n = in.read(buffer)) != -1;) {
                    if (data.size() + n > MAX_METADATA) return null;
                    data.write(buffer, 0, n);
                }
                return parse(new StringReader(new String(data.toByteArray(), StandardCharsets.UTF_8)),
                        BuildConfig.RELEASE_TAG);
            }
        } finally {
            c.disconnect();
        }
    }

    static MessageDigest sha256() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    static String hex(byte[] bytes) {
        StringBuilder text = new StringBuilder(bytes.length * 2);
        for (byte b : bytes) text.append(Integer.toHexString(256 + (b & 255)), 1, 3);
        return text.toString();
    }

    interface Progress {
        void report(long bytes) throws IOException;
    }

    void copy(InputStream input, OutputStream output, Progress progress) throws IOException {
        MessageDigest sha = sha256();
        byte[] buffer = new byte[64 * 1024];
        long count = 0;
        for (int n; (n = input.read(buffer)) != -1;) {
            count += n;
            if (count > size) throw new IOException("Oversized download");
            progress.report(count);
            sha.update(buffer, 0, n);
            output.write(buffer, 0, n);
        }
        if (count != size || !digest.equals(hex(sha.digest()))) throw new IOException("Invalid download");
    }

    static boolean assetHost(URL target) {
        String host = target.getHost();
        return "https".equals(target.getProtocol()) && target.getUserInfo() == null
                && (target.getPort() == -1 || target.getPort() == 443)
                && ("release-assets.githubusercontent.com".equals(host)
                    || "objects.githubusercontent.com".equals(host)
                    || "github-releases.githubusercontent.com".equals(host));
    }

    void download(File target, Progress progress) throws IOException {
        URL next = new URL(url);
        for (int redirects = 0; redirects <= 3; redirects++) {
            progress.report(0);
            HttpsURLConnection c = open(next, false);
            try {
                int status = c.getResponseCode();
                if (status == 301 || status == 302 || status == 303 || status == 307 || status == 308) {
                    String location = c.getHeaderField("Location");
                    if (location == null || !assetHost(next = new URL(location))) break;
                    continue;
                }
                if (status != 200) break;
                try (InputStream in = c.getInputStream(); OutputStream out = new FileOutputStream(target)) {
                    copy(in, out, progress);
                }
                return;
            } finally {
                c.disconnect();
            }
        }
        throw new IOException("Download unavailable");
    }
}
