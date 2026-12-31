#include "storage_records.h"

/* The old format keeps the surrounding words from read_legacy.
 * Only the CRC and the 21-word application area are written back. */
word write_legacy(word app, word saved, word *peer, word value, word *options, word *record, word notify)
{
    LegacyStorage data;
    word crc;
    word status = read_legacy(data.raw);
    if (status)
        return status;

    word previous = data.fields.app;
    rom_memset(&data.fields.app, 0, 21);
    data.fields.app = app;
    data.fields.previous = previous;
    data.fields.flags.saved = !!saved;
    data.fields.flags.notify = !!notify;
    data.fields.value = value;
    if (peer) {
        __builtin_memcpy(data.fields.peer, peer, 5);
        __builtin_memcpy(data.fields.record, record, 8);
    }
    if (options) {
        data.fields.flags.options = 1;
        __builtin_memcpy(data.fields.options, options, 4);
    }
    crc = crc_words(data.raw + 1, 38);
    status = storage_write(shared_base, 0, 2, &crc);
    if (status)
        return status;
    return storage_write(shared_base + 4, 0, 42, &data.fields.app);
}

/* Version 6 ends the checksummed area just before the extra four words.
 * Later versions retain them, with the CRC following the last word. */
word write_versioned(word version, word app, word saved, word *peer, word value, word *options, word *record, word notify)
{
    VersionedStorage data;
    word previous;
    word status = load_app(&previous);
    if (status)
        return status;

    rom_memset(data.raw + 1, 0, 25);
    data.fields.app = ((~app) << 8) | (app & 0xff);
    data.fields.previous = previous;
    data.fields.flags.saved = !!saved;
    data.fields.flags.notify = !!notify;
    data.fields.value = value;
    if (peer) {
        __builtin_memcpy(data.fields.peer, peer, 5);
        __builtin_memcpy(data.fields.record, record, 8);
    }
    if (options) {
        data.fields.flags.options = 1;
        __builtin_memcpy(data.fields.options, options, 4);
    }
    if (version > 6) {
        data.fields.extra[0] = saved_0;
        data.fields.extra[1] = saved_1;
        data.fields.extra[2] = saved_2;
        data.fields.extra[3] = saved_3;
    }
    if (version == 6)
        data.fields.extra[0] = crc_words(data.raw + 1, 20);
    else
        data.fields.checksum = crc_words(data.raw + 1, 24);

    status = prepare_storage_write(shared_base, 0);
    if (status)
        return status;
    return storage_write(shared_base, 0, 52, data.raw);
}

word select_application(word app, word saved, word *peer, word value, word *options, word *record, word notify)
{
    word version;
    word status = application_selected ? 0x0a40 : (app >= 3 ? 0x0a41 : 0);
    if (status)
        return status;

    setup_storage(0, 0, 0);
    if (!shared_base) {
        status = find_settings();
        if (status)
            return status;
    }
    status = load_version(&version);
    if (status)
        return status;

    if (version == 0)
        status = write_legacy(app, saved, peer, value, options, record, notify);
    else
        status = write_versioned(version, app, saved, peer, value, options, record, notify);
    if (!status)
        application_selected = 1;
    return status;
}
