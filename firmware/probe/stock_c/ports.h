#ifndef PR03_PORTS_H
#define PR03_PORTS_H
#include "board.h"

#include "interfaces.h"

typedef void (*SavePort)(word, word *);
typedef void (*RestorePort)(word *);
typedef word (*PortRead)(word);
typedef word *(*NewEvent)(word, word);
typedef void (*PostEvent)(word *);
typedef void (*ReadClock)(word, word *, dword *);
typedef void (*SetPort)(word, word);

#define service_at(type, address) ((type)(port_offset + (address)))

typedef struct { word data[85], state, pending; } PortRecord;
#define PORT_RECORDS ((PortRecord *)0x976b)
extern word port_ready_flag; /* 9757 */
extern volatile word port_config; /* f64f */
extern volatile word port_delay; /* f6b3 */
extern word port_baseline[3]; /* 6e60 */
void rom_TimeSub48(word *result, word *a, word *b);
void report_timing(word port); /* 3455 */

extern volatile word pending_0; /* f64b */
extern volatile word pending_1; /* f64c */
extern volatile word ack_0; /* f648 */
extern volatile word ack_1; /* f649 */
extern volatile word port_bits; /* f66c */
extern volatile word port_mask[2]; /* f63d */
extern word port_state[2]; /* 9755 */
extern volatile word port_offset; /* 6d65 */
void handle_port(word port, word events); /* 3506 */
void service_port(word port, word events); /* 35f1 */
void port_one_irq(void); /* 365e */
void port_zero_irq(void); /* 3664 */

#endif
