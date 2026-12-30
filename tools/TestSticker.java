package com.hasbro.dropmix.preservation;

import java.io.DataOutputStream;
import java.io.FileOutputStream;
import java.nio.ByteBuffer;
import java.util.zip.CRC32;
import java.util.zip.ZipFile;
import static java.nio.charset.StandardCharsets.US_ASCII;

/** Generate independent reference images for the simulated board from the Swaps catalog. */
public final class TestSticker {
    private static byte[] image(int id) {
        if (id < 1 || id > 65535) throw new AssertionError("Invalid printed ID");
        byte[] mime = "application/vnd.dropmix.golden".getBytes(US_ASCII);
        ByteBuffer data = ByteBuffer.allocate(316);
        data.putInt(0xe1402701).put((byte)3).put((byte)(3 + mime.length + 12));
        data.put((byte)0xd2).put((byte)mime.length).put((byte)12).put(mime);
        int offset = data.position();
        data.putInt(0x444d5847).putShort((short)0x0100).putShort((short)id);
        CRC32 crc = new CRC32();
        crc.update(data.array(), offset, 8);
        data.putInt((int)crc.getValue()).put((byte)0xfe);
        return data.array();
    }

    public static void main(String[] args) throws Exception {
        try (ZipFile patch = new ZipFile(args[0]); ZipFile base = new ZipFile(args[1]);
             DataOutputStream vectors = new DataOutputStream(new FileOutputStream(args[2]))) {
            String prefix = "assets/bin/Data/sharedassets0.assets.split";
            Swaps all = new Swaps(patch.getInputStream(patch.getEntry(prefix + 243)),
                    patch.getInputStream(patch.getEntry(prefix + 244)),
                    base.getInputStream(base.getEntry("assets/bin/Data/level0.split4")));
            if (all.cards.size() != 440) throw new AssertionError("Missing cards");
            all.add(21211, 45134);
            for (Swaps.Card card : all.cards.values()) {
                vectors.writeShort(card.cti);
                vectors.write(image(card.cti));
            }
            if (all.partner(21211).cti != 45134 || all.count() != 1)
                throw new AssertionError("Card selection changed a swap");
        }
    }
}
