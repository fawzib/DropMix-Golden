package com.hasbro.dropmix.preservation;

import java.nio.file.Files;
import java.nio.file.Paths;
import java.util.Arrays;

public final class TestBoardReport {
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError();
    }
    private static void invalid(BoardReport reader, byte[] packet) {
        try { reader.accept(packet); throw new AssertionError("Accepted invalid inventory"); }
        catch (IllegalArgumentException expected) { }
    }
    public static void main(String[] args) throws Exception {
        byte[] data = Files.readAllBytes(Paths.get(args[0]));
        check(data.length == 56);
        byte[] first = Arrays.copyOfRange(data, 0, 14);
        byte[] next = Arrays.copyOfRange(data, 14, 28);
        byte[] fault = Arrays.copyOfRange(data, 28, 42);
        BoardReport report = new BoardReport();
        check(report.accept(first) == null && report.accept(first) == null);
        invalid(report, null);
        invalid(report, Arrays.copyOf(next, 13));
        invalid(report, Arrays.copyOf(next, 15));
        for (int[] change : new int[][]{{0,0}, {1,3}, {4,0}, {4,255}, {5,0}, {5,3},
                                       {5,64}, {8,2}, {9,32}, {9,34}, {13,1}}) {
            byte[] bad = next.clone();
            bad[change[0]] = (byte)change[1];
            invalid(report, bad);
        }
        String result = report.accept(next);
        check(result.contains("Slot 1   ·   NFC-V") && result.contains("3 tags · NFC-A, NFC-B, NFC-F")
                && result.contains("Slot 3   ·   NFC-A · Classic 1K profile")
                && result.contains("Slot 4   ·   Other") && result.endsWith("Empty"));
        check(report.accept(first) == null && report.accept(next) == null);
        result = report.accept(fault);
        check(result.contains("Overlapping responses") && result.contains("Reader error")
                && result.contains("No scan") && result.contains("Slot 4   ·   NFC-A"));
        check(new BoardReport().accept(fault) == null);
        byte[] hf = Arrays.copyOfRange(data,42,56);
        result = report.accept(hf);
        check(result.contains("Slot 1   ·   ISO 18000-3 Mode 3") && result.contains("Slot 2   ·   ICODE EPC/UID")
                && result.contains("3 tags · NFC-V, ISO 18000-3 Mode 3, ICODE EPC/UID"));
        hf[8] = 2;
        invalid(report,hf);
        hf[8] = 3;
        hf[1] = 1;
        invalid(report,hf);
        // Game results carry counts of accepted cards only. They cannot
        // silently turn an unrecognized tag into an empty RF field.
        byte[] cards = {0x47,3,-1,-1,0,0,2,64,1,8,-2,0,-1,0};
        invalid(report,cards);
        BoardReport game = new BoardReport();
        check(game.accept(cards)==null);
        invalid(game,first);
        cards[2]=cards[3]=0;
        for (int[] change : new int[][]{{1,4},{4,253},{5,8},{6,36},{7,8},{7,1},{8,2},{9,33},{11,64}}) {
            byte[] bad=cards.clone();
            bad[change[0]]=(byte)change[1];
            invalid(game,bad);
        }
        String summary = game.accept(cards);
        check(summary.startsWith("Recognized game cards") && summary.contains("No card recognized")
                && summary.contains("2 native cards") && summary.contains("Golden sticker · NFC-V")
                && summary.contains("Reader error") && summary.endsWith("No scan"));
        check(game.accept(cards)==null);
        System.out.println("Android inventory and recognized game cards passed. Five slots, stale and malformed reports.");
    }
}
