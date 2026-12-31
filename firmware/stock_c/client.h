#ifndef PR03_CLIENT_H
#define PR03_CLIENT_H
#include "board.h"

#include "sdk.h"

/* The ROM supplies these windows immediately after the register arguments. */
typedef struct {
    word before[14];
    ClientRecord *record;
    word kind;
    word saved[3];
    ClientFields *fields;
} RequestWindow;
typedef struct { word type, mode, bytes[6]; } ClientPacket;
typedef struct { word before[2]; ClientRecord *record; ClientPacket *packet; } PacketWindow;
typedef struct { word type, bytes[3], flags; } AddressRecord;
typedef struct { word channel, part[8], kind; } IncomingEvent;
typedef struct { word reserved[9], data[34], size; } PendingRecord;

typedef word (*Convert)(word *, word);
typedef word (*Length)(word);
typedef ClientRecord *(*LookupClient)(word);
typedef void (*UseExisting)(word, word *);
typedef void (*Pack)(word *, word *);
typedef void (*Forward)(word, word, ClientPacket *);
typedef void (*CancelTimer)(word);

extern word kind_mask[]; /* a101 */
extern word packet_length[]; /* a0d4 */
extern void rom_return_19_busy(void) __attribute__((noreturn));
extern void rom_return_19_reported(void);
void client_request(word a, word b, volatile RequestWindow frame); /* 03bc */
void client_response(word index, word kind, word *fields, PendingRecord *record); /* 0452 */
void forward_packet(word a, word b, volatile PacketWindow frame); /* 04f5 */

#endif
