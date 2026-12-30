#ifndef PR03_PORT_RESET_H
#define PR03_PORT_RESET_H
#include "ports.h"

typedef void (*PortAction)(word);
typedef void (*PortInit)(void);
typedef dword (*PortTicks)(word);

extern word port_reset_slot[]; /* 9777 */
/* The timer field at port table offset four is also cleared in reset_port. */
extern word global_timer; /* 9759 */
extern volatile word reset_status; /* fb93 */
extern volatile word busy_latch; /* f103 */
extern volatile word port_control; /* f0f8 */
extern volatile word clock_control; /* f66a */
extern volatile word global_toggle; /* f66b */
extern volatile word port_toggle; /* f67a */
extern volatile word port_running; /* f623 */
void reset_port(word port, word *saved); /* 366a */

#endif
