#ifndef PR03_PACKET_CALLBACKS_H
#define PR03_PACKET_CALLBACKS_H
#include "adv_callbacks.h"

typedef struct {
    word unused[12];
    word reply;
    word reserved[4];
    word *packet;
    word port;
} PacketWindow;
extern PortRecord port_records[2]; /* 976b */
typedef struct { word channel, id, offset; } PortSlot;
extern PortSlot *port_slots; /* 6f83 */
extern int port_margin; /* 9fc0 */
word rom____libgatt_lib_db_4149(word port);
word rom____libgatt_lib_db_4150(word port);
void rom____libgatt_lib_db_4118(word port, word *state);
void rom____libgatt_lib_db_4123(word *state);
void rom____libgatt_lib_db_4316(word port, word length, word type, word padding);
void send_port_packet(word a, word b, volatile PacketWindow frame); /* 393e */
#endif
