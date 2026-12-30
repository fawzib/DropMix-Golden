#ifndef PR03_STORAGE_RECORDS_H
#define PR03_STORAGE_RECORDS_H
#include "storage_read.h"
#include "events.h"

typedef struct {
    word :8;
    word saved:1;
    word notify:1;
    word options:1;
    word :5;
} LegacyFlags;

typedef union {
    word raw[39];
    struct {
        word checksum, reserved, app, previous;
        LegacyFlags flags;
        word peer[5], options[4], record[8], value;
        word tail[16];
    } fields;
} LegacyStorage;

typedef struct {
    word saved:1;
    word notify:1;
    word options:1;
    word :13;
} VersionedFlags;

typedef union {
    word raw[26];
    struct {
        word app, previous;
        VersionedFlags flags;
        word peer[5], options[4], record[8], value;
        word extra[4], checksum;
    } fields;
} VersionedStorage;

/* This entry is storage_ready in support.h. Preserve the original call
 * boundary so the second shared_base read remains after the status test. */
word prepare_storage_write(word address, word bank); /* 321a */
extern word application_selected; /* 6d58 */
word write_legacy(word app, word saved, word *peer, word value, word *options, word *record, word notify); /* 30d2 */
word write_versioned(word version, word app, word saved, word *peer, word value, word *options, word *record, word notify); /* 3132 */

#endif
