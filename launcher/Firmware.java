package com.hasbro.dropmix.preservation;

import android.bluetooth.BluetoothGatt;
import android.util.Log;
import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.io.InputStream;
import java.lang.reflect.Field;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/** UI side of the v21 Unity update session. Only Unity owns the board connection. */
final class Firmware {
    static final String STOCK_VERSION = "PR03";
    static final String ASSET = "firmware/custom.img";
    static final int IMAGE_SIZE = 305427;
    static final String MANIFEST = "firmware/custom.sha256";
    // The scan banks and ownership region keep their existing sizes and offsets.
    static final int MAIL = Swaps.SIZE, IMAGE = 0x50100, MAP_SIZE = 0xb0000;
    static final int IDLE = 0, ANYWAY = 1, PROMPT = 2, TRANSFER = 3, VERIFY = 4,
            COMPLETE = 5, UNCERTAIN = 6, FAILED = 7;
    static final int STOCK = 1, CUSTOM = 2, ACCEPT = 3, CONFIRM = 4, CANCEL = 5, RESET = 6;
    static final int CHECK_ONLY = 1, RETRY_PENDING = 2, RETRY_ACTIVE = 3, RETRY_FAILED = 4;
    private static final String PREFIX = "C3410_CSR_GTR_";
    private final ByteBuffer map;
    // A volatile read-modify-write separates direct buffer accesses on ARM,
    // including Android versions without VarHandle support.
    private final AtomicInteger fence = new AtomicInteger();
    private int sequence, reply, link, session;
    private int previousLink, confirmedSession;
    private BluetoothGatt previousGatt, discoveryGatt;
    private long discoveryAt;
    private long lastFrame, checkingSince, searchingSince = -1;
    private boolean connected, listening;
    int phase, state, sent, total, selected, recovery;
    boolean acknowledged, stale, pending, waiting, customReady, customFailed, reading, wrongPeer;
    boolean searching, wakeBoard;
    String version = "";
    volatile String customVersion = "";

    Firmware(ByteBuffer buffer) {
        map = buffer.duplicate().order(ByteOrder.LITTLE_ENDIAN);
        // A process restart must never replay a request from a previous run.
        for (int p = MAIL; p < IMAGE; p += 4) map.putInt(p, 0);
    }

    /** Worker thread. A failed or partial read must not fall back to Stock. */
    byte[] readCustom(InputStream in, InputStream manifest) throws IOException {
        BufferedReader reader = new BufferedReader(new InputStreamReader(manifest, "US-ASCII"));
        String line = reader.readLine();
        if (line == null || !line.matches("[0-9a-f]{64}  C3410_CSR_DG[0-9]{2}_update[.]img")
                || reader.readLine() != null) throw new IOException("Invalid firmware checksum file");
        byte[] data = new byte[IMAGE_SIZE];
        for (int n = 0; n < data.length; ) {
            int r = in.read(data, n, data.length - n);
            if (r <= 0) throw new IOException("Incomplete firmware");
            n += r;
        }
        if (in.read() != -1) throw new IOException("Unexpected firmware size");
        try {
            byte[] hash = MessageDigest.getInstance("SHA-256").digest(data);
            for (int i = 0; i < hash.length; ++i)
                if ((hash[i] & 255) != Integer.parseInt(line.substring(2*i, 2*i+2), 16))
                    throw new IOException("Firmware checksum mismatch");
        } catch (NoSuchAlgorithmException e) {
            throw new IOException(e);
        }
        int at = line.indexOf("DG");
        customVersion = line.substring(at, at + 4);
        return data;
    }

    void prepared(byte[] data) {
        customReady = data != null && data.length == IMAGE_SIZE && customVersion.length() == 4;
        customFailed = !customReady;
        if (customReady) {
            map.position(IMAGE);
            map.put(data);
            for (int i = 0; i < 4; i++) map.put(MAIL + 112 + i, (byte) customVersion.charAt(i));
            map.putInt(MAIL + 20, data.length);
        }
    }

    void listen(boolean on, long now) {
        listening = on;
        if (on) {
            lastFrame = now;
            sequence = map.getInt(MAIL + 24);
            version = "";
            reading = true;
            searching = wakeBoard = false;
            searchingSince = -1;
            connected = stale = false;
            if (phase == IDLE && !pending) {
                map.putInt(MAIL + 120, map.getInt(MAIL + 120) + 1);
                fence.incrementAndGet();
            }
        }
        map.putInt(MAIL, on ? 1 : 0);
    }

    boolean active() { return phase != IDLE || pending; }
    boolean loaderGap() { return phase == TRANSFER && (state == 1 || state == 16); }
    boolean locked() { return active() && phase < COMPLETE && !waiting && (!stale || phase == TRANSFER); }

    boolean recognized() { return version.matches("(?i)" + PREFIX + "(DG[0-9]{2}|PR[0-9]+)"); }

    boolean ready() {
        return listening && !pending && !stale && connected && phase == IDLE && recognized();
    }

    boolean request(int action) {
        if (!listening || pending || stale) return false;
        switch (action) {
            case CUSTOM: if (!customReady) return false; // fall through
            case STOCK:
                if (!ready()) return false;
                selected = action;
                break;
            case ACCEPT: if (phase != ANYWAY) return false; break;
            case CONFIRM:
                if (phase != PROMPT) return false;
                confirmedSession = session;
                watchHandoff();
                break;
            case CANCEL: if (phase != ANYWAY && phase != PROMPT) return false; break;
            case RESET: if (phase < COMPLETE) return false; break;
            default: return false;
        }
        map.putInt(MAIL + 8, action);
        map.putInt(MAIL + 12, link);
        map.putInt(MAIL + 16, session);
        fence.incrementAndGet();
        map.putInt(MAIL + 4, reply + 1);
        pending = true;
        return true;
    }

    /** Accept complete publications only. Never infer success from a full progress bar. */
    void refresh(long now) {
        int seq = map.getInt(MAIL + 24);
        stale = now - lastFrame > 3500;
        boolean checking = phase == VERIFY || loaderGap();
        waiting = checking && now - checkingSince >= 30000;
        if (!listening || seq == sequence || (seq & 1) != 0) return;
        fence.incrementAndGet();
        int response = map.getInt(MAIL + 28), next = map.getInt(MAIL + 32);
        int board = map.getInt(MAIL + 36), attempt = map.getInt(MAIL + 40);
        int step = map.getInt(MAIL + 44), ok = map.getInt(MAIL + 48);
        int count = map.getInt(MAIL + 52), chunks = map.getInt(MAIL + 56);
        int ack = map.getInt(MAIL + 60);
        int other = map.getInt(MAIL + 116);
        int recoveryStep = map.getInt(MAIL + 124);
        StringBuilder text = new StringBuilder();
        for (int i = 0; i < 48; i++) {
            int c = map.get(MAIL + 64 + i) & 255;
            if (c == 0) break;
            text.append((char)c);
        }
        fence.incrementAndGet();
        if (map.getInt(MAIL + 24) != seq) return;
        lastFrame = now;
        stale = false;
        sequence = seq;
        reply = response;
        pending = reply != map.getInt(MAIL + 4);
        link = board;
        session = attempt;
        state = step;
        sent = count;
        total = chunks;
        connected = ok == 1;
        reading = ok == 2;
        searching = ok == 3;
        if (!searching) searchingSince = -1;
        else if (searchingSince < 0) searchingSince = now;
        wakeBoard = searching && now - searchingSince >= 8000;
        wrongPeer = other != 0;
        recovery = recoveryStep;
        acknowledged = ack == 1;
        version = text.toString();
        // The loader is about to reboot. Observe its return just as we observe
        // the initial handoff. Never start a new connection or repeat a write.
        if (phase == TRANSFER && next == VERIFY && state == 15 &&
                session == confirmedSession && !wrongPeer) watchHandoff();
        phase = next;
        if (previousGatt != null && !pending && !waitingForServices(now)) previousGatt = discoveryGatt = null;
        if (!checking) checkingSince = now;
        waiting = (phase == VERIFY || loaderGap()) && now - checkingSince >= 30000;
        if (phase == IDLE && !pending) selected = 0;
    }

    // Unity's bundled plug-in owns this connection and its callbacks. Never open
    // another GATT or guess which board to use when more than one is present.
    static BluetoothGatt unityGatt() {
        try {
            Class<?> plugin = Class.forName("com.shatalmic.unityandroidbluetoothlelib.UnityBluetoothLE");
            Field field = plugin.getDeclaredField("deviceGattMap");
            field.setAccessible(true);
            Map<?, ?> links = (Map<?, ?>) field.get(plugin.getField("_instance").get(null));
            if (links != null && links.size() == 1) return (BluetoothGatt) links.values().iterator().next();
        } catch (ReflectiveOperationException | RuntimeException unavailable) {
            // Leave the original updater in control if its plug-in changes.
        }
        return null;
    }

    private void watchHandoff() {
        previousLink = link;
        previousGatt = unityGatt();
        discoveryGatt = null;
    }

    private boolean waitingForServices(long now) {
        if (session != confirmedSession || wrongPeer) return false;
        boolean returning = phase == VERIFY && total > 0 && sent == total && version.isEmpty();
        if (link == previousLink)
            return returning || (phase == TRANSFER && state >= 4 && state <= 9);
        // A successful Android discovery callback can have an empty service list.
        if (link != previousLink + 1) return false;
        if (returning) {
            if (state == 15) return true;
            if (state != 1) return false;
        } else if (phase != TRANSFER || state != 9) return false;
        try {
            if (discoveryGatt == null) {
                discoveryGatt = unityGatt();
                discoveryAt = now + 3000;
                return discoveryGatt != null && discoveryGatt != previousGatt &&
                        previousGatt.getDevice().equals(discoveryGatt.getDevice());
            }
            if (now < discoveryAt) return true;
            if (unityGatt() == discoveryGatt && discoveryGatt.getServices().isEmpty()) {
                boolean started = discoveryGatt.discoverServices();
                Log.i("GoldenFirmware", (returning ? "Empty application" : "Empty loader")
                        + " services. Discovery retry accepted=" + started);
            }
        } catch (RuntimeException disconnected) {
            Log.w("GoldenFirmware", "Board unavailable during service discovery retry");
        }
        return false;
    }

    String revision() {
        return version.regionMatches(true, 0, PREFIX, 0, PREFIX.length()) ? version.substring(PREFIX.length()) : version;
    }

    boolean installed(String target) {
        return !stale && recognized() && version.equalsIgnoreCase(PREFIX + target);
    }

    // Switching between Custom and Stock is a choice, not a pending update.
    boolean updateAvailable(String target) {
        if (stale || !recognized() || !target.matches("(DG|PR)[0-9]{2}")) return false;
        String current = revision();
        if (!current.regionMatches(true, 0, target, 0, 2)) return false;
        try {
            return Integer.parseInt(target.substring(2)) > Integer.parseInt(current.substring(2));
        } catch (NumberFormatException ignored) {
            return false;
        }
    }

    String match() {
        boolean stock = version.equalsIgnoreCase(PREFIX + STOCK_VERSION);
        boolean custom = customReady && version.equalsIgnoreCase(PREFIX + customVersion);
        if (stock && custom) return "Matches Stock and Custom";
        if (stock) return "Matches Stock";
        if (custom) return "Matches Custom";
        // A recognized family does not imply a match with either bundled file.
        if (version.matches("(?i)" + PREFIX + "DG[0-9]{2}")) return "Golden firmware (DG series)";
        if (version.matches("(?i)" + PREFIX + "PR[0-9]+")) return "DropMix firmware (PR series)";
        return "Unrecognized firmware";
    }

    String choice() { return selected == CUSTOM ? "Custom " + customVersion : "Stock " + STOCK_VERSION; }

    String result() {
        if (phase == FAILED) return "Update failed. Check the board connection before trying again.";
        String target = selected == CUSTOM ? customVersion : STOCK_VERSION;
        if (!stale && !wrongPeer && phase == UNCERTAIN && !version.isEmpty()) {
            if (recovery == CHECK_ONLY)
                return "No firmware was sent. Board reports " + revision() + ".";
            if (recovery == RETRY_FAILED)
                return "Retry stopped. Board reports " + revision() + ". Choose firmware to try again.";
            // After DownloadComplete, Unity only publishes UNCERTAIN with a fresh
            // revision from the same board on a new link if the final reply was lost.
            if (state == 1 && total > 0 && sent == total && recognized()) {
                if (!installed(target)) return "Expected " + target + ". Board reports " + revision() + ".";
                return "Board reconnected. Running " + revision() + ".\n"
                        + "The final acknowledgement was missing, so the exact build could not be verified.";
            }
        }
        if (stale || wrongPeer || phase != COMPLETE || !acknowledged || version.isEmpty())
            return "Installation unconfirmed. Reconnect to check the running version.";
        if (!version.equalsIgnoreCase(PREFIX + target))
            return "Expected " + target + ". Board reports " + revision() + ".";
        return "Transfer complete. Board reports " + revision() + ".";
    }

    String connectionHint() {
        return wakeBoard ? "Press the DropMix button once to reconnect. Keep this screen open."
                : "Searching for the board… Keep your device close to it.";
    }

    String progress() {
        if (wrongPeer) return "Different board detected. Waiting for the original board…";
        if (phase == VERIFY) {
            if (state == 15 && !acknowledged && !searching) return "Waiting for final response…";
            if (recovery == CHECK_ONLY || recovery == RETRY_FAILED || recovery == RETRY_PENDING) {
                String status = recovery == CHECK_ONLY ? "No firmware was sent. " :
                        recovery == RETRY_FAILED ? "Retry stopped. " : "Transfer interrupted. ";
                if (wakeBoard) return status + connectionHint();
                if (recovery == RETRY_PENDING)
                    return status + "Reconnecting to retry " + choice() + " once…";
                return status + "Checking the installed version…";
            }
            if (searching) return connectionHint();
            if (reading) return "Reading the version from the board…";
            if (waiting) return "Still waiting for the board. The version will be checked automatically.";
            return "Reconnecting and checking firmware…";
        }
        if (loaderGap()) return "Still waiting for the firmware loader. Keep the board on.";
        switch (state) {
            case 4: return "Preparing board…";
            case 5: case 6: return "Checking board compatibility…";
            case 7: case 8: case 9: return "Connecting to the firmware loader…";
            case 10: case 11: return "Checking firmware loader…";
            case 12: case 13: return "Preparing board settings…";
            case 14: return "Transferring firmware";
            case 15: return "Waiting for final response…";
            default: return "Updating board…";
        }
    }
}
