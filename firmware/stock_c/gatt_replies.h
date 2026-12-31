#ifndef PR03_GATT_REPLIES_H
#define PR03_GATT_REPLIES_H
#include "game.h"

/* A05 request and response state in XAP words. The prepared writes start
 * four words into the connection record. The request cursor follows them. */
typedef struct { word handle, offset, length, data[143]; } PreparedWrite;
typedef struct {
    word cid, reserved[3];
    PreparedWrite pending;
    word *request, *cursor;
    word request_size, unused;
    word response[];
} AttributeChannel;
typedef struct {
    word header[3], handle, status, length;
    word *value;
} AttributeReply;
typedef struct { word flags:8, reserved:8; } Attribute;

extern word write_fragment[]; /* 96c0 */
word rom_BufReadUint8(word **data);
void rom____libgatt_lib_db_143(AttributeChannel *channel, word opcode, word handle, word status);
word rom____libgatt_lib_db_164(AttributeChannel *channel, word opcode);
void rom____libgatt_lib_db_165(AttributeChannel *channel);
word rom____libgatt_lib_db_166(AttributeChannel *channel, word *value, word length);
word rom____libgatt_lib_db_222(AttributeChannel *channel, Attribute *entry, word operation);
void rom____libgatt_lib_db_226(word cid, word handle, word flags, word offset, word size, word *value);
word rom____libgatt_lib_db_271(Attribute **entry, PreparedWrite *write);
Attribute *rom____libgatt_lib_db_273(word target, word *handle);
Attribute *rom____libgatt_lib_db_279(Attribute *entry, word *handle);
word rom____libgatt_lib_db_280(Attribute *entry);
word rom____libgatt_lib_db_282(word *output, Attribute *entry, word offset, word size);
void rom____libgatt_lib_db_288(word *output, word *input, word size, word offset);
void rom____libgatt_lib_db_290(AttributeChannel *channel);
PreparedWrite *rom____libgatt_lib_db_291(AttributeChannel *channel, PreparedWrite *write);

word read_multiple(AttributeChannel *channel, AttributeReply *reply); /* 4123 */
word execute_writes(AttributeChannel *channel, AttributeReply *reply); /* 4034 */

#endif
