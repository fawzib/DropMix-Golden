#ifndef PR03_EVENTS_H
#define PR03_EVENTS_H
#include "board.h"

#include "settings.h"
#include "adv_callbacks.h"

/* The XAP small-mode frame starts at Y. The final word holds the
 * return PC. These are views of the actual six-word stack frames. */
typedef struct {
    word outgoing[2];
    word *prior_address;
    word index, event, return_pc;
} LinkFrame;
typedef struct {
    word outgoing, status, marker;
    word name_words[2];  /* Word 1 is later reused for the return value. */
    word return_pc;
} SettingsFrame;

typedef struct { word event; LinkAddress address; word cid, status; } ConnectionEvent;
typedef struct { word event, cid, value; } ClientEvent;
typedef struct { word flags, reserved, value, rest[13], data[8]; } LinkInfo;
typedef struct { word fields[6]; LinkInfo *info; } InfoEvent;

extern LinkAddress connected_peer; /* 6de1 */
extern word saved_value; /* 6dfe */
extern word saved_blob[8]; /* 6df6 */
extern word service_response[20]; /* 6cc2 */
extern word response_size_bytes; /* 6cd6 */
extern word response_enabled; /* 6cd7 */

word find_client(word *address); /* 0949 */
word restore_client(word *address); /* 0556 */
void answer_pairing(word handle, word accepted); /* 02e5 */
void answer_client(word handle, word result); /* 0361 */
int rom_SMPrivacyMatchAddress(word *address, word *records, word count, word stride);
word rom____libgatt_lib_db_3902(word *a, word *b, word size);
void rom_SMPasskeyInput(word *peer, unsigned long *input);
word rom_NvmErase(word region);
word rom_Random16(void);
void rom_GattCharValueNotification(word cid, word handle, word count, word *data);
word service_slice(word offset, word size, word *data); /* 0d90 */
word select_application(word app, word saved, word *peer, word value, word *options, word *record, word notify); /* 31a6 */

#endif
