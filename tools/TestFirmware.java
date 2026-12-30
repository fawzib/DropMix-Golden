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
    static final String DG01 = "C3410_CSR_GTR_DG01";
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
        map.putInt(m + 48, phase == Firmware.IDLE && state == 1 ? 1 : 0);
        map.putInt(m + 60, ack ? 1 : 0);
        for (int i = 0; i < revision.length(); i++) map.put(m + 64 + i, (byte) revision.charAt(i));
        map.put(m + 64 + revision.length(), (byte) 0);
        map.putInt(m + 24, frame += 2);
        f.refresh(time);
    }

    static void reject(byte[] input) throws Exception {
        try {
            Firmware.readCustom(new ByteArrayInputStream(input));
            throw new AssertionError("Accepted bad C build");
        } catch (IOException expected) { }
    }

    public static void main(String[] args) throws Exception {
        byte[] data = Files.readAllBytes(Paths.get(args[0]));
        require(m == 0x50008 && m + 116 <= Firmware.IMAGE && Firmware.IMAGE + data.length <= map.limit(),
                "Mailbox overlaps collection or image");
        map.put(m-1, (byte) 2);
        map.putInt(m+4, 321);
        Firmware f = new Firmware(map);
        require(map.get(m-1) == 2 && map.getInt(m+4) == 0, "Relaunch did not isolate commands");
        f.listen(true, 0);
        require(!f.request(Firmware.CUSTOM) && !f.request(Firmware.STOCK), "No board");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_DG01", 1);
        require(f.ready() && f.revision().equals("DG01") && f.match().equals("Matches Custom"), "Golden version");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_DG02", 1);
        require(f.ready() && f.match().contains("DG series"), "Future Golden version");
        publish(f, Firmware.IDLE, 1, false, "C3410_CSR_GTR_DMG01", 1);
        require(!f.ready() && f.match().equals("Unrecognized firmware"), "Unknown version family");
        publish(f, Firmware.IDLE, 1, false, PR03, 1);
        require(f.ready() && f.match().equals("Matches Stock"), "Stock identity");
        f.prepared(null);
        require(!f.request(Firmware.CUSTOM) && f.request(Firmware.STOCK), "Damaged Custom disables only Custom");
        reject(Arrays.copyOf(data, data.length - 1));
        reject(Arrays.copyOf(data, data.length + 1));
        data[7] ^= 1;
        reject(data);
        data[7] ^= 1;
        f.prepared(Firmware.readCustom(new ByteArrayInputStream(data)));
        require(map.getInt(m + 112) == 0x31304744, "DG01 version for native comparison");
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
        publish(f, Firmware.TRANSFER, 14, false, "", 6);
        require(f.locked() && !f.request(Firmware.CANCEL), "No transfer interruption");
        int serial = map.getInt(m+4);
        f.listen(false, 7);
        f.listen(true, 8);
        publish(f, Firmware.VERIFY, 15, false, "", 9);
        require(f.locked() && !f.request(Firmware.RESET) && map.getInt(m + 4) == serial, "Resent on resume");
        publish(f, Firmware.VERIFY, 15, false, "", 30999);
        require(f.waiting && !f.locked() && !f.request(Firmware.RESET) && !f.request(Firmware.CUSTOM),
                "Can leave after a missing reconnect without interrupting the updater");
        publish(f, Firmware.VERIFY, 1, false, "", 31000);
        require(f.waiting && f.request(Firmware.RESET), "Reconnect timeout");
        publish(f, Firmware.UNCERTAIN, 1, false, PR03, 31001);
        require(f.result().contains("unconfirmed"), "Missing final reply");
        publish(f, Firmware.COMPLETE, 1, true, PR03.replace("03", "02"), 31002);
        require(f.result().contains("PR02") && !f.result().contains("complete"), "Mismatch");
        publish(f, Firmware.COMPLETE, 1, true, PR03, 31003);
        require(f.result().equals("Expected DG01. Board reports PR03."), "Stock is not Custom");
        publish(f, Firmware.COMPLETE, 1, true, DG01, 31003);
        require(f.result().equals("Transfer complete. Board reports DG01."), "Custom result");
        publish(f, Firmware.IDLE, 1, false, DG01, 31003);
        require(f.request(Firmware.STOCK), "Restore stock");
        publish(f, Firmware.COMPLETE, 1, true, PR03, 31003);
        require(f.result().equals("Transfer complete. Board reports PR03."), "Stock result");
        publish(f, Firmware.IDLE, 1, false, PR03, 31004);
        map.putInt(m+24, frame + 1);
        f.refresh(35000);
        require(!f.ready() && f.stale, "Incomplete or stale publication");
        System.out.println("Firmware assets, session guards, resume and verification passed.");
    }
}
