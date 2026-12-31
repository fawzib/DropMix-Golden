#ifndef PR03_SDK_CALLBACKS_H
#define PR03_SDK_CALLBACKS_H
#include "port_reset.h"

/* The two register arguments precede an A05 caller-owned stack window.
 * Keep these hooks out of ordinary C call paths. Their ABI is verified
 * against PR03's XAP -Os stack layout. The ROM calls are not simulated. */
typedef struct { word opcode; volatile Callback handler; } HandlerWindow;
typedef struct { word skip[2]; volatile word sleep; } SleepWindow;
typedef struct {
    word skip;
    word *data;
    word more[3];
    word status;
} ReplyWindow;
typedef struct {
    word unused;
    word saved[3];
    word port;
} PortWindow;

extern volatile word sleep_status; /* 004d */
extern volatile dword sleep_options; /* 0050 */
extern volatile word link_pc; /* ffe3 */
void rom____libgatt_lib_db_4459(void);
void route_0e(void); /* 4123 */
void route_18(void); /* 4034 */

void install_reply_handler(word a, word b, volatile HandlerWindow frame); /* 4026 */
void sleep_callback(word a, word b, volatile SleepWindow frame); /* 42e8 */
void check_reply_status(word a, word b, volatile ReplyWindow frame); /* 41d4 */
void install_port_interrupts(word a, word b, PortWindow frame); /* 37e9 */

#endif
