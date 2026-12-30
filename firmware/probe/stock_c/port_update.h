#ifndef PR03_PORT_UPDATE_H
#define PR03_PORT_UPDATE_H
#include "ports.h"
#include "extra.h"

/* The A05 firmware invokes callbacks with register arguments followed by
 * an existing stack frame. This window names the fields used by the port. */
typedef struct {
    word flags, interval_lo, interval_hi, offset_lo, offset_hi;
    word next_lo, next_hi, tail_lo, tail_hi, limit_lo, limit_hi;
} PortUpdate;
typedef struct {
    word before[40];
    PortUpdate *data;
    word type, reserved[2], port, tail[5];
} UpdateWindow;

void rom____libgatt_lib_db_3924(word *dst, void *src, word count);
#ifndef PR03_ROM_RETURN_50_REJECT
#define PR03_ROM_RETURN_50_REJECT
extern void rom_return_50_reject(void);
#endif
#ifndef PR03_ROM_RETURN_50_COMPLETE
#define PR03_ROM_RETURN_50_COMPLETE
extern void rom_return_50_complete(void);
#endif
void update_port(word a, word b, volatile UpdateWindow frame); /* 380f */
#endif
