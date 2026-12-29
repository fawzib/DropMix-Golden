package com.hasbro.dropmix.preservation;

import java.io.*;
import java.nio.*;
import java.nio.file.*;
import java.util.*;
import java.util.zip.ZipFile;

/** Run inside a temporary directory. No device or player data is needed. */
public final class TestBackup {
    static void check(boolean condition) {
        if (!condition) throw new AssertionError();
    }

    static void reject(byte[] data, Swaps catalog) throws Exception {
        String before = catalog.save();
        try {
            SaveBackup.read(new ByteArrayInputStream(data), catalog);
            throw new AssertionError("Invalid backup accepted");
        } catch (IOException expected) {
            check(before.equals(catalog.save()));
        }
    }

    public static void main(String[] args) throws Exception {
        Swaps s;
        try (ZipFile z = new ZipFile(args[0])) {
            String prefix = "assets/bin/Data/sharedassets0.assets.split";
            s = new Swaps(z.getInputStream(z.getEntry(prefix + 243)),
                    z.getInputStream(z.getEntry(prefix + 244)),
                    z.getInputStream(z.getEntry("assets/bin/Data/level0.split4")));
        }
        ByteBuffer map = ByteBuffer.allocate(Swaps.SIZE).order(ByteOrder.LITTLE_ENDIAN);
        SaveBackup.initialize(map, s);
        File file = new File("snapshots.dat"), backup = new File("test.dmgb");
        SaveBackup empty = SaveBackup.capture(map, s, file);
        File blank = new File("empty.dmgb");
        empty.store(blank);
        empty = SaveBackup.load(blank, s);
        s.add(s.match("Highness", "Dapper"));
        s.setEnabled(s.savedIds().get(0), false);
        s.add(45134, 2084);
        s.add(s.match("Promo", "Baffler"));
        Swaps.Plan alternative = s.add(45134, 49600);
        check(s.conflicts(alternative).size() == 2);
        s.add(s.match("Highness", "Sweets"));
        String pairs = s.save();
        map.put(Swaps.OWNED + 45134, (byte) 2);
        map.put(Swaps.OWNED + 49600, (byte) 2);
        map.put(Swaps.OWNED, (byte) 2);  // unknown
        s.publish(map);
        SaveBackup.initialize(map, s);
        check(map.get(Swaps.OWNED) == 0 && map.get(Swaps.OWNED + 2084) == 1);
        byte[] original = new byte[8193];
        new Random(71).nextBytes(original);
        Files.write(file.toPath(), original);
        SaveBackup.capture(map, s, file).store(backup);
        empty.install(file, map, s);
        check(s.count() == 0 && !file.exists() && SaveBackup.owned(map, s).isEmpty());
        SaveBackup recovered = SaveBackup.load(backup, s);
        check(s.count() == 0 && recovered.swapCount == 5);
        recovered.install(file, map, s);
        check(pairs.equals(s.save()) && s.enabledCount() == 2);
        check(s.activeCards("Baffler") == 4 && s.partner(49600).cti == 49784 && !s.used(45835));
        check(!s.setEnabled(alternative.id(), true) && s.conflicts(alternative).size() == 2);
        check(Arrays.equals(original, Files.readAllBytes(file.toPath())));
        check(SaveBackup.owned(map, s).equals(Set.of(45134, 49600)));
        byte[] data = Files.readAllBytes(backup.toPath());
        reject(Arrays.copyOf(data, data.length - 1), s);
        reject(Arrays.copyOf(data, data.length + 1), s);
        for (int index : new int[]{0, 7, 10, 20, 80, data.length - 1}) {
            data[index] ^= 32;
            reject(data, s);
            data[index] ^= 32;
        }
        // Even correctly checksummed archives must have valid catalog entries.
        for (String invalid : List.of("1=2", "45134=45134", "45134=2084,45134=2084", "!@45134=2084",
                "45134=2084,45134=49600", "!45134=2084,2084=45134", "@49600=58231,45134=2084")) {
            ByteArrayOutputStream buf = new ByteArrayOutputStream();
            DataOutputStream out = new DataOutputStream(buf);
            out.write(data, 0, 8);
            out.writeUTF(invalid);
            out.writeShort(0);
            out.writeInt(0);
            out.write(java.security.MessageDigest.getInstance("SHA-256").digest(buf.toByteArray()));
            reject(buf.toByteArray(), s);
        }
        check(pairs.equals(s.save()) && Arrays.equals(original, Files.readAllBytes(file.toPath())));

        // The disabled alternative can also appear before the active swap.
        String earlier = "!45134=49600,45134=2084";
        s.restore(earlier);
        File reversed = new File("reversed.dmgb");
        SaveBackup.capture(map, s, file).store(reversed);
        empty.install(file, map, s);
        SaveBackup.load(reversed, s).install(file, map, s);
        check(earlier.equals(s.save()) && s.partner(45134).cti == 2084 && !s.used(49600));
        check(!s.setEnabled(alternative.id(), true) && s.conflicts(alternative).size() == 1);
    }
}
