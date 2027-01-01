package com.hasbro.dropmix.preservation;

import java.io.*;
import java.nio.*;
import java.nio.file.*;
import java.util.*;

/** Run the actual UI protocol with deterministic Unity publications and time. */
public final class TestFirmware {
    static final ByteBuffer map = ByteBuffer.allocateDirect(Firmware.MAP_SIZE).order(ByteOrder.LITTLE_ENDIAN);
    static final int m = Firmware.MAIL;
    static final String PR03 = "C3410_CSR_GTR_PR03";
    static int frame;

    static void require(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    static void publish(Firmware f, int phase, int state, boolean ack, String revision, long time) {
        map.putInt(m + 28, map.getInt(m + 4));
        map.putInt(m + 32, phase);
        map.putInt(m + 36, 18);
        map.putInt(m + 40, 1);
        map.putInt(m + 44, state);
        map.putInt(m + 48, phase == Firmware.VERIFY && state == 1 && ack ? 3 :
                phase == Firmware.IDLE && state == 1 ? 1 : 0);
        map.putInt(m + 60, ack ? 1 : 0);
        for (int i = 0; i < revision.length(); i++) map.put(m + 64 + i, (byte) revision.charAt(i));
        map.put(m + 64 + revision.length(), (byte) 0);
        map.putInt(m + 24, frame += 2);
        f.refresh(time);
    }

    static void link(Firmware f, int status, long time) {
        map.putInt(m + 48, status);
        map.putInt(m + 24, frame += 2);
        f.refresh(time);
    }

    static void reject(Firmware f, byte[] input, byte[] manifest) throws Exception {
        try {
            f.readCustom(new ByteArrayInputStream(input), new ByteArrayInputStream(manifest));
            throw new AssertionError("Accepted bad C build");
        } catch (IOException expected) { }
    }

    public static void main(String[] args) throws Exception {
        Path folder = Paths.get(args[0]);
        String version = new String(Files.readAllBytes(folder.resolve("VERSION")), "US-ASCII").trim();
        String custom = "C3410_CSR_GTR_" + version;
        byte[] data = Files.readAllBytes(folder.resolve("C3410_CSR_" + version + "_update.img"));
        byte[] manifest = Files.readAllBytes(folder.resolve("firmware.sha256"));
        require(m == 0x50008 && m + 124 <= Firmware.IMAGE && Firmware.IMAGE + data.length <= map.limit(),
                "Mailbox overlaps collection or image");
        map.put(m-1, (byte) 2);
        map.putInt(m+4, 321);
        Firmware f = new Firmware(map);
        require(map.get(m-1) == 2 && map.getInt(m+4) == 0, "Relaunch did not isolate commands");
        f.listen(true, 0);
        require(!f.request(Firmware.CUSTOM) && !f.request(Firmware.STOCK), "No board");
        link(f, 4, 0);
        require(f.connectionHint().contains("Connecting") && !f.ready(), "Link pending");
        link(f, 3, 0);
        require(f.connectionHint().contains("Retrying automatically"), "Scan resumed after timeout");
        f.prepared(f.readCustom(new ByteArrayInputStream(data), new ByteArrayInputStream(manifest)));
        publish(f, Firmware.IDLE, 1, false, custom, 1);
        require(f.ready() && f.revision().equals(version) && f.match().equals("Matches Custom"), "Golden version");
        require(f.installed(version) && !f.installed("PR03") && !f.updateAvailable(version)
                && !f.updateAvailable("PR03"), "Highlight installed firmware only");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_DG01", 1);
        require(f.updateAvailable("DG02") && !f.updateAvailable("DG00")
                && !f.updateAvailable("") && !f.updateAvailable("PR03"), "Custom update distinction");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_PR2", 1);
        require(f.updateAvailable("PR03") && !f.updateAvailable("DG01"), "Stock update distinction");
        publish(f, Firmware.IDLE, 1, false, custom, 1);
        f.listen(false, 1);
        f.listen(true, 1);
        require(f.version.isEmpty() && !f.ready() && map.getInt(m+120)==2, "Reopen requests a fresh reading");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_" + (version.equals("DG99") ? "DG00" : "DG99"), 1);
        require(f.ready() && f.match().contains("DG series"), "Other Golden version");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_DMG01", 1);
        require(!f.ready() && f.match().equals("Unrecognized firmware"), "Unknown version family");
        publish(f, Firmware.IDLE, 1, false, PR03, 1);
        require(f.ready() && f.match().equals("Matches Stock"), "Stock identity");
        f.prepared(null);
        require(!f.request(Firmware.CUSTOM) && f.request(Firmware.STOCK), "Damaged Custom disables only Custom");
        reject(f, data, new byte[0]);
        reject(f, Arrays.copyOf(data, data.length - 1), manifest);
        reject(f, Arrays.copyOf(data, data.length + 1), manifest);
        data[7] ^= 1;
        reject(f, data, manifest);
        data[7] ^= 1;
        f.prepared(f.readCustom(new ByteArrayInputStream(data), new ByteArrayInputStream(manifest)));
        for (int i = 0; i < 4; ++i)
            require(map.get(m + 112 + i) == version.charAt(i), "Version for native comparison");
        for (int i = 0; i < data.length; i++)
            require(map.get(Firmware.IMAGE + i) == data[i], "Asset copy");
        publish(f, Firmware.ANYWAY, 1, false, PR03, 2);
        require(!f.request(Firmware.CONFIRM) && f.request(Firmware.CANCEL), "Cannot skip extra prompt");
        publish(f, Firmware.IDLE, 1, false, PR03, 3);
        require(f.request(Firmware.CUSTOM) && !f.request(Firmware.STOCK), "Double tap");
        require(map.getInt(m + 12) == 18 && map.getInt(m + 16) == 1, "Stale attempt");
        publish(f, Firmware.ANYWAY, 1, false, PR03, 4);
        require(f.request(Firmware.ACCEPT), "Accept reinstall");
        publish(f, Firmware.PROMPT, 3, false, PR03, 5);
        require(f.request(Firmware.CONFIRM) && !f.request(Firmware.CONFIRM), "Confirm exactly once");
        publish(f, Firmware.TRANSFER, 9, false, "", 5);
        link(f, 3, 5);
        require(f.progress().contains("Searching for the firmware loader"), "Loader scan");
        link(f, 4, 5);
        require(f.progress().contains("Connecting to the firmware loader"), "Loader link pending");
        link(f, 3, 5);
        require(f.progress().contains("Retrying the loader") && f.locked(), "Loader retry");
        map.putInt(m + 124, Firmware.CHECK_ONLY);
        publish(f, Firmware.VERIFY, 1, false, "", 5);
        require(f.locked() && !f.request(Firmware.RESET) && f.progress().contains("No firmware was sent"),
                "No data must only check the board");
        publish(f, Firmware.UNCERTAIN, 1, false, PR03, 5);
        require(f.result().equals("No firmware was sent. Board reports PR03."), "Unchanged board");
        map.putInt(m + 124, Firmware.RETRY_PENDING);
        publish(f, Firmware.VERIFY, 1, false, "", 5);
        require(f.progress().contains("retry Custom " + version) && !f.request(Firmware.STOCK),
                "Interrupted update keeps selection");
        map.putInt(m + 124, Firmware.RETRY_FAILED);
        publish(f, Firmware.UNCERTAIN, 1, false, PR03, 5);
        require(f.result().contains("Retry stopped") && f.result().contains("PR03"), "Retry limit");
        map.putInt(m + 124, 0);
        publish(f, Firmware.TRANSFER, 14, false, "", 6);
        require(f.locked() && !f.request(Firmware.CANCEL), "No transfer interruption");
        int serial = map.getInt(m+4);
        f.listen(false, 7);
        f.listen(true, 8);
        publish(f, Firmware.VERIFY, 15, false, "", 9);
        require(f.locked() && !f.request(Firmware.RESET) && map.getInt(m + 4) == serial, "Resent on resume");
        require(!f.progress().contains("button"), "No button press during final response");
        link(f, 4, 9); // Loader disconnected before the final callback.
        require(f.progress().contains("Connecting to the board"), "Return to application");
        link(f, 3, 10);
        require(f.progress().contains("Retrying") && !f.acknowledged, "Retry after loader disconnect");
        publish(f, Firmware.VERIFY, 15, false, "", 11);
        publish(f, Firmware.VERIFY, 1, true, "", 1500);
        require(f.progress().contains("Searching") && !f.ready(), "Checking for automatic reconnect");
        link(f, 5, 9500);
        require(f.progress().contains("closer") && !f.wakeBoard && !f.ready(), "Board still advertising");
        link(f, 3, 9600);
        require(!f.wakeBoard, "Wait for fresh sightings before asking for a button press");
        link(f, 3, 17600);
        require(f.progress().contains("Press the DropMix button once") && f.locked(), "Board wake guidance");
        publish(f, Firmware.VERIFY, 15, false, "", 30999);
        require(!f.wakeBoard, "No stale wake prompt");
        require(f.waiting && !f.locked() && !f.request(Firmware.RESET) && !f.request(Firmware.CUSTOM),
                "Can leave after a missing reconnect without interrupting the updater");
        publish(f, Firmware.VERIFY, 1, false, "", 31000);
        require(f.waiting && !f.request(Firmware.RESET), "Reconnect timeout must not abandon the image");
        require(f.progress().contains("automatically"), "Keep checking after timeout");
        publish(f, Firmware.UNCERTAIN, 1, false, PR03, 31001);
        require(f.result().contains("unconfirmed"), "Missing final reply");
        map.putInt(m + 52, 1909);
        map.putInt(m + 56, 1909);
        publish(f, Firmware.UNCERTAIN, 1, false, custom, 31003);
        require(f.versionConfirmed() && f.result().contains("from PR03 to " + version)
                && !f.result().contains("Transfer complete") && !f.result().contains("Reconnect to check")
                && !f.acknowledged && map.getInt(m + 4) == serial, "Recovered version without final reply");
        publish(f, Firmware.IDLE, 1, false, custom, 31003);
        require(f.request(Firmware.CUSTOM), "Reflash the same revision");
        publish(f, Firmware.UNCERTAIN, 1, false, custom, 31003);
        require(f.versionConfirmed() && f.result().contains(version + " before and after")
                && f.result().contains("which build") && !f.result().contains("Transfer complete"),
                "A matching label alone cannot verify a reflash");
        map.putInt(m + 124, Firmware.CHECK_ONLY);
        publish(f, Firmware.UNCERTAIN, 1, false, custom, 31003);
        require(!f.versionConfirmed() && f.result().contains("No firmware was sent"), "No false success");
        map.putInt(m + 124, 0);
        map.putInt(m + 116, 1);
        publish(f, Firmware.UNCERTAIN, 1, false, custom, 31004);
        require(!f.versionConfirmed() && f.result().contains("unconfirmed"), "Ignore a different board");
        map.putInt(m + 116, 0);
        publish(f, Firmware.UNCERTAIN, 1, false, PR03, 31005);
        require(f.result().equals("Expected " + version + ". Board reports PR03."), "Missing reply and mismatch");
        map.putInt(m + 52, 0);
        map.putInt(m + 56, 0);
        publish(f, Firmware.COMPLETE, 1, true, PR03.replace("03", "02"), 31002);
        require(f.result().contains("PR02") && !f.result().contains("complete"), "Mismatch");
        publish(f, Firmware.COMPLETE, 1, true, PR03, 31003);
        require(f.result().equals("Expected " + version + ". Board reports PR03."), "Stock is not Custom");
        publish(f, Firmware.COMPLETE, 1, true, custom, 31003);
        require(f.versionConfirmed() && f.result().equals("Transfer complete"), "Custom result");
        publish(f, Firmware.IDLE, 1, false, custom, 31003);
        require(f.request(Firmware.STOCK), "Restore stock");
        publish(f, Firmware.COMPLETE, 1, true, PR03, 31003);
        require(f.versionConfirmed() && f.result().equals("Transfer complete"), "Stock result");
        publish(f, Firmware.IDLE, 1, false, PR03, 31004);
        map.putInt(m+24, frame + 1);
        f.refresh(35000);
        require(!f.ready() && f.stale, "Incomplete or stale publication");
        require(!f.installed("PR03") && !f.updateAvailable("PR04"), "No stale highlights");
        System.out.println("Firmware assets, session guards, resume and verification passed.");
    }
}
