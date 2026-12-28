package com.hasbro.dropmix.preservation;

import java.io.*;
import java.nio.*;
import java.util.Arrays;

/** Reads just the 256 px ETC1 mip from the installed version 21 UnityFS bundles. */
public final class CardArt {
    public static final int SIZE = 256;
    private static final int BLOCK = 131072;

    // Texture2D data offsets of the 512 px i_<series> set symbols in
    // Golden's sharedassets0. Each 256 px mip fits in a single split.
    public static int symbol(String icon) {
        int offset;
        switch (icon) {
            case "astro": offset = 134785912; break;
            case "baffler": offset = 166333916; break;
            case "bomb": offset = 182124568; break;
            case "breaker": offset = 104936260; break;
            case "chiller": offset = 77993668; break;
            case "city": offset = 158745344; break;
            case "controller": offset = 17740828; break;
            case "dapper": offset = 111668680; break;
            case "derby": offset = 120653392; break;
            case "energy": offset = 14506616; break;
            case "fantastic": offset = 25230516; break;
            case "fever": offset = 137080344; break;
            case "flawless": offset = 65490788; break;
            case "flora": offset = 44732256; break;
            case "highness": offset = 98971332; break;
            case "hightower": offset = 36359628; break;
            case "instinct": offset = 13545220; break;
            case "lucky": offset = 142667752; break;
            case "mirrors": offset = 174476596; break;
            case "moonlight": offset = 117457060; break;
            case "ouroboros": offset = 34392932; break;
            case "phase": offset = 152911136; break;
            case "promo": offset = 64354336; break;
            case "puff": offset = 78988384; break;
            case "rhymer": offset = 105133112; break;
            case "seer": offset = 128067144; break;
            case "socket": offset = 78802464; break;
            case "sweets": offset = 106706936; break;
            case "theblade": offset = 71952612; break;
            case "verdant": offset = 96589388; break;
            default: throw new IllegalArgumentException("Unrecognized set");
        }
        return offset + 512 * 512 / 2;
    }

    private static void require(boolean valid) throws IOException {
        if (!valid) throw new IOException("Unexpected card art format");
    }

    public static byte[] thumbnail(File file) throws IOException {
        try (RandomAccessFile input = new RandomAccessFile(file, "r")) {
            require(input.readLong() == 0x556e697479465300L && input.readInt() == 6);
            input.seek(29);
            require(input.readLong() == input.length());
            int packed = input.readInt(), size = input.readInt();
            require(input.readInt() == 0x43 && size == 141);
            ByteBuffer blocks = ByteBuffer.wrap(unpack(input, packed, size));
            require(blocks.getInt(16) == 6);
            long last = input.getFilePointer();
            for (int i = 0; i < 6; i++) {
                int at = 20 + i * 10;
                size = blocks.getInt(at);
                packed = blocks.getInt(at + 4);
                require(blocks.getShort(at + 8) == 3 && packed > 0 && packed <= BLOCK + 1024);
                if (i < 5) {
                    require(size == BLOCK);
                    last += packed;
                }
            }
            // Texture2D and AssetBundle may appear in either order. Identify
            // the texture by its dimensions, data size, format and mip count.
            ByteBuffer first = ByteBuffer.wrap(unpack(input, blocks.getInt(24), BLOCK))
                    .order(ByteOrder.LITTLE_ENDIAN);
            int header = 4096;
            while (header < 4500 && !(first.getInt(header) == 1024 && first.getInt(header + 4) == 1024
                    && first.getInt(header + 8) == 699064 && first.getInt(header + 12) == 34
                    && first.getInt(header + 16) == 11 && first.getInt(header + 64) == 699064)) header += 4;
            require(header < 4500);
            // The 1024 and 512 levels occupy exactly five blocks together.
            // The 256 level thus starts at the same offset in the final block.
            int start = header + 68, end = start + SIZE * SIZE / 2;
            require(end <= size && size <= BLOCK && last + packed == input.length());
            input.seek(last);
            return Arrays.copyOfRange(unpack(input, packed, size), start, end);
        } catch (IndexOutOfBoundsException | BufferUnderflowException invalid) {
            throw new IOException("Truncated card art", invalid);
        }
    }

    // Independent raw LZ4 blocks. Copy matches forward to allow overlap.
    private static byte[] unpack(RandomAccessFile input, int packed, int size) throws IOException {
        require(packed > 0 && packed <= BLOCK + 1024);
        byte[] src = new byte[packed], dst = new byte[size];
        input.readFully(src);
        int from = 0, to = 0;
        while (from < packed) {
            int token = src[from++] & 255, count = token >>> 4, extra;
            if (count == 15) {
                do { extra = src[from++] & 255; count += extra; } while (extra == 255);
            }
            System.arraycopy(src, from, dst, to, count);
            from += count;
            to += count;
            if (from == packed) break;
            int offset = (src[from] & 255) | ((src[from + 1] & 255) << 8);
            from += 2;
            require(offset > 0 && offset <= to);
            count = (token & 15) + 4;
            if (count == 19) {
                do { extra = src[from++] & 255; count += extra; } while (extra == 255);
            }
            for (int end = to + count; to < end; to++) dst[to] = dst[to - offset];
        }
        require(to == size);
        return dst;
    }
}
