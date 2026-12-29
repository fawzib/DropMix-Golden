package com.hasbro.dropmix.preservation;

import java.io.*;
import java.nio.ByteBuffer;
import java.security.*;
import java.util.*;

/** Versioned player data only. Mixes stay in DropMix's native format. */
final class SaveBackup {
    private static final int MAGIC = 0x444d4742; // DMGB
    private static final int VERSION = 1, MAX_MIXES = 16 * 1024 * 1024;
    final String pairs;
    final int swapCount;
    final Set<Integer> cards;
    final byte[] mixes;

    private SaveBackup(String pairs, int swapCount, Set<Integer> cards, byte[] mixes) {
        this.pairs = pairs;
        this.swapCount = swapCount;
        this.cards = cards;
        this.mixes = mixes;
    }

    static void initialize(ByteBuffer map, Swaps catalog) {
        // Keep only recognized ownership bytes from the last session.
        map.position(0);
        map.put(new byte[Swaps.OWNED]);
        byte[] states = new byte[65536];
        for (int id : catalog.cards.keySet())
            states[id] = (byte) (map.get(Swaps.OWNED + id) == 2 ? 2 : 1);
        map.put(states);
        map.put(Swaps.HOME_BAR + 1, (byte) 1);
    }

    static Set<Integer> owned(ByteBuffer map, Swaps catalog) {
        Set<Integer> cards = new LinkedHashSet<>();
        for (int id : catalog.cards.keySet())
            if (map.get(Swaps.OWNED + id) == 2) cards.add(id);
        return cards;
    }

    static SaveBackup capture(ByteBuffer map, Swaps catalog, File file) throws IOException {
        byte[] mixes = new byte[0];
        if (file.exists()) {
            long length = file.length();
            if (length <= 0 || length > MAX_MIXES) throw new IOException("Cannot read the mix library.");
            mixes = new byte[(int) length];
            try (DataInputStream in = new DataInputStream(new FileInputStream(file))) {
                in.readFully(mixes);
                if (in.read() != -1) throw new IOException("Mix library changed during backup.");
            }
        }
        return new SaveBackup(catalog.save(), catalog.count(), owned(map, catalog), mixes);
    }

    private static MessageDigest digest() {
        try { return MessageDigest.getInstance("SHA-256"); }
        catch (NoSuchAlgorithmException e) { throw new AssertionError(e); }
    }

    void write(OutputStream target) throws IOException {
        MessageDigest hash = digest();
        DataOutputStream out = new DataOutputStream(new DigestOutputStream(target, hash));
        out.writeInt(MAGIC);
        out.writeInt(VERSION);
        out.writeUTF(pairs);
        out.writeShort(cards.size());
        for (int id : cards) out.writeShort(id);
        out.writeInt(mixes.length);
        out.write(mixes);
        out.write(hash.digest());
        out.flush();
    }

    static SaveBackup read(InputStream source, Swaps catalog) throws IOException {
        MessageDigest hash = digest();
        DataInputStream in = new DataInputStream(new DigestInputStream(source, hash));
        if (in.readInt() != MAGIC || in.readInt() != VERSION) throw invalid();
        String pairs = in.readUTF();
        Swaps test = new Swaps(catalog);
        try { test.restore(pairs); }
        catch (IllegalArgumentException e) { throw invalid(); }
        if (!test.save().equals(pairs)) throw invalid();
        int count = in.readUnsignedShort();
        if (count > catalog.cards.size()) throw invalid();
        Set<Integer> cards = new LinkedHashSet<>();
        for (int i = 0; i < count; i++) {
            int id = in.readUnsignedShort();
            if (!catalog.cards.containsKey(id) || !cards.add(id)) throw invalid();
        }
        int size = in.readInt();
        if (size < 0 || size > MAX_MIXES) throw invalid();
        byte[] mixes = new byte[size];
        in.readFully(mixes);
        byte[] expected = hash.digest(), actual = new byte[32];
        in.readFully(actual);
        if (!MessageDigest.isEqual(expected, actual) || in.read() != -1) throw invalid();
        return new SaveBackup(pairs, test.count(), cards, mixes);
    }

    private static IOException invalid() {
        return new IOException("Invalid or unsupported DropMix Golden backup.");
    }

    private interface Writer { void write(OutputStream stream) throws IOException; }

    private static void replace(File file, Writer writer) throws IOException {
        File temp = new File(file.getParentFile(), file.getName() + ".writing");
        try {
            try (FileOutputStream stream = new FileOutputStream(temp);
                 BufferedOutputStream out = new BufferedOutputStream(stream)) {
                writer.write(out);
                out.flush();
                stream.getFD().sync();
            }
            if (!temp.renameTo(file)) throw new IOException("Cannot replace save file.");
        } finally {
            if (temp.exists()) temp.delete();
        }
    }

    void store(File file) throws IOException { replace(file, this::write); }

    static SaveBackup load(File file, Swaps catalog) throws IOException {
        try (InputStream input = new BufferedInputStream(new FileInputStream(file))) {
            return read(input, catalog);
        }
    }

    void install(File file, ByteBuffer map, Swaps catalog) throws IOException {
        if (mixes.length > 0) replace(file, out -> out.write(mixes));
        else if (file.exists() && !file.delete()) throw new IOException("Cannot clear the mix library.");
        catalog.restore(pairs);
        for (int id : catalog.cards.keySet())
            map.put(Swaps.OWNED + id, (byte) (cards.contains(id) ? 2 : 1));
        map.put(Swaps.HOME_BAR + 1, (byte) 1);
        catalog.publish(map);
    }
}
