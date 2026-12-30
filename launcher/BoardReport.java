package com.hasbro.dropmix.preservation;

/** Decode the separate inventory service. Never infer playability from discovery. */
final class BoardReport {
    private static final String[] NAMES = {"NFC-A", "NFC-B", "NFC-F", "NFC-V", "Other",
            null, "ISO 18000-3 Mode 3", "ICODE EPC/UID"};
    private int sequence = -1;
    private boolean game;

    // The initial read establishes a baseline. Wait for a newly completed scan.
    String accept(byte[] packet) {
        if (packet == null || packet.length != 14 || packet[0] != 0x47 || packet[1] < 1 || packet[1] > 3)
            throw new IllegalArgumentException();
        int next = (packet[2] & 255) * 256 + (packet[3] & 255);
        boolean cards = packet[1] == 3;
        if (sequence >= 0 && cards != game) throw new IllegalArgumentException();
        StringBuilder s = new StringBuilder();
        if (cards) s.append("Recognized game cards\n");
        for (int i = 0; i < 5; ++i) {
            if (i > 0) s.append('\n');
            s.append("Slot ").append(1+i).append("   ·   ");
            int n = packet[4+2*i] & 255, mask = packet[5+2*i] & 255;
            if (n == 0 || n >= 253) {
                if (mask != 0 || (cards && n == 253)) throw new IllegalArgumentException();
                // A native game scan can miss a tag that its current protocol cannot see.
                s.append(n == 0 ? (cards ? "No card recognized" : "Empty")
                        : n == 253 ? "Overlapping responses"
                        : n == 254 ? "Reader error" : "No scan");
                continue;
            }
            if (cards) {
                if (mask == 8 && n == 1) s.append("Golden sticker · NFC-V");
                else if (mask == 64 && n <= 35)
                    s.append(n).append(n == 1 ? " native card" : " native cards");
                else throw new IllegalArgumentException();
                continue;
            }
            if (mask == 33 && n == 1) {
                s.append("NFC-A · Classic 1K profile");
                continue;
            }
            if (mask == 0 || (mask & 32) != 0 || (packet[1] == 1 && mask > 31) || Integer.bitCount(mask) > n)
                throw new IllegalArgumentException();
            if (n > 1) s.append(n).append(" tags · ");
            boolean first = true;
            for (int k = 0; k < NAMES.length; ++k) {
                if ((mask & (1 << k)) == 0) continue;
                if (!first) s.append(", ");
                s.append(NAMES[k]);
                first = false;
            }
        }
        if (sequence < 0) {
            game = cards;
            sequence = next;
            return null;
        }
        int gap = (next - sequence) & 65535;
        if (gap == 0 || gap >= 32768) return null;
        sequence = next;
        return s.toString();
    }
}
