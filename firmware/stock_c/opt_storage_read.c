#include "storage_read.h"

/* PR03 reads a three-word header followed by four-word records.
 * The high byte of the second header word gives the record count.
 * Storage uses byte lengths, while crc_words takes a word count. */
word find_settings(void)
{
    word directory[3 + 8 * 4];
    word status, i, last, highest = 0;

    status = read_block(0, 6, directory);
    if (status)
        return status;

    int table_words = (directory[1] >> 8) * 4;
    status = read_block(6, table_words << 1, directory + 3);
    if (status)
        return status;

    /* Skip the stored CRC itself. */
    if (directory[0] != crc_words(directory + 1, 2 + (directory[1] >> 8) * 4))
        return 0xffff;

    /* Settings begin on the next 128-byte boundary after the last byte. */
    for (i = 0; i < (directory[1] >> 8); i++) {
        last = directory[3 + 4 * i] + directory[5 + 4 * i] - 1;
        if (last > highest)
            highest = last;
    }
    shared_base = ((highest >> 7) + 1) << 7;
    return status;
}

/* Storage CRC. Each word enters least significant bit first.
 * The remainder shifts toward the most significant bit. */
word crc_words(const word *words, word count)
{
    word crc = 0;
    word i = 0, bit, value;

    /* Share the initial word fetch with the end of each 16-bit pass. */
    goto next_word;
    for (;;) {
        if (((value >> bit) & 1) != (crc >> 15))
            crc = (crc << 1) ^ 0x8005;
        else
            crc <<= 1;

        if (++bit != 16)
            continue;
        ++i;
    next_word:
        if (i >= count)
            break;
        value = words[i];
        bit = 0;
    }
    return crc;
}
